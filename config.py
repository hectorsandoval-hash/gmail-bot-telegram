"""
Configuracion central del Bot Telegram - Asistente de Email.
Datos sensibles se cargan desde variables de entorno o archivo .env local.
"""
import os
import json
from datetime import timezone, timedelta

# Ruta base del proyecto
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# ============================================================
# Cargar .env local si existe (para desarrollo local)
# En Cloud Run, las variables vienen de Secret Manager
# ============================================================
_env_file = os.path.join(BASE_DIR, ".env")
if os.path.exists(_env_file):
    with open(_env_file, "r", encoding="utf-8") as _f:
        for _line in _f:
            _line = _line.strip()
            if "=" in _line and not _line.startswith("#"):
                _key, _val = _line.split("=", 1)
                _key = _key.strip()
                if _key not in os.environ:
                    os.environ[_key] = _val.strip()

# ============================================================
# TELEGRAM
# ============================================================
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
AUTHORIZED_CHAT_IDS = json.loads(os.environ.get("AUTHORIZED_CHAT_IDS", "[]"))

# ============================================================
# LLM - GitHub Models API (GPT-4o gratuito)
# ============================================================
GH_MODELS_TOKEN = os.environ.get("GH_MODELS_TOKEN", "")
AI_MODEL = os.environ.get("AI_MODEL", "gpt-4o")
AI_MODEL_FALLBACK = "gpt-4o-mini"
AI_API_URL = "https://models.inference.ai.azure.com/chat/completions"

# ============================================================
# OAUTH2 - Gmail y Drive API
# ============================================================
# En local: usa archivos credentials.json y token.json
# En Cloud Run: usa GOOGLE_TOKEN_JSON desde Secret Manager
CREDENTIALS_FILE = os.path.join(BASE_DIR, "credentials.json")
TOKEN_FILE = os.path.join(BASE_DIR, "token.json")

SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/drive.readonly",
]

# ============================================================
# ZONA HORARIA
# ============================================================
PERU_TZ = timezone(timedelta(hours=-5))

# ============================================================
# DIRECTORIOS TEMPORALES
# ============================================================
TEMP_DIR = os.path.join(BASE_DIR, "temp_files")
os.makedirs(TEMP_DIR, exist_ok=True)

# ============================================================
# CONTACTOS - Aliases para resolucion de nombres
# Formato: {"nombre": "nombre@empresa.com", "alias": "otro@empresa.com"}
# ============================================================
CONTACT_ALIASES = json.loads(os.environ.get("CONTACT_ALIASES", "{}"))

# ============================================================
# LABELS - Mapeo de etiquetas conocidas con descripcion
# Formato: {"tareo": "Control diario de personal en obras", ...}
# ============================================================
LABEL_DESCRIPTIONS = json.loads(os.environ.get("LABEL_DESCRIPTIONS", "{}"))

# ============================================================
# OBRAS - Deteccion de obra desde texto
# ============================================================
OBRAS = {
    "BEETHOVEN": ["beethoven", "btv"],
    "BIOMEDICAS": ["biomedica", "biomedicas", "biomed"],
    "ROOSEVELT": ["roosevelt", "franklin"],
    "ALMA MATER": ["alma mater", "mater", "alma"],
    "MARA": ["mara", "cema"],
    "CENEPA": ["cenepa", "heroes"],
}


def detectar_obra(texto):
    """Detecta la obra/proyecto a partir de texto libre."""
    texto_lower = texto.lower()
    for obra, keywords in OBRAS.items():
        for kw in keywords:
            if kw in texto_lower:
                return obra
    return None
