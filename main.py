"""
FastAPI Webhook Server para el Bot de Telegram.
Recibe updates via webhook (Cloud Run) o puede correr en modo polling (local).
"""
import os
import logging
from fastapi import FastAPI, Request, Response

from bot.handler import process_update
from config import TELEGRAM_BOT_TOKEN

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

app = FastAPI(title="Gmail Bot Telegram", version="1.0.0")


@app.post("/webhook")
async def telegram_webhook(request: Request):
    """Recibe updates de Telegram via webhook."""
    try:
        update = await request.json()
        logger.info(f"Update recibido: {update.get('update_id', '?')}")
        process_update(update)
    except Exception as e:
        logger.error(f"Error procesando update: {e}")
    return Response(status_code=200)


@app.get("/health")
async def health():
    """Health check para Cloud Run."""
    return {"status": "ok", "bot": "gmail-bot-telegram"}


@app.on_event("startup")
async def startup():
    """Configura webhook de Telegram al iniciar."""
    webhook_url = os.environ.get("WEBHOOK_URL")
    if webhook_url and TELEGRAM_BOT_TOKEN:
        import requests
        url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/setWebhook"
        resp = requests.post(url, json={"url": f"{webhook_url}/webhook"}, timeout=10)
        if resp.status_code == 200:
            logger.info(f"Webhook configurado: {webhook_url}/webhook")
        else:
            logger.error(f"Error configurando webhook: {resp.text}")
    else:
        logger.warning("WEBHOOK_URL no configurada. Usa test_local.py para modo polling.")


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8080))
    uvicorn.run(app, host="0.0.0.0", port=port)
