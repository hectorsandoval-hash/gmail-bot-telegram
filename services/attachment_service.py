"""
Servicio de procesamiento de adjuntos.
Soporta Excel (xlsx/xlsm), PDF y archivos de texto.
Adaptado de: gmail-tareo-diario/agente_extractor_excel.py,
              val-semanal-agent/agente_excel.py
"""
import io


def procesar_adjunto(file_bytes: bytes, filename: str, mime_type: str) -> dict:
    """
    Procesa un adjunto y extrae su contenido como texto.
    Retorna: {filename, tipo, contenido, error}
    """
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""

    try:
        if ext in ("xlsx", "xls", "xlsm"):
            return procesar_excel(file_bytes, filename)
        elif ext == "pdf":
            return procesar_pdf(file_bytes, filename)
        elif ext in ("txt", "csv", "log"):
            return procesar_texto(file_bytes, filename)
        elif ext in ("doc", "docx"):
            return procesar_word(file_bytes, filename)
        else:
            return {
                "filename": filename,
                "tipo": ext or "desconocido",
                "contenido": None,
                "error": f"Tipo de archivo no soportado: {ext}",
            }
    except Exception as e:
        return {
            "filename": filename,
            "tipo": ext,
            "contenido": None,
            "error": str(e),
        }


def procesar_excel(file_bytes: bytes, filename: str) -> dict:
    """
    Extrae datos de un archivo Excel.
    Lee todas las hojas y retorna contenido como texto tabular.
    """
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(file_bytes), data_only=True, read_only=True)

    contenido = []
    resumen = {
        "hojas": len(wb.sheetnames),
        "nombres_hojas": wb.sheetnames,
    }

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        filas = []
        max_filas = 100  # Limitar para no exceder tokens
        count = 0

        for row in ws.iter_rows(values_only=True):
            if count >= max_filas:
                filas.append("... (mas filas)")
                break

            # Filtrar filas completamente vacias
            valores = [str(cell) if cell is not None else "" for cell in row]
            if any(v.strip() for v in valores):
                filas.append(" | ".join(valores))
                count += 1

        if filas:
            contenido.append(f"\n--- Hoja: {sheet_name} ({count} filas) ---\n")
            contenido.append("\n".join(filas))

    wb.close()

    return {
        "filename": filename,
        "tipo": "excel",
        "contenido": "\n".join(contenido),
        "resumen": resumen,
        "error": None,
    }


def procesar_pdf(file_bytes: bytes, filename: str) -> dict:
    """Extrae texto de un archivo PDF."""
    from PyPDF2 import PdfReader

    reader = PdfReader(io.BytesIO(file_bytes))
    texto = []
    max_paginas = 20  # Limitar

    for i, page in enumerate(reader.pages):
        if i >= max_paginas:
            texto.append(f"\n... ({len(reader.pages) - max_paginas} paginas mas)")
            break
        page_text = page.extract_text() or ""
        if page_text.strip():
            texto.append(f"--- Pagina {i + 1} ---\n{page_text}")

    return {
        "filename": filename,
        "tipo": "pdf",
        "contenido": "\n".join(texto),
        "resumen": {"paginas": len(reader.pages)},
        "error": None,
    }


def procesar_texto(file_bytes: bytes, filename: str) -> dict:
    """Lee un archivo de texto plano."""
    try:
        contenido = file_bytes.decode("utf-8")
    except UnicodeDecodeError:
        contenido = file_bytes.decode("latin-1", errors="replace")

    # Limitar tamaño
    if len(contenido) > 10000:
        contenido = contenido[:10000] + "\n... (contenido truncado)"

    return {
        "filename": filename,
        "tipo": "texto",
        "contenido": contenido,
        "error": None,
    }


def procesar_word(file_bytes: bytes, filename: str) -> dict:
    """Extrae texto de un archivo Word (.docx)."""
    try:
        from docx import Document
        doc = Document(io.BytesIO(file_bytes))
        texto = "\n".join(p.text for p in doc.paragraphs if p.text.strip())

        if len(texto) > 10000:
            texto = texto[:10000] + "\n... (contenido truncado)"

        return {
            "filename": filename,
            "tipo": "word",
            "contenido": texto,
            "error": None,
        }
    except ImportError:
        return {
            "filename": filename,
            "tipo": "word",
            "contenido": None,
            "error": "Libreria python-docx no instalada.",
        }
