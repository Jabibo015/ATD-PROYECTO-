# =============================================================================
# metacritic_scraper.py - Scraper de Metacritic para películas, sin navegador: usa la API interna
# de la web con requests.
# Conexión: servicios.procesar_pelicula lo importa como metacritic_peliculas y le pasa la ficha de
# TMDb (tmdb_pelis); usa matching.puntuar para elegir la candidata.
# =============================================================================

import os
import time
from urllib.parse import quote # Este modulo es para codificar la consulta en la URL de la API de Metacritic , así como para decodificar los resultados de la API que daban problemas de codificación.

from pathlib import Path
import requests

from matching import puntuar, UMBRAL

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")
API_KEY = os.getenv("API_KEY")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Origin": "https://www.metacritic.com",
    "Referer": "https://www.metacritic.com/",
} # En headers se puede poner cualquier User-Agent, pero el resto de campos son necesarios para que la API devuelva resultados.


# Espera un tiempo variable entre mínimo y máximo segundos.
def _pausa(minimo, maximo):
    """Espera variable sin usar la librería random."""
    azar = (time.time_ns() // 1000 % 1000) / 1000
    time.sleep(minimo + (maximo - minimo) * azar)


# Consulta la API de búsqueda de Metacritic (mcoTypeId=2: películas) y devuelve los resultados
#Conexión: la usa buscar_en_metacritic.
def _buscar_items(consulta):
    url = (
        f"https://backend.metacritic.com/finder/metacritic/search/{quote(consulta, safe='')}/web"
        f"?offset=0&limit=30&mcoTypeId=2&apiKey={API_KEY}"
    )
    r = requests.get(url, headers=HEADERS, timeout=25)
    r.raise_for_status()
    return r.json().get("data", {}).get("items", [])


# Pide a la API de Metacritic la nota de los usuarios de una película a partir de su slug.
# Conexión: la usa buscar_en_metacritic una vez elegida la mejor candidata.
def _obtener_user_score(slug):
    url = (
        f"https://backend.metacritic.com/reviews/metacritic/user/movies/{slug}/stats/web"
        f"?componentName=user-score-summary&componentType=ScoreSummary&apiKey={API_KEY}"
    )
    r = requests.get(url, headers=HEADERS, timeout=25)
    r.raise_for_status()
    return r.json().get("data", {}).get("item", {}).get("score")


# Saca el año de un resultado de búsqueda de Metacritic. Conexión: la usa buscar_en_metacritic.
def _anio(item):
    fecha = item.get("releaseDate")
    anio = str(fecha)[:4] if fecha else item.get("premiereYear")
    try:
        return int(anio) if anio else None
    except (ValueError, TypeError):
        return None


# Busca la película en Metacritic con el título (y el original) de la ficha de TMDb, puntúa los
# candidatos con matching.puntuar y, si el mejor supera UMBRAL, devuelve metascore y userscore.
# Devuelve None si no hay coincidencia. Conexión: la llama servicios.procesar_pelicula.
def buscar_en_metacritic(ref):
    """ref = dict de TMDb. Devuelve la mejor coincidencia con metascore y userscore."""
    consultas = list(dict.fromkeys(t for t in [ref["title"], ref.get("original_title")] if t))

    candidatos = {}
    for q in consultas:
        try:
            for item in _buscar_items(q):
                if item.get("slug"):
                    candidatos.setdefault(item["slug"], item)
        except Exception as e:
            print(f"  [Metacritic] error buscando '{q}': {e}")
        _pausa(1.5, 3.0)

    print(f"  [Metacritic] {len(candidatos)} candidatos")
    mejor, mejor_score = None, 0
    for slug, item in candidatos.items():
        anio = _anio(item)
        # La búsqueda no da duración: se pasa None (valor neutro), así que
        # aquí el título debe parecerse (el del TMDb o el original).
        score = puntuar(ref, item.get("title", ""), anio, None)
        if score > mejor_score:
            mejor, mejor_score = item, score

    if not mejor or mejor_score < UMBRAL:
        return None

    userscore = None
    try:
        _pausa(1.0, 2.0)
        userscore = _obtener_user_score(mejor["slug"])
    except Exception as e:
        print(f"  [Metacritic] no se pudo obtener el User Score: {e}")

    print(f"  [Metacritic] {mejor.get('title')} | {_anio(mejor)} -> {mejor_score}")
    return {
        "titulo": mejor.get("title"),
        "anio": _anio(mejor),
        "metascore": (mejor.get("criticScoreSummary") or {}).get("score"),
        "userscore": userscore,
        "score": mejor_score,
        "url": f"https://www.metacritic.com/movie/{mejor['slug']}/",
    }
