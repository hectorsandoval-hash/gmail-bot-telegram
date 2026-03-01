"""
Router principal de mensajes del bot de Telegram.
Recibe updates, verifica autorizacion, parsea intent con Gemini,
y despacha al servicio correspondiente.
"""
from bot.auth_middleware import is_authorized
from bot.commands import send_message, send_typing, handle_start, handle_ayuda

# Historial de conversacion por chat (in-memory)
_historiales = {}
MAX_HISTORIAL = 8  # 4 intercambios

# Estado de confirmacion pendiente por chat
_pending_confirmations = {}


def agregar_historial(chat_id: int, role: str, content: str):
    """Agrega un mensaje al historial del chat."""
    if chat_id not in _historiales:
        _historiales[chat_id] = []
    _historiales[chat_id].append({"role": role, "content": content})
    if len(_historiales[chat_id]) > MAX_HISTORIAL:
        _historiales[chat_id] = _historiales[chat_id][-MAX_HISTORIAL:]


def obtener_historial(chat_id: int) -> list:
    """Retorna el historial del chat."""
    return _historiales.get(chat_id, [])


def process_update(update: dict):
    """Procesa un update de Telegram (mensaje o callback)."""
    message = update.get("message")
    if not message:
        return

    chat_id = message.get("chat", {}).get("id")
    text = message.get("text", "").strip()

    if not chat_id or not text:
        return

    # Verificar autorizacion
    if not is_authorized(chat_id):
        send_message(chat_id, "No autorizado. Este bot es privado.", parse_mode="")
        return

    # Indicador de escritura
    send_typing(chat_id)

    # Comandos slash
    if text.startswith("/"):
        return _handle_command(chat_id, text)

    # Verificar si hay una confirmacion pendiente
    if chat_id in _pending_confirmations:
        return _handle_confirmation(chat_id, text)

    # Mensaje de lenguaje natural -> procesar con Gemini + servicios
    return _handle_natural_language(chat_id, text)


def _handle_command(chat_id: int, text: str):
    """Despacha comandos slash."""
    # Extraer comando (sin @botname)
    parts = text.split()
    cmd = parts[0].lower().split("@")[0]
    args = " ".join(parts[1:]) if len(parts) > 1 else ""

    if cmd == "/start":
        handle_start(chat_id)
    elif cmd in ("/ayuda", "/help"):
        handle_ayuda(chat_id)
    elif cmd == "/labels":
        _handle_labels(chat_id)
    elif cmd == "/buscar":
        if args:
            _handle_buscar(chat_id, args)
        else:
            send_message(chat_id, "Uso: /buscar TEXTO\nEjemplo: /buscar tareo mara")
    elif cmd == "/ultimo":
        _handle_ultimo(chat_id)
    elif cmd == "/regla":
        _handle_regla(chat_id, args)
    elif cmd == "/borrar_regla":
        _handle_borrar_regla(chat_id, args)
    elif cmd == "/memoria":
        _handle_memoria(chat_id)
    else:
        send_message(chat_id, f"Comando no reconocido: {cmd}\nUsa /ayuda para ver los comandos.")


def _handle_labels(chat_id: int):
    """Lista las etiquetas de Gmail."""
    try:
        from services.gmail_service import listar_labels
        from auth_gmail import autenticar_gmail

        service = autenticar_gmail()
        labels = listar_labels(service)
        if labels:
            msg = "*Etiquetas de Gmail:*\n\n"
            for label in sorted(labels):
                msg += f"- {label}\n"
            send_message(chat_id, msg)
        else:
            send_message(chat_id, "No se encontraron etiquetas.")
    except Exception as e:
        send_message(chat_id, f"Error al obtener etiquetas: {e}", parse_mode="")


def _handle_buscar(chat_id: int, query: str):
    """Busca correos con query directa."""
    try:
        from services.gmail_service import buscar_emails, formatear_lista_emails
        from auth_gmail import autenticar_gmail

        service = autenticar_gmail()
        emails = buscar_emails(service, query, max_results=5)
        if emails:
            msg = formatear_lista_emails(emails, f"Busqueda: {query}")
            send_message(chat_id, msg)
        else:
            send_message(chat_id, f"No se encontraron correos para: _{query}_")
    except Exception as e:
        send_message(chat_id, f"Error en busqueda: {e}", parse_mode="")


def _handle_ultimo(chat_id: int):
    """Muestra el ultimo correo recibido."""
    try:
        from services.gmail_service import buscar_emails, obtener_email_detalle
        from auth_gmail import autenticar_gmail

        service = autenticar_gmail()
        emails = buscar_emails(service, "in:inbox", max_results=1)
        if emails:
            detalle = obtener_email_detalle(service, emails[0]["id"])
            msg = _formatear_detalle_email(detalle)
            send_message(chat_id, msg)
        else:
            send_message(chat_id, "No hay correos en la bandeja.")
    except Exception as e:
        send_message(chat_id, f"Error: {e}", parse_mode="")


def _handle_regla(chat_id: int, args: str):
    """Agrega una regla permanente."""
    from services.memory_service import agregar_regla
    if not args:
        send_message(chat_id, (
            "Uso: /regla TEXTO\n\n"
            "Ejemplos:\n"
            "_/regla el tareo siempre tiene adjunto Excel_\n"
            "_/regla el tareo de Mara lo envia Melani_\n"
            "_/regla cuando pida resumen, incluir conteo por obra_"
        ))
        return
    msg = agregar_regla(args)
    send_message(chat_id, msg)


def _handle_borrar_regla(chat_id: int, args: str):
    """Elimina una regla por numero."""
    from services.memory_service import eliminar_regla
    try:
        idx = int(args.strip())
        msg = eliminar_regla(idx)
    except (ValueError, TypeError):
        msg = "Uso: /borrar_regla NUMERO\nEjemplo: /borrar_regla 2"
    send_message(chat_id, msg)


def _handle_memoria(chat_id: int):
    """Muestra la memoria guardada (reglas + patrones aprendidos)."""
    from services.memory_service import listar_reglas, obtener_preferencias, _cargar
    mem = _cargar()

    msg = "*Memoria del Bot*\n\n"

    # Reglas
    reglas = listar_reglas()
    if reglas:
        msg += "*Reglas fijas:*\n"
        for i, r in enumerate(reglas, 1):
            msg += f"  {i}. {r['texto']}\n"
        msg += f"\n_Borrar con /borrar\\_regla NUMERO_\n\n"
    else:
        msg += "Sin reglas definidas. Usa /regla para agregar.\n\n"

    # Correcciones
    correcciones = mem.get("correcciones", [])
    if correcciones:
        msg += f"*Correcciones aprendidas:* {len(correcciones)}\n"
        for c in correcciones[-5:]:
            msg += f"  - \"{c['original']}\" -> {c['correccion']}\n"
        msg += "\n"

    # Queries frecuentes
    queries = mem.get("queries_frecuentes", {})
    frecuentes = sorted(
        [(k, v) for k, v in queries.items() if v.get("count", 0) > 1],
        key=lambda x: x[1]["count"],
        reverse=True,
    )[:5]
    if frecuentes:
        msg += "*Consultas frecuentes:*\n"
        for patron, info in frecuentes:
            msg += f"  - \"{patron}\" ({info['count']}x)\n"

    send_message(chat_id, msg)


def _handle_natural_language(chat_id: int, text: str):
    """Procesa mensajes en lenguaje natural con LLM."""
    try:
        from services.gemini_service import parse_intent, format_response
        from services.gmail_service import ejecutar_accion_gmail
        from services.memory_service import registrar_query, registrar_correccion
        from auth_gmail import autenticar_gmail

        # Guardar mensaje del usuario
        agregar_historial(chat_id, "user", text)

        # Detectar correccion ("me refiero a...", "no, quiero...")
        text_lower = text.lower().strip()
        es_correccion = any(text_lower.startswith(p) for p in [
            "me refiero", "no,", "no ", "quiero decir", "osea",
            "o sea", "mejor", "quise decir",
        ])

        # Parsear intent con LLM
        historial = obtener_historial(chat_id)
        intent = parse_intent(text, historial)

        if not intent:
            send_message(chat_id, "No entendi tu solicitud. Intenta reformularla o usa /ayuda.")
            return

        # Si es correccion, registrarla para aprender
        if es_correccion and len(historial) >= 2:
            msg_anterior = historial[-2].get("content", "") if len(historial) >= 2 else ""
            if msg_anterior:
                registrar_correccion(msg_anterior, text, intent)
                print(f"[MEMORIA] Correccion registrada: '{msg_anterior}' -> '{text}'")

        action = intent.get("action", "")

        # Acciones que requieren confirmacion
        if action in ("send_email", "forward_email", "reply_email"):
            _pending_confirmations[chat_id] = intent
            preview = _generar_preview_accion(intent)
            send_message(chat_id, preview)
            return

        # Ejecutar accion
        service = autenticar_gmail()
        resultado = ejecutar_accion_gmail(service, intent)

        # Proteger contra resultado None
        if not resultado or not isinstance(resultado, dict):
            resultado = {"tipo": "error", "mensaje": "No se obtuvo resultado de la accion."}

        # Determinar si fue exitoso
        exitoso = True
        if resultado.get("tipo") == "error":
            exitoso = False
        elif resultado.get("tipo") == "lista_emails" and not resultado.get("emails"):
            exitoso = False

        # Registrar en memoria adaptativa
        registrar_query(text, intent, exitoso)

        # Formatear respuesta con LLM
        respuesta = format_response(resultado, text, action)

        # Guardar respuesta en historial
        agregar_historial(chat_id, "assistant", respuesta)

        # Enviar (truncar a 4096 chars de Telegram)
        if len(respuesta) > 4096:
            for i in range(0, len(respuesta), 4096):
                send_message(chat_id, respuesta[i:i+4096])
        else:
            send_message(chat_id, respuesta)

    except Exception as e:
        print(f"[HANDLER] Error procesando mensaje: {e}")
        send_message(chat_id, f"Error procesando tu solicitud: {e}", parse_mode="")


def _handle_confirmation(chat_id: int, text: str):
    """Maneja respuestas de confirmacion (si/no) para acciones sensibles."""
    intent = _pending_confirmations.pop(chat_id, None)
    if not intent:
        return

    respuesta_lower = text.lower().strip()

    if respuesta_lower in ("si", "sí", "yes", "confirmar", "dale", "ok"):
        try:
            from services.gmail_service import ejecutar_accion_gmail
            from auth_gmail import autenticar_gmail

            send_typing(chat_id)
            service = autenticar_gmail()
            resultado = ejecutar_accion_gmail(service, intent)
            send_message(chat_id, f"Listo. {resultado.get('mensaje', 'Accion completada.')}")
        except Exception as e:
            send_message(chat_id, f"Error ejecutando accion: {e}", parse_mode="")
    else:
        send_message(chat_id, "Accion cancelada.")


def _generar_preview_accion(intent: dict) -> str:
    """Genera un preview de la accion para pedir confirmacion."""
    action = intent.get("action", "")
    params = intent.get("params", {})

    if action == "send_email":
        to = params.get("recipient", "?")
        subject = params.get("subject", "(sin asunto)")
        body = params.get("body", "(sin contenido)")
        return (
            f"*Enviar correo:*\n"
            f"Para: {to}\n"
            f"Asunto: {subject}\n"
            f"Contenido: _{body}_\n\n"
            f"Confirmar? (si/no)"
        )
    elif action == "forward_email":
        to = params.get("recipient", "?")
        return f"*Reenviar correo a:* {to}\nConfirmar? (si/no)"
    elif action == "reply_email":
        body = params.get("body", "(sin contenido)")
        return f"*Responder con:* _{body}_\nConfirmar? (si/no)"

    return "Confirmar accion? (si/no)"


def _formatear_detalle_email(detalle: dict) -> str:
    """Formatea un email completo para mostrar en Telegram."""
    headers = detalle.get("headers", {})
    de = headers.get("From", "?")
    para = headers.get("To", "?")
    asunto = headers.get("Subject", "(sin asunto)")
    fecha = headers.get("Date", "?")
    cuerpo = detalle.get("body_text", "")
    adjuntos = detalle.get("attachments", [])

    msg = f"*{asunto}*\n"
    msg += f"De: {de}\n"
    msg += f"Para: {para}\n"
    msg += f"Fecha: {fecha}\n"

    if adjuntos:
        msg += f"Adjuntos: {len(adjuntos)} archivo(s)\n"
        for adj in adjuntos:
            msg += f"  - {adj.get('filename', '?')}\n"

    msg += f"\n{cuerpo[:2000]}"

    if len(cuerpo) > 2000:
        msg += "\n\n_(contenido truncado)_"

    return msg
