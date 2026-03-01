"""
Modo polling local para desarrollo y pruebas.
No requiere webhook ni Cloud Run - corre directamente en tu PC.

Uso:
  python test_local.py
"""
import time
import requests
from bot.handler import process_update
from config import TELEGRAM_BOT_TOKEN

POLL_INTERVAL = 1  # segundos entre cada poll


def main():
    """Loop de polling: obtiene updates de Telegram y los procesa."""
    print("=" * 50)
    print("  Gmail Bot Telegram - Modo Polling Local")
    print("=" * 50)

    if not TELEGRAM_BOT_TOKEN:
        print("[ERROR] TELEGRAM_BOT_TOKEN no configurado.")
        print("Crea un archivo .env con: TELEGRAM_BOT_TOKEN=tu_token")
        return

    # Eliminar webhook existente para usar polling
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/deleteWebhook"
    requests.post(url, timeout=10)
    print("[OK] Webhook eliminado. Modo polling activo.")

    # Obtener info del bot
    me_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getMe"
    resp = requests.get(me_url, timeout=10)
    if resp.status_code == 200:
        bot_info = resp.json().get("result", {})
        print(f"[OK] Bot: @{bot_info.get('username', '?')}")
    else:
        print(f"[ERROR] No se pudo conectar al bot: {resp.text}")
        return

    print("[OK] Esperando mensajes... (Ctrl+C para detener)\n")

    offset = 0
    while True:
        try:
            # Obtener updates pendientes
            get_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getUpdates"
            params = {"offset": offset, "timeout": 30, "limit": 10}
            resp = requests.get(get_url, params=params, timeout=35)

            if resp.status_code != 200:
                print(f"[WARN] Error en getUpdates: {resp.status_code}")
                time.sleep(5)
                continue

            updates = resp.json().get("result", [])

            for update in updates:
                offset = update["update_id"] + 1
                msg = update.get("message", {})
                text = msg.get("text", "")
                chat = msg.get("chat", {})
                user = msg.get("from", {})

                if text:
                    print(f"[MSG] {user.get('first_name', '?')} (chat:{chat.get('id')}): {text}")

                process_update(update)

        except KeyboardInterrupt:
            print("\n[OK] Bot detenido.")
            break
        except Exception as e:
            print(f"[ERROR] {e}")
            time.sleep(5)


if __name__ == "__main__":
    main()
