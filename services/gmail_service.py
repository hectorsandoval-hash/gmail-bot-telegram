"""
Servicio de Gmail API.
Buscar, leer, enviar, reenviar y responder correos.
Adaptado de: gmail-tareo-diario/agente_busqueda_tareos.py,
              gmail-tareo-diario/enviar_reporte_tareos.py,
              val-semanal-agent/agente_gmail.py
"""
import base64
import re
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from datetime import datetime

from config import PERU_TZ, CONTACT_ALIASES, LABEL_DESCRIPTIONS


# ============================================================
# BUSQUEDA DE CORREOS
# ============================================================

def buscar_emails(service, query: str, max_results: int = 10) -> list:
    """
    Busca correos en Gmail con un query string.
    Retorna lista de mensajes con headers basicos.
    """
    try:
        results = service.users().messages().list(
            userId="me", q=query, maxResults=max_results
        ).execute()

        messages = results.get("messages", [])
        if not messages:
            return []

        emails = []
        for msg_ref in messages:
            msg = service.users().messages().get(
                userId="me", id=msg_ref["id"], format="metadata",
                metadataHeaders=["From", "To", "Subject", "Date", "Cc"]
            ).execute()

            headers = {}
            for h in msg.get("payload", {}).get("headers", []):
                headers[h["name"]] = h["value"]

            emails.append({
                "id": msg["id"],
                "threadId": msg.get("threadId", ""),
                "snippet": msg.get("snippet", ""),
                "headers": headers,
                "labelIds": msg.get("labelIds", []),
                "internalDate": msg.get("internalDate", ""),
                "hasAttachments": _tiene_adjuntos(msg.get("payload", {})),
            })

        return emails

    except Exception as e:
        print(f"[GMAIL] Error en busqueda: {e}")
        return []


def obtener_email_detalle(service, message_id: str) -> dict:
    """Obtiene el detalle completo de un email (headers, body, adjuntos)."""
    try:
        msg = service.users().messages().get(
            userId="me", id=message_id, format="full"
        ).execute()

        headers = {}
        for h in msg.get("payload", {}).get("headers", []):
            headers[h["name"]] = h["value"]

        body_text = _extraer_texto(msg.get("payload", {}))
        adjuntos = _listar_adjuntos(msg.get("payload", {}))

        return {
            "id": msg["id"],
            "threadId": msg.get("threadId", ""),
            "headers": headers,
            "body_text": body_text,
            "snippet": msg.get("snippet", ""),
            "labelIds": msg.get("labelIds", []),
            "attachments": adjuntos,
        }

    except Exception as e:
        print(f"[GMAIL] Error obteniendo email: {e}")
        return {}


def listar_labels(service) -> list:
    """Lista todas las etiquetas de Gmail."""
    try:
        results = service.users().labels().list(userId="me").execute()
        labels = results.get("labels", [])
        # Filtrar labels del sistema que no son utiles
        skip = {"CHAT", "SPAM", "TRASH", "DRAFT", "CATEGORY_FORUMS",
                "CATEGORY_UPDATES", "CATEGORY_PROMOTIONS", "CATEGORY_SOCIAL"}
        return [
            l["name"] for l in labels
            if l["id"] not in skip and not l["id"].startswith("CATEGORY_")
        ]
    except Exception as e:
        print(f"[GMAIL] Error listando labels: {e}")
        return []


# ============================================================
# DESCARGAR ADJUNTOS
# ============================================================

def descargar_adjunto(service, message_id: str, attachment_id: str) -> bytes:
    """Descarga un adjunto y retorna los bytes."""
    try:
        attachment = service.users().messages().attachments().get(
            userId="me", messageId=message_id, id=attachment_id
        ).execute()
        data = attachment.get("data", "")
        return base64.urlsafe_b64decode(data)
    except Exception as e:
        print(f"[GMAIL] Error descargando adjunto: {e}")
        return b""


def obtener_adjuntos_completos(service, message_id: str) -> list:
    """Descarga todos los adjuntos de un email. Retorna lista de {filename, data, mimeType}."""
    msg = service.users().messages().get(
        userId="me", id=message_id, format="full"
    ).execute()

    adjuntos = []
    _buscar_adjuntos_recursivo(msg.get("payload", {}), adjuntos)

    resultado = []
    for adj in adjuntos:
        if adj.get("body", {}).get("attachmentId"):
            file_bytes = descargar_adjunto(
                service, message_id, adj["body"]["attachmentId"]
            )
            if file_bytes:
                resultado.append({
                    "filename": adj.get("filename", "archivo"),
                    "data": file_bytes,
                    "mimeType": adj.get("mimeType", "application/octet-stream"),
                    "size": len(file_bytes),
                })

    return resultado


# ============================================================
# ENVIAR CORREOS
# ============================================================

def enviar_email(service, to: str, subject: str, body: str,
                 cc: str = None, html: bool = False) -> dict:
    """Envia un correo nuevo."""
    content_type = "html" if html else "plain"
    msg = MIMEText(body, content_type, "utf-8")
    msg["to"] = to
    msg["subject"] = subject
    if cc:
        msg["cc"] = cc

    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    try:
        result = service.users().messages().send(
            userId="me", body={"raw": raw}
        ).execute()
        return {"success": True, "mensaje": f"Correo enviado a {to}", "id": result.get("id")}
    except Exception as e:
        return {"success": False, "mensaje": f"Error enviando: {e}"}


def responder_email(service, message_id: str, body: str) -> dict:
    """Responde a un email existente (mantiene el hilo)."""
    original = obtener_email_detalle(service, message_id)
    headers = original.get("headers", {})

    to = headers.get("From", "")
    subject = headers.get("Subject", "")
    if not subject.lower().startswith("re:"):
        subject = f"Re: {subject}"

    msg = MIMEText(body, "plain", "utf-8")
    msg["to"] = to
    msg["subject"] = subject
    msg["In-Reply-To"] = headers.get("Message-ID", "")
    msg["References"] = headers.get("Message-ID", "")

    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    try:
        result = service.users().messages().send(
            userId="me",
            body={"raw": raw, "threadId": original.get("threadId", "")}
        ).execute()
        return {"success": True, "mensaje": f"Respuesta enviada a {to}", "id": result.get("id")}
    except Exception as e:
        return {"success": False, "mensaje": f"Error respondiendo: {e}"}


def reenviar_email(service, message_id: str, to: str,
                   include_attachments: bool = True) -> dict:
    """Reenvia un email con sus adjuntos."""
    original = obtener_email_detalle(service, message_id)
    headers = original.get("headers", {})
    body_text = original.get("body_text", "")

    subject = headers.get("Subject", "")
    if not subject.lower().startswith("fwd:"):
        subject = f"Fwd: {subject}"

    # Construir mensaje con info del original
    fwd_body = (
        f"\n\n---------- Mensaje reenviado ----------\n"
        f"De: {headers.get('From', '?')}\n"
        f"Fecha: {headers.get('Date', '?')}\n"
        f"Asunto: {headers.get('Subject', '?')}\n"
        f"Para: {headers.get('To', '?')}\n\n"
        f"{body_text}"
    )

    if include_attachments:
        adjuntos = obtener_adjuntos_completos(service, message_id)
        if adjuntos:
            # Crear mensaje multipart
            mime_msg = MIMEMultipart()
            mime_msg["to"] = to
            mime_msg["subject"] = subject
            mime_msg.attach(MIMEText(fwd_body, "plain", "utf-8"))

            for adj in adjuntos:
                part = MIMEBase("application", "octet-stream")
                part.set_payload(adj["data"])
                encoders.encode_base64(part)
                part.add_header(
                    "Content-Disposition", "attachment",
                    filename=adj["filename"]
                )
                mime_msg.attach(part)

            raw = base64.urlsafe_b64encode(mime_msg.as_bytes()).decode()
        else:
            msg = MIMEText(fwd_body, "plain", "utf-8")
            msg["to"] = to
            msg["subject"] = subject
            raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    else:
        msg = MIMEText(fwd_body, "plain", "utf-8")
        msg["to"] = to
        msg["subject"] = subject
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()

    try:
        result = service.users().messages().send(
            userId="me", body={"raw": raw}
        ).execute()
        return {"success": True, "mensaje": f"Correo reenviado a {to}", "id": result.get("id")}
    except Exception as e:
        return {"success": False, "mensaje": f"Error reenviando: {e}"}


# ============================================================
# EJECUTAR ACCION (dispatcher desde handler.py)
# ============================================================

def ejecutar_accion_gmail(service, intent: dict) -> dict:
    """Ejecuta una accion de Gmail basada en el intent parseado por Gemini."""
    action = intent.get("action", "")
    params = intent.get("params") or {}

    if action == "search_emails":
        query = _construir_query(params)
        emails = buscar_emails(service, query, max_results=params.get("max_results", 5))
        return {"tipo": "lista_emails", "emails": emails, "query": query}

    elif action == "read_email":
        # Buscar y leer correo(s)
        query = _construir_query(params)
        n = params.get("max_results", 1) or 1
        emails = buscar_emails(service, query, max_results=n)
        if emails:
            if len(emails) == 1:
                detalle = obtener_email_detalle(service, emails[0]["id"])
                return {"tipo": "email_detalle", "email": detalle}
            else:
                detalles = []
                for em in emails:
                    detalles.append(obtener_email_detalle(service, em["id"]))
                return {"tipo": "emails_detalle", "emails": detalles}
        return {"tipo": "error", "mensaje": "No se encontraron correos."}

    elif action == "read_attachment":
        query = _construir_query(params)
        emails = buscar_emails(service, query, max_results=1)
        if emails:
            adjuntos = obtener_adjuntos_completos(service, emails[0]["id"])
            detalle = obtener_email_detalle(service, emails[0]["id"])
            if adjuntos:
                # Procesar adjuntos
                from services.attachment_service import procesar_adjunto
                resultados = []
                for adj in adjuntos:
                    resultado = procesar_adjunto(
                        adj["data"], adj["filename"], adj["mimeType"]
                    )
                    resultados.append(resultado)
                return {
                    "tipo": "adjuntos",
                    "email": detalle,
                    "adjuntos": resultados,
                }
            return {"tipo": "email_detalle", "email": detalle,
                    "nota": "El correo no tiene adjuntos."}
        return {"tipo": "error", "mensaje": "No se encontraron correos."}

    elif action == "send_email":
        to = _resolver_contacto(params.get("recipient", ""))
        subject = params.get("subject", "")
        body = params.get("body", "")
        return enviar_email(service, to, subject, body)

    elif action == "forward_email":
        query = _construir_query(params)
        emails = buscar_emails(service, query, max_results=1)
        if emails:
            to = _resolver_contacto(params.get("recipient", ""))
            return reenviar_email(service, emails[0]["id"], to)
        return {"tipo": "error", "mensaje": "No se encontro el correo para reenviar."}

    elif action == "reply_email":
        query = _construir_query(params)
        emails = buscar_emails(service, query, max_results=1)
        if emails:
            body = params.get("body", "")
            return responder_email(service, emails[0]["id"], body)
        return {"tipo": "error", "mensaje": "No se encontro el correo para responder."}

    elif action == "list_labels":
        labels = listar_labels(service)
        return {"tipo": "labels", "labels": labels}

    elif action == "drive_file":
        # Delegado al drive_service
        from services.drive_service import ejecutar_accion_drive
        from auth_gmail import autenticar_drive
        drive_service = autenticar_drive()
        return ejecutar_accion_drive(drive_service, params)

    elif action == "summary":
        query = _construir_query(params)
        emails = buscar_emails(service, query, max_results=10)
        detalles = []
        for email in emails[:5]:  # Max 5 para resumen
            d = obtener_email_detalle(service, email["id"])
            detalles.append(d)
        return {"tipo": "resumen", "emails": detalles}

    return {"tipo": "error", "mensaje": f"Accion no reconocida: {action}"}


# ============================================================
# HELPERS
# ============================================================

def _construir_query(params: dict) -> str:
    """Construye un query de Gmail a partir de parametros del intent."""
    parts = []

    if params.get("sender"):
        sender = _resolver_contacto(params["sender"])
        parts.append(f"from:{sender}")

    if params.get("recipient"):
        recipient = _resolver_contacto(params["recipient"])
        parts.append(f"to:{recipient}")

    if params.get("label"):
        label_resuelto = _resolver_label(params["label"])
        if label_resuelto:
            parts.append(f"label:{label_resuelto}")
        else:
            # Label no encontrado: buscar como keyword en subject
            parts.append(f"subject:{params['label']}")

    if params.get("subject_keywords"):
        for kw in params["subject_keywords"]:
            parts.append(f"subject:{kw}")

    date_range = params.get("date_range") or {}
    if date_range.get("after"):
        parts.append(f"after:{date_range['after']}")
    if date_range.get("before"):
        # Corregir: si before == after, avanzar before un dia
        # (Gmail: after:02/27 before:02/27 = 0 resultados)
        before = date_range["before"]
        after = date_range.get("after", "")
        if before == after:
            try:
                from datetime import datetime, timedelta
                dt = datetime.strptime(before, "%Y/%m/%d")
                before = (dt + timedelta(days=1)).strftime("%Y/%m/%d")
            except ValueError:
                pass
        parts.append(f"before:{before}")

    if params.get("urgency") == "high":
        parts.append("is:important")

    if params.get("has_attachment"):
        parts.append("has:attachment")

    if not parts:
        parts.append("in:inbox")

    return " ".join(parts)


def _resolver_label(label_input: str) -> str:
    """Resuelve un nombre parcial de label al nombre completo de Gmail.
    Busca en LABEL_DESCRIPTIONS. Retorna el nombre completo o '' si no existe."""
    if not label_input:
        return ""

    label_lower = label_input.lower().strip()

    # 1. Coincidencia exacta
    for label_name in LABEL_DESCRIPTIONS:
        if label_lower == label_name.lower():
            return label_name

    # 2. Coincidencia parcial (ej: "tareo" -> "Reportes/Tareo-Diario")
    for label_name in LABEL_DESCRIPTIONS:
        if label_lower in label_name.lower():
            return label_name

    # 3. Buscar en la descripcion (ej: "tareo" -> desc contiene "tareo")
    for label_name, desc in LABEL_DESCRIPTIONS.items():
        if label_lower in desc.lower():
            return label_name

    return ""


def _resolver_contacto(nombre_o_email: str) -> str:
    """Resuelve un nombre a email usando los aliases configurados.
    Busca: exacto, parcial, y en el email mismo."""
    if "@" in nombre_o_email:
        return nombre_o_email

    nombre_lower = nombre_o_email.lower().strip()

    # 1. Coincidencia exacta
    if nombre_lower in CONTACT_ALIASES:
        return CONTACT_ALIASES[nombre_lower]

    # 2. Buscar si el nombre esta contenido en algun alias
    for alias, email in CONTACT_ALIASES.items():
        if nombre_lower in alias or alias in nombre_lower:
            return email

    # 3. Buscar en la parte local del email (antes del @)
    for alias, email in CONTACT_ALIASES.items():
        parte_local = email.split("@")[0].replace(".", " ").lower()
        if nombre_lower in parte_local:
            return email

    return nombre_o_email


def _tiene_adjuntos(payload: dict) -> bool:
    """Verifica si un payload tiene adjuntos."""
    parts = payload.get("parts", [])
    for part in parts:
        if part.get("filename"):
            return True
        if part.get("parts"):
            if _tiene_adjuntos(part):
                return True
    return False


def _extraer_texto(payload: dict) -> str:
    """Extrae texto plano del payload de un email (recursivo)."""
    if payload.get("mimeType") == "text/plain":
        data = payload.get("body", {}).get("data", "")
        if data:
            return base64.urlsafe_b64decode(data).decode("utf-8", errors="replace")

    parts = payload.get("parts", [])
    for part in parts:
        texto = _extraer_texto(part)
        if texto:
            return texto

    # Fallback: extraer HTML y limpiar
    html = _extraer_html(payload)
    if html:
        return _html_a_texto(html)

    return ""


def _extraer_html(payload: dict) -> str:
    """Extrae contenido HTML del payload."""
    if payload.get("mimeType") == "text/html":
        data = payload.get("body", {}).get("data", "")
        if data:
            return base64.urlsafe_b64decode(data).decode("utf-8", errors="replace")

    parts = payload.get("parts", [])
    for part in parts:
        html = _extraer_html(part)
        if html:
            return html
    return ""


def _html_a_texto(html: str) -> str:
    """Convierte HTML basico a texto plano."""
    # Remover tags
    texto = re.sub(r"<br\s*/?>", "\n", html)
    texto = re.sub(r"<[^>]+>", " ", texto)
    # Limpiar espacios multiples
    texto = re.sub(r" +", " ", texto)
    texto = re.sub(r"\n\s*\n", "\n\n", texto)
    return texto.strip()


def _listar_adjuntos(payload: dict) -> list:
    """Lista los adjuntos de un email (nombre, tipo, tamaño)."""
    adjuntos = []
    _buscar_adjuntos_recursivo(payload, adjuntos)
    return [
        {
            "filename": a.get("filename", ""),
            "mimeType": a.get("mimeType", ""),
            "size": a.get("body", {}).get("size", 0),
            "attachmentId": a.get("body", {}).get("attachmentId", ""),
        }
        for a in adjuntos if a.get("filename")
    ]


def _buscar_adjuntos_recursivo(payload: dict, adjuntos: list):
    """Busca adjuntos recursivamente en el payload MIME."""
    if payload.get("filename"):
        adjuntos.append(payload)

    parts = payload.get("parts", [])
    for part in parts:
        _buscar_adjuntos_recursivo(part, adjuntos)


def formatear_lista_emails(emails: list, titulo: str = "Resultados") -> str:
    """Formatea una lista de emails para mostrar en Telegram."""
    if not emails:
        return "No se encontraron correos."

    msg = f"*{titulo}* ({len(emails)} correos)\n\n"

    for i, email in enumerate(emails, 1):
        h = email.get("headers", {})
        de = h.get("From", "?")
        asunto = h.get("Subject", "(sin asunto)")
        fecha = h.get("Date", "?")
        # Limpiar nombre del remitente
        if "<" in de:
            de = de.split("<")[0].strip().strip('"')
        adj_icon = " 📎" if email.get("hasAttachments") else ""

        msg += f"{i}. *{asunto}*{adj_icon}\n"
        msg += f"   De: {de} | {fecha}\n\n"

    return msg
