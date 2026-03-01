"""
Bot Telegram - Polling Worker para GitHub Actions.
Corre durante un turno de N horas y luego se detiene.

Variables de entorno requeridas:
  TELEGRAM_BOT_TOKEN, GH_MODELS_TOKEN, GOOGLE_TOKEN_JSON,
  AUTHORIZED_CHAT_IDS, CONTACT_ALIASES, LABEL_DESCRIPTIONS

Opcionales:
  MAX_RUNTIME_HOURS  (default: 5)
  HORA_FIN           (default: 24, hora Peru para detenerse)
"""
import os
import sys
import time
import signal
import logging
from datetime import datetime, timezone, timedelta

# Configurar logging antes de importar modulos del proyecto
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

# Zona horaria Peru
PERU_TZ = timezone(timedelta(hours=-5))

# Control de parada
_running = True


def _signal_handler(sig, frame):
    global _running
    logger.info("Senal de parada recibida. Finalizando...")
    _running = False


signal.signal(signal.SIGTERM, _signal_handler)
signal.signal(signal.SIGINT, _signal_handler)


def main():
    global _running

    # Parametros de ejecucion
    max_hours = float(os.environ.get("MAX_RUNTIME_HOURS", "5"))
    hora_fin = int(os.environ.get("HORA_FIN", "24"))
    start_time = time.time()
    max_seconds = max_hours * 3600

    logger.info("=" * 50)
    logger.info("  Gmail Bot Telegram - GitHub Actions Worker")
    logger.info("=" * 50)
    logger.info(f"  Max runtime: {max_hours} horas")
    logger.info(f"  Hora fin Peru: {hora_fin}:00")
    logger.info(f"  Hora actual Peru: {datetime.now(PERU_TZ).strftime('%H:%M')}")
    logger.info("=" * 50)

    # Importar despues de configurar logging
    try:
        import requests
        from config import TELEGRAM_BOT_TOKEN
        from bot.handler import process_update
    except ImportError as e:
        logger.error(f"Error importando modulos: {e}")
        logger.error("Asegurate de instalar requirements.txt")
        sys.exit(1)

    if not TELEGRAM_BOT_TOKEN:
        logger.error("TELEGRAM_BOT_TOKEN no configurado.")
        sys.exit(1)

    # Verificar autenticacion Gmail
    try:
        from auth_gmail import autenticar_gmail
        service = autenticar_gmail()
        logger.info("Gmail API autenticado correctamente.")
    except Exception as e:
        logger.error(f"Error autenticando Gmail: {e}")
        logger.warning("El bot continuara pero sin acceso a Gmail.")

    # Eliminar webhook para usar polling
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/deleteWebhook"
    try:
        requests.post(url, timeout=10)
        logger.info("Webhook eliminado. Modo polling activo.")
    except Exception as e:
        logger.warning(f"No se pudo eliminar webhook: {e}")

    # Info del bot
    me_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getMe"
    try:
        resp = requests.get(me_url, timeout=10)
        if resp.status_code == 200:
            bot_info = resp.json().get("result", {})
            logger.info(f"Bot: @{bot_info.get('username', '?')}")
        else:
            logger.error(f"No se pudo conectar al bot: {resp.text}")
            sys.exit(1)
    except Exception as e:
        logger.error(f"Error conectando al bot: {e}")
        sys.exit(1)

    logger.info("Esperando mensajes...\n")

    offset = 0
    msgs_procesados = 0
    errors_consecutivos = 0

    while _running:
        # Verificar tiempo de ejecucion
        elapsed = time.time() - start_time
        if elapsed >= max_seconds:
            logger.info(f"Tiempo maximo alcanzado ({max_hours}h). Finalizando.")
            break

        # Verificar hora Peru
        hora_peru = datetime.now(PERU_TZ).hour
        if hora_peru >= hora_fin:
            logger.info(f"Hora fin alcanzada ({hora_fin}:00 Peru). Finalizando.")
            break

        try:
            get_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getUpdates"
            params = {"offset": offset, "timeout": 25, "limit": 10}
            resp = requests.get(get_url, params=params, timeout=30)

            if resp.status_code != 200:
                errors_consecutivos += 1
                logger.warning(f"Error getUpdates: {resp.status_code} (intento {errors_consecutivos})")
                if errors_consecutivos >= 10:
                    logger.error("Demasiados errores consecutivos. Finalizando.")
                    break
                time.sleep(5)
                continue

            errors_consecutivos = 0
            updates = resp.json().get("result", [])

            for update in updates:
                offset = update["update_id"] + 1
                msg = update.get("message", {})
                text = msg.get("text", "")
                user = msg.get("from", {})
                chat = msg.get("chat", {})

                if text:
                    logger.info(f"[MSG] {user.get('first_name', '?')} (chat:{chat.get('id')}): {text}")

                try:
                    process_update(update)
                    msgs_procesados += 1
                except Exception as e:
                    logger.error(f"Error procesando update: {e}")

        except KeyboardInterrupt:
            logger.info("Ctrl+C recibido.")
            break
        except Exception as e:
            errors_consecutivos += 1
            logger.error(f"Error en polling: {e}")
            if errors_consecutivos >= 10:
                logger.error("Demasiados errores. Finalizando.")
                break
            time.sleep(5)

    # Resumen
    elapsed = time.time() - start_time
    hours = elapsed / 3600
    logger.info("=" * 50)
    logger.info(f"  Sesion finalizada")
    logger.info(f"  Duracion: {hours:.1f} horas")
    logger.info(f"  Mensajes procesados: {msgs_procesados}")
    logger.info("=" * 50)


if __name__ == "__main__":
    main()
