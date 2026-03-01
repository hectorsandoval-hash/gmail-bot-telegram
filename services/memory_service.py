"""
Servicio de memoria persistente para el bot.
- Reglas fijas: definidas por el usuario con /regla
- Memoria adaptativa: patrones aprendidos automaticamente
Almacenamiento: archivo JSON local (memoria.json)
"""
import json
import os
from datetime import datetime
from config import BASE_DIR, PERU_TZ

MEMORY_FILE = os.path.join(BASE_DIR, "memoria.json")

# Estructura por defecto
_DEFAULT_MEMORY = {
    "reglas": [],
    "correcciones": [],
    "queries_frecuentes": {},
    "preferencias": {},
}


def _cargar() -> dict:
    """Carga la memoria desde archivo."""
    if os.path.exists(MEMORY_FILE):
        try:
            with open(MEMORY_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            pass
    return _DEFAULT_MEMORY.copy()


def _guardar(data: dict):
    """Guarda la memoria a archivo."""
    with open(MEMORY_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ============================================================
# REGLAS FIJAS (definidas por el usuario)
# ============================================================

def agregar_regla(texto: str) -> str:
    """Agrega una regla fija. Retorna mensaje de confirmacion."""
    mem = _cargar()
    ahora = datetime.now(PERU_TZ).strftime("%Y-%m-%d %H:%M")
    mem["reglas"].append({"texto": texto, "fecha": ahora})
    _guardar(mem)
    return f"Regla guardada: \"{texto}\""


def eliminar_regla(indice: int) -> str:
    """Elimina una regla por indice (1-based)."""
    mem = _cargar()
    idx = indice - 1
    if 0 <= idx < len(mem["reglas"]):
        eliminada = mem["reglas"].pop(idx)
        _guardar(mem)
        return f"Regla eliminada: \"{eliminada['texto']}\""
    return f"Indice invalido. Hay {len(mem['reglas'])} reglas."


def listar_reglas() -> list:
    """Retorna lista de reglas."""
    mem = _cargar()
    return mem.get("reglas", [])


# ============================================================
# MEMORIA ADAPTATIVA
# ============================================================

def registrar_query(texto_usuario: str, intent: dict, exitoso: bool):
    """Registra una consulta para aprender patrones."""
    mem = _cargar()
    queries = mem.get("queries_frecuentes", {})

    # Normalizar texto
    key = texto_usuario.lower().strip()
    # Agrupar por patron (primeras 5 palabras)
    palabras = key.split()[:5]
    patron = " ".join(palabras)

    if patron not in queries:
        queries[patron] = {
            "count": 0,
            "ultimo_intent": None,
            "exitoso": 0,
            "fallido": 0,
        }

    queries[patron]["count"] += 1
    queries[patron]["ultimo_intent"] = intent
    if exitoso:
        queries[patron]["exitoso"] += 1
    else:
        queries[patron]["fallido"] += 1

    mem["queries_frecuentes"] = queries

    # Limpiar queries antiguos (max 50)
    if len(queries) > 50:
        sorted_keys = sorted(queries, key=lambda k: queries[k]["count"])
        for k in sorted_keys[:len(queries) - 50]:
            del queries[k]

    _guardar(mem)


def registrar_correccion(mensaje_original: str, correccion: str, intent_corregido: dict):
    """Registra cuando el usuario corrige al bot (ej: 'me refiero al tareo')."""
    mem = _cargar()
    ahora = datetime.now(PERU_TZ).strftime("%Y-%m-%d %H:%M")

    mem["correcciones"].append({
        "original": mensaje_original,
        "correccion": correccion,
        "intent": intent_corregido,
        "fecha": ahora,
    })

    # Max 30 correcciones
    if len(mem["correcciones"]) > 30:
        mem["correcciones"] = mem["correcciones"][-30:]

    _guardar(mem)


def guardar_preferencia(clave: str, valor):
    """Guarda una preferencia del usuario."""
    mem = _cargar()
    mem["preferencias"][clave] = valor
    _guardar(mem)


def obtener_preferencias() -> dict:
    """Retorna preferencias del usuario."""
    mem = _cargar()
    return mem.get("preferencias", {})


# ============================================================
# CONTEXTO PARA EL LLM
# ============================================================

def obtener_contexto_memoria() -> str:
    """Genera texto de contexto con reglas y patrones para el system prompt del LLM."""
    mem = _cargar()
    partes = []

    # Reglas fijas
    reglas = mem.get("reglas", [])
    if reglas:
        partes.append("REGLAS DEL USUARIO (siempre seguir):")
        for i, r in enumerate(reglas, 1):
            partes.append(f"  {i}. {r['texto']}")

    # Correcciones aprendidas
    correcciones = mem.get("correcciones", [])
    if correcciones:
        partes.append("\nCORRECCIONES APRENDIDAS (evitar repetir errores):")
        # Agrupar correcciones similares
        vistos = set()
        for c in correcciones[-10:]:
            clave = f"{c['original']} -> {c['correccion']}"
            if clave not in vistos:
                vistos.add(clave)
                partes.append(f"  - Cuando dice \"{c['original']}\", se refiere a: {c['correccion']}")

    # Queries frecuentes exitosos
    queries = mem.get("queries_frecuentes", {})
    frecuentes = sorted(
        [(k, v) for k, v in queries.items() if v.get("exitoso", 0) > 1],
        key=lambda x: x[1]["count"],
        reverse=True,
    )[:5]
    if frecuentes:
        partes.append("\nCONSULTAS FRECUENTES (usar como referencia):")
        for patron, info in frecuentes:
            intent = info.get("ultimo_intent", {})
            if intent:
                partes.append(f"  - \"{patron}\" -> {json.dumps(intent, ensure_ascii=False)}")

    # Preferencias
    prefs = mem.get("preferencias", {})
    if prefs:
        partes.append("\nPREFERENCIAS DEL USUARIO:")
        for k, v in prefs.items():
            partes.append(f"  - {k}: {v}")

    return "\n".join(partes) if partes else ""
