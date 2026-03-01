"""
Comandos slash del bot de Telegram.
/start, /ayuda, /labels, /buscar
"""
import requests
from config import TELEGRAM_BOT_TOKEN


def send_message(chat_id: int, text: str, parse_mode: str = "Markdown"):
    """Envia mensaje a Telegram. Si falla con Markdown, reintenta sin formato."""
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": parse_mode,
        "disable_web_page_preview": True,
    }
    try:
        resp = requests.post(url, json=payload, timeout=15)
        if resp.status_code != 200 and parse_mode:
            # Reintentar sin formato (Markdown invalido)
            payload["parse_mode"] = ""
            requests.post(url, json=payload, timeout=15)
    except Exception as e:
        print(f"[TELEGRAM] Error enviando mensaje: {e}")


def send_typing(chat_id: int):
    """Envia indicador de 'escribiendo...' al chat."""
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendChatAction"
    try:
        requests.post(url, json={"chat_id": chat_id, "action": "typing"}, timeout=5)
    except Exception:
        pass


def handle_start(chat_id: int):
    """Comando /start - Bienvenida."""
    msg = (
        "*Asistente de Email*\n\n"
        "Soy tu asistente personal de correo. "
        "Puedo buscar, leer, resumir y enviar emails desde aqui.\n\n"
        "*Comandos:*\n"
        "/ayuda - Ver esta ayuda\n"
        "/labels - Ver etiquetas de Gmail\n"
        "/buscar TEXTO - Buscar correos\n"
        "/ultimo - Ultimo correo recibido\n"
        "/regla TEXTO - Agregar regla permanente\n"
        "/memoria - Ver reglas y memoria guardada\n\n"
        "*Tambien puedes escribir en lenguaje natural:*\n"
        "_- \"Dame los ultimos correos de Cristian\"_\n"
        "_- \"Resumen del tareo de ayer\"_\n"
        "_- \"Correos urgentes de hoy\"_\n"
        "_- \"Manda un correo a Alicia diciendo...\"_\n"
        "_- \"Reenvia el ultimo tareo a Carlos\"_"
    )
    send_message(chat_id, msg)


def handle_ayuda(chat_id: int):
    """Comando /ayuda - Lista de capacidades."""
    msg = (
        "*Que puedo hacer:*\n\n"
        "1. *Buscar correos* por remitente, etiqueta, fecha o palabras clave\n"
        "2. *Leer correos* y darte un resumen del contenido\n"
        "3. *Leer adjuntos* (Excel, PDF) y extraer la informacion\n"
        "4. *Acceder a Drive* si el correo tiene links a carpetas o archivos\n"
        "5. *Enviar correos* con el texto que me indiques\n"
        "6. *Reenviar correos* con sus adjuntos a otro destinatario\n\n"
        "*Ejemplos:*\n"
        "_- \"Ultimos 5 correos de hoy\"_\n"
        "_- \"Que dice el ultimo correo de Alicia?\"_\n"
        "_- \"Lee el adjunto del tareo de ayer\"_\n"
        "_- \"Envia a cristian: revisa el tareo de Mara\"_\n"
        "_- \"Reenvia el ultimo correo de Beethoven a Alicia\"_"
    )
    send_message(chat_id, msg)
