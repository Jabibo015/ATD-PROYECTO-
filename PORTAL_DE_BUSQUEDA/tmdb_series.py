# =============================================================================
# tmdb_series.py - Acceso a la API de TMDb para series (necesita TMDB_TOKEN en el .env).
# Conexión: socket_servidor.py lo usa para las candidatas; servicios.py lo usa para la ficha de
# referencia que imdb_series compara con IMDb (a través de matching_series.py).
# =============================================================================

import os
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")
TOKEN = os.getenv("TMDB_TOKEN")
HEADERS = {"Authorization": f"Bearer {TOKEN}"}
URL_BUSQUEDA = "https://api.themoviedb.org/3/search/tv"
URL_DETALLES = "https://api.themoviedb.org/3/tv/"




# Busca series por título (y año de estreno opcional) en TMDb y devuelve los primeros resultados
# brutos. Conexión: la usa socket_servidor.candidatas_serie para ofrecer opciones.
def buscar_candidatas(titulo, anio=None, max_resultados=5):
    params = {"query": titulo, "language": "es-ES"}
    if anio:
        params["first_air_date_year"] = anio
    r = requests.get(URL_BUSQUEDA, headers=HEADERS, params=params, timeout=15)
    r.raise_for_status()
    return r.json()["results"][:max_resultados]


# Pide a TMDb la ficha de una serie por su id (con créditos) y la reduce a los campos del
# Campos: duración media por episodio, temporadas, episodios, creadores, actores...
# Conexión: servicios.procesar_serie la usa como referencia para emparejar en IMDb.
def obtener_detalles(id_serie):
    r = requests.get(
        URL_DETALLES + str(id_serie),
        headers=HEADERS,
        params={"append_to_response": "credits,aggregate_credits", "language": "es-ES"},
        timeout=15,
    )
    r.raise_for_status()
    d = r.json()

    # Duración media por episodio (si TMDb no la da, se usa la del último episodio)
    duraciones = d.get("episode_run_time") or []
    if duraciones:
        duracion_media = sum(duraciones) / len(duraciones)
    else:
        duracion_media = (d.get("last_episode_to_air") or {}).get("runtime")

    creadores = [p["name"] for p in d.get("created_by", [])]

    directores = []
    for persona in d.get("aggregate_credits", {}).get("crew", []):
        for trabajo in persona.get("jobs", []):
            if trabajo.get("job") == "Director":
                if persona["name"] not in directores:
                    directores.append(persona["name"])
                break

    actores = [p["name"] for p in d.get("aggregate_credits", {}).get("cast", [])[:10]]

    fecha = d.get("first_air_date") or ""
    return {
        "id": d["id"],
        "name": d["name"],
        "original_name": d.get("original_name"),
        "year": int(fecha[:4]) if fecha[:4].isdigit() else None,
        "runtime": round(duracion_media) if duracion_media else None,
        "episode_run_time": duracion_media,
        "first_air_date": d["first_air_date"],
        "genres": [g["name"] for g in d["genres"]],
        "number_of_episodes": d["number_of_episodes"],
        "number_of_seasons": d["number_of_seasons"],
        "origin_country": d["origin_country"],
        "vote_average": d["vote_average"],
        "creadores": creadores,
        "directores": directores,
        "actores": actores,
    }


# Versión interactiva de consola (usa input()): busca, deja elegir y devuelve la ficha.
# No la usa el servidor TCP; queda para ejecutar el módulo a mano.
def buscar_serie(titulo, anio=None):
    """Devuelve los atributos de TMDb de una serie (o None)."""

    candidatas = buscar_candidatas(titulo, anio)
    if not candidatas:
        return None

    if len(candidatas) > 1:  # varias posibles: que elija el usuario
        print("\nCoincidencias en TMDb:")
        for i, c in enumerate(candidatas, 1):
            print(f"  {i}. {c['name']} ({(c.get('first_air_date') or '????')[:4]})")
        eleccion = input("Elige número [1]: ").strip()
        indice = int(eleccion) - 1 if eleccion.isdigit() and 0 < int(eleccion) <= len(candidatas) else 0
    else:
        indice = 0
    return obtener_detalles(candidatas[indice]["id"])
