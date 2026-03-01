"""
Modulo de autenticacion OAuth2 con Gmail API y Google Drive API.
Soporta ejecucion local (flujo OAuth interactivo) y Cloud Run (token desde env var).
"""
import os
import json
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from config import CREDENTIALS_FILE, TOKEN_FILE, SCOPES, BASE_DIR


_creds = None


def _obtener_credenciales():
    """Obtiene credenciales OAuth2, reutilizando si ya existen."""
    global _creds

    if _creds and _creds.valid:
        return _creds

    creds = None

    # 1. Cloud Run: cargar token desde variable de entorno (Secret Manager)
    token_json_env = os.environ.get("GOOGLE_TOKEN_JSON")
    if token_json_env:
        token_data = json.loads(token_json_env)
        creds = Credentials.from_authorized_user_info(token_data, SCOPES)

    # 2. Archivo local token.json
    if not creds and os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)

    # 3. Refrescar si expiro
    if creds and creds.expired and creds.refresh_token:
        print("[AUTH] Refrescando token expirado...")
        creds.refresh(Request())
        # Guardar token actualizado si estamos en local
        if not os.environ.get("GOOGLE_TOKEN_JSON"):
            with open(TOKEN_FILE, "w") as f:
                f.write(creds.to_json())

    # 4. Si no hay credenciales validas, flujo interactivo (solo local)
    if not creds or not creds.valid:
        if os.environ.get("GOOGLE_TOKEN_JSON") or os.environ.get("K_SERVICE"):
            raise RuntimeError(
                "[AUTH] Token invalido en Cloud Run. "
                "Regenera token.json localmente y actualiza el secreto GOOGLE_TOKEN_JSON."
            )

        if not os.path.exists(CREDENTIALS_FILE):
            raise FileNotFoundError(
                f"[AUTH] credentials.json no encontrado en: {CREDENTIALS_FILE}\n"
                "Descarga las credenciales OAuth2 desde Google Cloud Console."
            )

        print("[AUTH] Iniciando flujo de autorizacion OAuth2...")
        flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
        creds = flow.run_local_server(port=0)

        with open(TOKEN_FILE, "w") as f:
            f.write(creds.to_json())
        print("[AUTH] Token guardado exitosamente.")

    _creds = creds
    return creds


def autenticar_gmail():
    """Retorna el servicio de Gmail API."""
    creds = _obtener_credenciales()
    service = build("gmail", "v1", credentials=creds)
    print("[AUTH] Conectado a Gmail API.")
    return service


def autenticar_drive():
    """Retorna el servicio de Google Drive API (readonly)."""
    creds = _obtener_credenciales()
    service = build("drive", "v3", credentials=creds)
    print("[AUTH] Conectado a Drive API.")
    return service


def obtener_perfil(service):
    """Obtiene el email del usuario autenticado."""
    profile = service.users().getProfile(userId="me").execute()
    return profile.get("emailAddress", "desconocido")
