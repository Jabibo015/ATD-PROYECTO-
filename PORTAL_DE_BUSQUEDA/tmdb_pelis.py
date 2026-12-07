# =============================================================================
# tmdb_pelis.py - Acceso a la API de TMDb para películas (necesita TMDB_TOKEN en el .env).
# Conexión: socket_servidor.py lo usa para las candidatas; servicios.py lo usa para la ficha de
# referencia que luego letterboxd_scraper, imdb_scraper y metacritic_scraper comparan con sus
# webs (a través de matching.py).
# =============================================================================

import os
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")
TOKEN = os.getenv("TMDB_TOKEN")
HEADERS = {"Authorization": f"Bearer {TOKEN}"}
URL_BUSQUEDA = "https://api.themoviedb.org/3/search/movie"
URL_DETALLES = "https://api.themoviedb.org/3/movie/"




# Busca películas por título (y año opcional) en TMDb y devuelve los primeros resultados .
# Conexión: la usa socket_servidor.candidatas_pelicula para ofrecer opciones a la persona.
def buscar_candidatas(titulo, anio=None, max_resultados=5):
    params = {"query": titulo, "include_adult": "false"} # En params se guardan los parámetros de la petición GET a la API de TMDb. "query" es el título de la película que se busca y "include_adult" indica si se deben incluir resultados para adultos (en este caso, no se incluyen).
    if anio:
        params["year"] = anio
    r = requests.get(URL_BUSQUEDA, headers=HEADERS, params=params, timeout=15)
    r.raise_for_status()
    return r.json()["results"][:max_resultados] 
# ejemplo de salida: [{'id': 123, 'title': 'Pelicula 1', 'release_date': '2023-06-15'}, {'id': 456, 'title': 'Pelicula 2', 'release_date': '2022-05-10'}]


# Pide a TMDb la ficha de una película por su id y la reduce a los campos del proyecto (título,
# año, duración, nota, géneros...). 
# Conexión: servicios.procesar_pelicula la usa como referencia
# para emparejar la misma película en Letterboxd, IMDb y Metacritic.
def obtener_detalles(id_pelicula):
    r = requests.get(URL_DETALLES + str(id_pelicula), headers=HEADERS, timeout=15)
    r.raise_for_status()
    d = r.json()
    fecha = d.get("release_date") or ""
    return {
        "id_tmdb": d["id"],
        "title": d["title"],
        "original_title": d.get("original_title"),
        "year": int(fecha[:4]) if fecha[:4].isdigit() else None,
        "runtime": d.get("runtime") or None,
        "vote_average": d["vote_average"],
        "revenue": d["revenue"],
        "release_date": d["release_date"],
        "origin_country": d["origin_country"],
        "genres": [g["name"] for g in d["genres"]],
        "budget": d["budget"],
    }


# Versión interactiva de consola (usa input()): busca, deja elegir y devuelve la ficha.
# No la usa el servidor TCP; queda para ejecutar el módulo a mano.
def buscar_pelicula(titulo, anio=None):
    """ El servidor TCP usa buscar_candidatas + obtener_detalles."""

    candidatas = buscar_candidatas(titulo, anio)
    if not candidatas:
        return None

    if len(candidatas) > 1:
        print("\nCoincidencias en TMDb:")
        for i, c in enumerate(candidatas, 1):
            print(f"  {i}. {c['title']} ({(c.get('release_date') or '????')[:4]})")
        eleccion = input("Elige número [1]: ").strip()
        indice = int(eleccion) - 1 if eleccion.isdigit() and 0 < int(eleccion) <= len(candidatas) else 0
    else:
        indice = 0
    return obtener_detalles(candidatas[indice]["id"])
