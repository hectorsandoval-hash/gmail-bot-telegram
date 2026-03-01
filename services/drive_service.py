"""
Servicio de Google Drive API.
Buscar, listar y descargar archivos de Drive.
Adaptado de: gmail-tareo-diario/agente_verificador_drive.py,
              gmail-comparativos-agent/drive_reader.py
"""
import io
import re


def listar_archivos_carpeta(drive_service, folder_id: str, max_results: int = 20) -> list:
    """Lista archivos en una carpeta de Drive."""
    try:
        query = f"'{folder_id}' in parents and trashed = false"
        results = drive_service.files().list(
            q=query,
            fields="files(id, name, mimeType, createdTime, modifiedTime, size)",
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
            pageSize=max_results,
            orderBy="modifiedTime desc",
        ).execute()
        return results.get("files", [])
    except Exception as e:
        print(f"[DRIVE] Error listando carpeta: {e}")
        return []


def buscar_archivos(drive_service, query: str, max_results: int = 10) -> list:
    """Busca archivos en Drive por nombre o contenido."""
    try:
        search_query = f"name contains '{query}' and trashed = false"
        results = drive_service.files().list(
            q=search_query,
            fields="files(id, name, mimeType, createdTime, modifiedTime, size, parents)",
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
            pageSize=max_results,
            orderBy="modifiedTime desc",
        ).execute()
        return results.get("files", [])
    except Exception as e:
        print(f"[DRIVE] Error buscando: {e}")
        return []


def descargar_archivo(drive_service, file_id: str) -> tuple:
    """
    Descarga un archivo de Drive.
    Retorna: (bytes, metadata_dict)
    """
    try:
        # Obtener metadata
        metadata = drive_service.files().get(
            fileId=file_id,
            fields="id, name, mimeType, size",
            supportsAllDrives=True,
        ).execute()

        mime_type = metadata.get("mimeType", "")

        # Google Docs/Sheets/Slides -> exportar
        if mime_type.startswith("application/vnd.google-apps."):
            export_mime = _get_export_mime(mime_type)
            if export_mime:
                content = drive_service.files().export(
                    fileId=file_id, mimeType=export_mime
                ).execute()
                metadata["exportedMimeType"] = export_mime
                return content, metadata

        # Archivo normal -> descargar
        request = drive_service.files().get_media(
            fileId=file_id, supportsAllDrives=True
        )
        content = request.execute()
        return content, metadata

    except Exception as e:
        print(f"[DRIVE] Error descargando: {e}")
        return None, {}


def obtener_metadata(drive_service, file_id: str) -> dict:
    """Obtiene metadata de un archivo."""
    try:
        return drive_service.files().get(
            fileId=file_id,
            fields="id, name, mimeType, createdTime, modifiedTime, size, parents, webViewLink",
            supportsAllDrives=True,
        ).execute()
    except Exception as e:
        print(f"[DRIVE] Error obteniendo metadata: {e}")
        return {}


def buscar_carpeta(drive_service, nombre: str, parent_id: str = None) -> dict:
    """Busca una carpeta por nombre (con matching flexible)."""
    try:
        query = f"mimeType = 'application/vnd.google-apps.folder' and name contains '{nombre}' and trashed = false"
        if parent_id:
            query = f"'{parent_id}' in parents and " + query

        results = drive_service.files().list(
            q=query,
            fields="files(id, name, createdTime)",
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
            pageSize=5,
        ).execute()

        files = results.get("files", [])
        if files:
            return files[0]  # Primera coincidencia
        return {}
    except Exception as e:
        print(f"[DRIVE] Error buscando carpeta: {e}")
        return {}


def extraer_links_drive(texto: str) -> list:
    """Extrae links de Google Drive de un texto."""
    patterns = [
        r"https?://drive\.google\.com/(?:file/d/|open\?id=|drive/folders/)([a-zA-Z0-9_-]+)",
        r"https?://docs\.google\.com/(?:spreadsheets|document|presentation)/d/([a-zA-Z0-9_-]+)",
    ]
    links = []
    for pattern in patterns:
        matches = re.findall(pattern, texto)
        for file_id in matches:
            links.append(file_id)
    return list(set(links))


# ============================================================
# EJECUTAR ACCION (dispatcher desde gmail_service)
# ============================================================

def ejecutar_accion_drive(drive_service, params: dict) -> dict:
    """Ejecuta una accion de Drive basada en parametros."""

    if params.get("folder_id"):
        archivos = listar_archivos_carpeta(drive_service, params["folder_id"])
        return {
            "tipo": "drive_archivos",
            "archivos": [
                {
                    "nombre": f.get("name"),
                    "tipo": f.get("mimeType"),
                    "modificado": f.get("modifiedTime"),
                }
                for f in archivos
            ],
        }

    if params.get("file_id"):
        content, metadata = descargar_archivo(drive_service, params["file_id"])
        if content:
            from services.attachment_service import procesar_adjunto
            filename = metadata.get("name", "archivo")
            mime_type = metadata.get("mimeType", "")
            resultado = procesar_adjunto(content, filename, mime_type)
            return {"tipo": "drive_archivo", "archivo": resultado}
        return {"tipo": "error", "mensaje": "No se pudo descargar el archivo."}

    if params.get("search"):
        archivos = buscar_archivos(drive_service, params["search"])
        return {
            "tipo": "drive_busqueda",
            "archivos": [
                {
                    "nombre": f.get("name"),
                    "tipo": f.get("mimeType"),
                    "id": f.get("id"),
                }
                for f in archivos
            ],
        }

    return {"tipo": "error", "mensaje": "Parametros insuficientes para operacion de Drive."}


# ============================================================
# HELPERS
# ============================================================

def _get_export_mime(google_mime: str) -> str:
    """Retorna el mime type de exportacion para archivos de Google."""
    mapping = {
        "application/vnd.google-apps.spreadsheet": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.google-apps.document": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.google-apps.presentation": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    }
    return mapping.get(google_mime, "")
