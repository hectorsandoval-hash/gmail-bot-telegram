"""
Servicio LLM para procesamiento de lenguaje natural.
Usa GitHub Models API (GPT-4o gratuito).
- Parseo de intenciones (intent parsing)
- Formateo de respuestas
- Resumen de contenido
"""
import json
import time
from datetime import datetime, timedelta

import requests

from config import GH_MODELS_TOKEN, AI_MODEL, AI_MODEL_FALLBACK, AI_API_URL
from config import PERU_TZ, CONTACT_ALIASES, LABEL_DESCRIPTIONS

# Rate limiter simple (~10 RPM)
_call_timestamps = []
MAX_RPM = 10


def _check_rate_limit():
    """Verifica que no excedamos el rate limit."""
    now = time.time()
    _call_timestamps[:] = [t for t in _call_timestamps if now - t < 60]
    if len(_call_timestamps) >= MAX_RPM:
        wait = 60 - (now - _call_timestamps[0])
        if wait > 0:
            time.sleep(wait)
    _call_timestamps.append(time.time())


def _call_llm(messages: list, temperature: float = 0.1, max_tokens: int = 500) -> str:
    """Llama a GitHub Models API y retorna el texto de respuesta."""
    if not GH_MODELS_TOKEN:
        return ""

    _check_rate_limit()

    headers = {
        "Authorization": f"Bearer {GH_MODELS_TOKEN}",
        "Content-Type": "application/json",
    }

    for model in [AI_MODEL, AI_MODEL_FALLBACK]:
        try:
            payload = {
                "model": model,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
            }
            resp = requests.post(AI_API_URL, headers=headers, json=payload, timeout=30)

            if resp.status_code == 200:
                return resp.json()["choices"][0]["message"]["content"].strip()
            elif resp.status_code == 429:
                print(f"[LLM] Rate limit con {model}, esperando...")
                time.sleep(5)
                continue
            else:
                print(f"[LLM] Error {resp.status_code} con {model}: {resp.text[:200]}")
                continue

        except Exception as e:
            print(f"[LLM] Error con {model}: {e}")
            continue

    return ""


# ============================================================
# INTENT PARSING
# ============================================================

INTENT_SYSTEM_PROMPT = """Eres un parser de intenciones para un asistente de email corporativo en Peru.
El usuario envia mensajes en espanol y debes devolver SOLO un JSON valido con esta estructura:

{{
  "action": "search_emails|read_email|read_attachment|send_email|forward_email|reply_email|drive_file|list_labels|summary",
  "params": {{
    "sender": "nombre o email del remitente (si aplica)",
    "date_range": {{"after": "YYYY/MM/DD", "before": "YYYY/MM/DD"}},
    "label": "nombre del label (si aplica)",
    "subject_keywords": ["palabras clave"],
    "recipient": "email o nombre del destinatario (para enviar/reenviar)",
    "subject": "asunto del correo a enviar",
    "body": "contenido del correo a enviar",
    "urgency": "high o null",
    "has_attachment": true/false,
    "max_results": 5
  }}
}}

REGLAS:
- "tareo" o "personal de obra" = buscar SOLO con label "Reportes/Tareo-Diario" (NO agregar subject_keywords, el label es suficiente)
- IMPORTANTE: Si preguntan por cantidades, datos, numeros o resumen del tareo/personal de obra, usar action "read_email" (leer el contenido del correo). NO poner has_attachment=true para tareos.
- Si solo piden ver/listar los correos del tareo sin pedir datos especificos, usar "search_emails"
- "de que trata/que dice/contenido/leeme" = read_email (leer contenido completo)
- "dame/muestra/lista" = search_emails (solo listar)
- "resumen" = summary (busca varios y resume)
- "lee el adjunto/abre el excel/que dice el archivo" = read_attachment
- "manda/envia/escribe un correo" = send_email
- "reenvia/pasa/comparte" = forward_email
- "responde/contesta" = reply_email
- "etiquetas/labels" = list_labels
- "drive/carpeta/archivo en drive" = drive_file
- "ayer" = dia anterior
- "hoy" = fecha actual
- "esta semana" = desde el lunes de esta semana
- "ultimo/ultima" = max_results: 1
- "urgente/importante" = urgency: "high"
- Si mencionan un nombre de persona, ponerlo en "sender" (para buscar) o "recipient" (para enviar)
- "mandame/enviame/pasame/a mi" = recipient debe ser "yo" (el email del usuario autenticado)
- Si no se especifica fecha, NO incluir date_range
- IMPORTANTE: Si el usuario dice "los 2 correos", "los 3 ultimos", "los 5 de hoy" = poner max_results al numero que pide
- Si dice "los correos" sin numero = max_results: 5 (default razonable)
- Siempre preferir read_email sobre search_emails cuando el usuario quiere saber el contenido

Fecha actual: {current_date}
Dia de la semana: {current_weekday}
Contactos: {contacts}
Labels: {labels}

IMPORTANTE: Responde SOLO el JSON, sin explicacion ni markdown."""


def parse_intent(user_message: str, historial: list = None) -> dict:
    """Parsea un mensaje del usuario en un intent estructurado."""
    if not GH_MODELS_TOKEN:
        return _parse_intent_fallback(user_message)

    ahora = datetime.now(PERU_TZ)
    weekdays = ["Lunes", "Martes", "Miercoles", "Jueves", "Viernes", "Sabado", "Domingo"]

    system_prompt = INTENT_SYSTEM_PROMPT.format(
        current_date=ahora.strftime("%Y/%m/%d"),
        current_weekday=weekdays[ahora.weekday()],
        contacts=json.dumps(CONTACT_ALIASES, ensure_ascii=False),
        labels=json.dumps(LABEL_DESCRIPTIONS, ensure_ascii=False),
    )

    # Agregar contexto de memoria (reglas, correcciones, patrones)
    from services.memory_service import obtener_contexto_memoria
    contexto_memoria = obtener_contexto_memoria()
    if contexto_memoria:
        system_prompt += f"\n\n{contexto_memoria}"

    messages = [{"role": "system", "content": system_prompt}]

    if historial:
        for h in historial[-4:]:
            messages.append({"role": h["role"], "content": h["content"]})

    messages.append({"role": "user", "content": user_message})

    try:
        text = _call_llm(messages, temperature=0.1, max_tokens=500)

        if text.startswith("```"):
            text = text.split("\n", 1)[-1]
            text = text.rsplit("```", 1)[0]
        text = text.strip()

        result = json.loads(text)

        # Validar que sea un dict con action
        if not isinstance(result, dict) or "action" not in result:
            print(f"[LLM] Intent invalido (no es dict o falta action): {text[:200]}")
            return _parse_intent_fallback(user_message)

        # Asegurar que params sea siempre un dict
        if not isinstance(result.get("params"), dict):
            result["params"] = {}

        return result

    except json.JSONDecodeError as e:
        print(f"[LLM] JSON invalido: {e}")
        return _parse_intent_fallback(user_message)
    except Exception as e:
        print(f"[LLM] Error: {e}")
        return _parse_intent_fallback(user_message)


# ============================================================
# FORMATEO DE RESPUESTAS
# ============================================================

def format_response(data: dict, user_message: str, action: str) -> str:
    """Formatea datos estructurados en una respuesta natural para Telegram."""
    tipo = data.get("tipo", "")

    # Respuestas simples: formatear directo sin LLM (ahorra tokens)
    if tipo in ("lista_emails", "labels", "error"):
        return _format_response_fallback(data)

    if not GH_MODELS_TOKEN:
        return _format_response_fallback(data)

    # Pre-procesar datos para que el LLM reciba info compacta y completa
    data_str = _preparar_datos_para_llm(data)

    # Ajustar max_tokens: solo lo necesario
    max_tokens = 1000
    if data.get("tipo") in ("emails_detalle", "resumen"):
        max_tokens = 2000

    messages = [
        {"role": "system", "content": (
            "Formatea para Telegram con Markdown (*bold*, _italic_). "
            "Se BREVE y DIRECTO. Solo responde lo que se pregunto, nada extra. "
            "NO agregues frases como 'si necesitas mas info' o 'puedo ayudarte'. "
            "Incluir TODOS los correos/items, nunca omitir ninguno. "
            "Si hay datos numericos, incluir valores clave."
        )},
        {"role": "user", "content": (
            f"Pregunta del usuario: {user_message}\n"
            f"Accion: {action}\n\n"
            f"{data_str}"
        )},
    ]

    try:
        result = _call_llm(messages, temperature=0.3, max_tokens=max_tokens)
        return result if result else _format_response_fallback(data)
    except Exception as e:
        print(f"[LLM] Error formateando: {e}")
        return _format_response_fallback(data)


def _preparar_datos_para_llm(data: dict) -> str:
    """Pre-procesa los datos para enviar al LLM de forma compacta y completa."""
    tipo = data.get("tipo", "")

    if tipo == "email_detalle":
        email = data.get("email", {})
        return _resumir_email(email, max_body=3000)

    elif tipo == "emails_detalle":
        emails = data.get("emails", [])
        n = len(emails)
        # Repartir espacio equitativamente entre todos los correos
        max_body = max(1500, 8000 // max(n, 1))
        partes = []
        for i, email in enumerate(emails, 1):
            partes.append(f"=== CORREO {i} de {n} ===")
            partes.append(_resumir_email(email, max_body=max_body))
        return "\n\n".join(partes)

    elif tipo == "lista_emails":
        emails = data.get("emails", [])
        partes = [f"Encontrados: {len(emails)} correos"]
        for i, email in enumerate(emails, 1):
            h = email.get("headers", {})
            partes.append(
                f"{i}. Asunto: {h.get('Subject', '?')}\n"
                f"   De: {h.get('From', '?')}\n"
                f"   Fecha: {h.get('Date', '?')}\n"
                f"   Preview: {email.get('snippet', '')[:150]}"
            )
        return "\n".join(partes)

    elif tipo == "resumen":
        emails = data.get("emails", [])
        partes = [f"Resumen de {len(emails)} correos:"]
        for i, email in enumerate(emails, 1):
            partes.append(f"=== CORREO {i} ===")
            partes.append(_resumir_email(email, max_body=1500))
        return "\n\n".join(partes)

    elif tipo == "error":
        return f"Error: {data.get('mensaje', 'Error desconocido')}"

    # Fallback: JSON truncado
    data_str = json.dumps(data, ensure_ascii=False, default=str)
    if len(data_str) > 10000:
        data_str = data_str[:10000] + "... (truncado)"
    return data_str


def _resumir_email(email: dict, max_body: int = 3000) -> str:
    """Formatea un email de forma compacta para el LLM."""
    h = email.get("headers", {})
    body = email.get("body_text", "") or email.get("snippet", "")
    adjuntos = email.get("attachments", [])

    texto = (
        f"Asunto: {h.get('Subject', '?')}\n"
        f"De: {h.get('From', '?')}\n"
        f"Para: {h.get('To', '?')}\n"
        f"Fecha: {h.get('Date', '?')}\n"
    )
    if adjuntos:
        nombres = [a.get("filename", "?") for a in adjuntos]
        texto += f"Adjuntos: {', '.join(nombres)}\n"

    texto += f"Contenido:\n{body[:max_body]}"
    if len(body) > max_body:
        texto += "\n... (contenido truncado)"

    return texto


def summarize_content(content: str, content_type: str = "email") -> str:
    """Resume contenido (email, Excel, PDF)."""
    if not GH_MODELS_TOKEN:
        return content[:500] + "..." if len(content) > 500 else content

    if len(content) > 10000:
        content = content[:10000] + "\n... (contenido truncado)"

    messages = [
        {"role": "system", "content": (
            f"Resume este contenido de tipo {content_type} en espanol. "
            "Se conciso (max 500 palabras). Destaca puntos clave. "
            "Si hay datos numericos o tablas, incluye valores importantes."
        )},
        {"role": "user", "content": content},
    ]

    try:
        result = _call_llm(messages, temperature=0.2, max_tokens=1000)
        return result if result else content[:500]
    except Exception as e:
        print(f"[LLM] Error resumiendo: {e}")
        return content[:500] + "..." if len(content) > 500 else content


# ============================================================
# FALLBACKS (sin LLM)
# ============================================================

def _parse_intent_fallback(text: str) -> dict:
    """Parseo basico de intent sin LLM (fallback)."""
    text_lower = text.lower()

    if any(w in text_lower for w in ["manda", "envia", "escribe"]):
        return {"action": "send_email", "params": {"body": text}}
    elif any(w in text_lower for w in ["reenvia", "pasa", "comparte"]):
        return {"action": "forward_email", "params": {}}
    elif any(w in text_lower for w in ["responde", "contesta"]):
        return {"action": "reply_email", "params": {}}
    elif any(w in text_lower for w in ["adjunto", "excel", "pdf", "archivo"]):
        return {"action": "read_attachment", "params": _extraer_params_basico(text_lower)}
    elif any(w in text_lower for w in ["etiqueta", "label"]):
        return {"action": "list_labels", "params": {}}
    elif any(w in text_lower for w in ["resumen", "resume"]):
        return {"action": "summary", "params": _extraer_params_basico(text_lower)}
    elif any(w in text_lower for w in ["drive", "carpeta"]):
        return {"action": "drive_file", "params": {}}
    else:
        return {"action": "search_emails", "params": _extraer_params_basico(text_lower)}


def _extraer_params_basico(text: str) -> dict:
    """Extrae parametros basicos del texto sin LLM."""
    params = {}
    ahora = datetime.now(PERU_TZ)

    if "ayer" in text:
        ayer = ahora - timedelta(days=1)
        params["date_range"] = {
            "after": ayer.strftime("%Y/%m/%d"),
            "before": ahora.strftime("%Y/%m/%d"),
        }
    elif "hoy" in text:
        manana = ahora + timedelta(days=1)
        params["date_range"] = {
            "after": ahora.strftime("%Y/%m/%d"),
            "before": manana.strftime("%Y/%m/%d"),
        }

    if "tareo" in text or "personal de obra" in text:
        params["label"] = "Reportes/Tareo-Diario"

    if "urgente" in text or "importante" in text:
        params["urgency"] = "high"

    for alias in CONTACT_ALIASES:
        if alias in text:
            params["sender"] = alias
            break

    return params


def _format_response_fallback(data: dict) -> str:
    """Formateo basico sin LLM."""
    tipo = data.get("tipo", "")

    if tipo == "lista_emails":
        from services.gmail_service import formatear_lista_emails
        return formatear_lista_emails(data.get("emails", []))

    elif tipo == "email_detalle":
        email = data.get("email", {})
        h = email.get("headers", {})
        return (
            f"*{h.get('Subject', '?')}*\n"
            f"De: {h.get('From', '?')}\n"
            f"Fecha: {h.get('Date', '?')}\n\n"
            f"{email.get('body_text', '')[:2000]}"
        )

    elif tipo == "emails_detalle":
        partes = []
        for i, email in enumerate(data.get("emails", []), 1):
            h = email.get("headers", {})
            partes.append(
                f"*Correo {i}: {h.get('Subject', '?')}*\n"
                f"De: {h.get('From', '?')}\n"
                f"Fecha: {h.get('Date', '?')}\n\n"
                f"{email.get('body_text', '')[:1500]}"
            )
        return "\n\n---\n\n".join(partes)

    elif tipo == "labels":
        labels = data.get("labels", [])
        return "Etiquetas:\n" + "\n".join(f"- {l}" for l in labels)

    elif tipo == "error":
        return data.get("mensaje", "Error desconocido.")

    return json.dumps(data, ensure_ascii=False, indent=2, default=str)[:3000]
