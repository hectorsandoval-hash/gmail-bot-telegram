"""
Middleware de autorizacion para el bot de Telegram.
Restringe el acceso solo a chat IDs autorizados.
"""
from config import AUTHORIZED_CHAT_IDS


def is_authorized(chat_id: int) -> bool:
    """Verifica si el chat_id esta autorizado para usar el bot."""
    if not AUTHORIZED_CHAT_IDS:
        # Si no hay IDs configurados, bloquear todo por seguridad
        return False
    return chat_id in AUTHORIZED_CHAT_IDS
