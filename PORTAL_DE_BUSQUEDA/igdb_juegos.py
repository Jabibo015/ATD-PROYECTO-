# =============================================================================
# igdb_juegos.py - Acceso a la API de IGDB (Twitch) para videojuegos. Necesita IGDB_CLIENT_ID y
# IGDB_CLIENT_SECRET en el .env.
# Conexión: socket_servidor.py lo usa para las candidatas; servicios.py lo usa para la ficha de
# referencia que imdb_juegos, metacritic_juegos y backloggd_juegos comparan con sus webs
# (a través de matching_juegos.py).
# =============================================================================

import os
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

CLIENT_ID = os.getenv("IGDB_CLIENT_ID")
CLIENT_SECRET = os.getenv("IGDB_CLIENT_SECRET")
URL_TOKEN = "https://id.twitch.tv/oauth2/token"
URL_JUEGOS = "https://api.igdb.com/v4/games"
URL_TTB = "https://api.igdb.com/v4/game_time_to_beats"

CAMPOS = ("id,name,alternative_names.name,first_release_date,rating,rating_count,"
          "game_type.type,genres.name,themes.name,game_modes.name,"
          "player_perspectives.name,platforms.name,cover.image_id")


_headers = None


# Obtiene el token de Twitch necesario para llamar a IGDB. Se pide una sola vez y se guarda en
# caché. Conexión: lo usa _consulta.
def _obtener_headers():
    """Pide el token de Twitch una sola vez."""
    global _headers
    if _headers is None:
        r = requests.post(URL_TOKEN, data={
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
            "grant_type": "client_credentials",
        })
        r.raise_for_status()
        _headers = {"Client-ID": CLIENT_ID, "Authorization": "Bearer " + r.json()["access_token"]}
    return _headers


# Hace una consulta POST a un endpoint de IGDB y devuelve el JSON. Es el único punto que habla
# con la API; lo usan el resto de funciones de este archivo.
def _consulta(url, cuerpo):
    r = requests.post(url, headers=_obtener_headers(), data=cuerpo, timeout=30)
    r.raise_for_status()
    return r.json()


# Convierte first_release_date (timestamp Unix) en año; None si el juego no tiene fecha.
# Conexión: la usan _construir_ficha, buscar_candidatas y buscar_juego.
def _anio(juego):
    ts = juego.get("first_release_date")
    return datetime.fromtimestamp(ts, timezone.utc).year if ts else None


# Consulta a IGDB cuántos minutos hacen falta para acabar el juego (game_time_to_beats).
# Devuelve None si no hay dato. Conexión: la usa _construir_ficha; ese valor es la "duración"
# que matching_juegos compara con Backloggd.
def _tiempo_en_acabar(id_igdb):
    """Minutos para acabar el juego (tiempo 'normal'). None si IGDB no lo tiene."""
    try:
        datos = _consulta(URL_TTB, f"fields normally,hastily,completely; where game_id = {id_igdb}; limit 1;")
        if datos:
            seg = datos[0].get("normally") or datos[0].get("hastily") or datos[0].get("completely")
            return round(seg / 60) if seg else None
    except Exception:
        pass
    return None


# Convierte un juego bruto de IGDB en la ficha del proyecto: nombre, títulos alternativos (para
# emparejar), año, duración, nota, géneros, plataformas... Conexión: la usan obtener_detalles
# y buscar_juego.
def _construir_ficha(j):
    titulos = [j["name"]] + [a["name"] for a in j.get("alternative_names", [])][:15]
    return {
        "id_igdb": j["id"],
        "name": j["name"],
        "titulos": list(dict.fromkeys(titulos)),     # nombre + alternativos, para emparejar
        "year": _anio(j),
        "runtime": _tiempo_en_acabar(j["id"]),
        "user_score": round(j["rating"], 2) if j.get("rating") is not None else None,
        "category": (j.get("game_type") or {}).get("type"),
        "genres": [g["name"] for g in j.get("genres", [])],
        "themes": [t["name"] for t in j.get("themes", [])],
        "game_modes": [m["name"] for m in j.get("game_modes", [])],
        "player_perspective": [p["name"] for p in j.get("player_perspectives", [])],
        "platforms": [p["name"] for p in j.get("platforms", [])],
    }


# Busca juegos por título en IGDB y devuelve hasta max_resultados resultados brutos.
# Conexión: la usa socket_servidor.candidatas_videojuego.
def buscar_candidatas(titulo, anio=None, max_resultados=5):
    """Candidatas de IGDB (sin input) para que el usuario elija en la app."""
    titulo_q = titulo.replace('"', '\\"')
    candidatos = _consulta(URL_JUEGOS, f'search "{titulo_q}"; fields {CAMPOS}; limit 10;')
    if anio:
        con_anio = [c for c in candidatos if _anio(c) == int(anio)]
        candidatos = con_anio or candidatos
    return candidatos[:max_resultados]


# Devuelve la ficha completa de un juego por su id de IGDB (None si no existe).
# Conexión: servicios.procesar_videojuego la usa como referencia para emparejar en imdb_juegos,
# metacritic_juegos y backloggd_juegos.
def obtener_detalles(id_igdb):
    """Ficha completa de un juego a partir de su id de IGDB."""
    datos = _consulta(URL_JUEGOS, f"fields {CAMPOS}; where id = {id_igdb}; limit 1;")
    return _construir_ficha(datos[0]) if datos else None


# Versión interactiva de consola (usa input()): busca, deja elegir y devuelve la ficha.

def buscar_juego(titulo, anio=None):
    """Devuelve los atributos de IGDB de un videojuego (o None)."""
    titulo_q = titulo.replace('"', '\\"')
    candidatos = _consulta(URL_JUEGOS, f'search "{titulo_q}"; fields {CAMPOS}; limit 10;')
    if anio:
        con_anio = [c for c in candidatos if _anio(c) == int(anio)]
        candidatos = con_anio or candidatos
    candidatos = candidatos[:5]
    if not candidatos:
        return None

    if len(candidatos) > 1:
        print("\nCoincidencias en IGDB:")
        for i, c in enumerate(candidatos, 1):
            print(f"  {i}. {c['name']} ({_anio(c) or '????'})")
        eleccion = input("Elige número [1]: ").strip()
        indice = int(eleccion) - 1 if eleccion.isdigit() and 0 < int(eleccion) <= len(candidatos) else 0
    else:
        indice = 0
    return _construir_ficha(candidatos[indice])
