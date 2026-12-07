# =============================================================================
# metacritic_juegos.py - Scraper de Metacritic para videojuegos: busca por la API interna
# (requests) y lee las puntuaciones de la ficha con Selenium.
# Conexión: servicios.procesar_videojuego lo importa como metacritic_juegos y le pasa el driver
# de Chrome y la ficha de IGDB (igdb_juegos); usa matching_juegos.puntuar para elegir la candidata
# y utils_juegos para pausas, lectura de página y apertura con control de Cloudflare.
# =============================================================================

import os
import re
import time
from urllib.parse import quote_plus

import requests
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from matching_juegos import puntuar, UMBRAL
from utils_juegos import pausa, leer_pagina, abrir

from dotenv import load_dotenv
from pathlib import Path

load_dotenv(Path(__file__).parent / ".env")
API_KEY = os.getenv("API_KEY")

MAX_CANDIDATOS = 3

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Origin": "https://www.metacritic.com",
    "Referer": "https://www.metacritic.com/",
}


# Consulta la API de búsqueda de Metacritic (mcoTypeId=13: videojuegos) y devuelve los resultados
# brutos. Conexión: la usa buscar_en_metacritic.
def _buscar_items(busqueda):
    url = (
        "https://backend.metacritic.com/finder/metacritic/"
        f"search/{quote_plus(busqueda)}/web"
        "?offset=0&limit=30&sortBy=META_SCORE&sortDirection=DESC"
        "&mcoTypeId=13&componentName=search&componentType=SearchResult"
        f"&apiKey={API_KEY}"
    )
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r.json().get("data", {}).get("items", [])


# Saca el año de un resultado de búsqueda de Metacritic. Conexión: la usan buscar_en_metacritic
# y su preselección de candidatas.
def _anio_item(item):
    fecha = item.get("releaseDate")
    anio = str(fecha)[:4] if fecha else item.get("premiereYear")
    try:
        return int(anio) if anio else None
    except (ValueError, TypeError):
        return None




# Abre la ficha de un juego en Metacritic y extrae con expresiones regulares el año, el metascore
# y el userscore del texto de la página. Lanza RuntimeError si hay bloqueo.
# Conexión: la llama buscar_en_metacritic.
def _leer_ficha(driver, slug):
    """Lee año y puntuaciones de la ficha (mismas expresiones que tu script original)."""
    if not abrir(driver, f"https://www.metacritic.com/game/{slug}/"):
        raise RuntimeError("Bloqueado por verificación")
    WebDriverWait(driver, 20).until(EC.presence_of_element_located((By.TAG_NAME, "body")))
    leer_pagina(driver)
    texto = driver.find_element(By.TAG_NAME, "body").text

    anio = re.search(r"Released On:\s*.*?(\d{4})", texto, re.IGNORECASE)
    meta = re.search(r"METASCORE\s+.*?Based on \d+ Critic Reviews\s+(\d+)", texto, re.DOTALL)
    user = re.search(r"USER SCORE\s+.*?Based on [\d,]+ User Ratings\s+([\d.]+)", texto, re.DOTALL)
    return {
        "anio": int(anio.group(1)) if anio else None,
        "metascore": meta.group(1) if meta else None,
        "userscore": user.group(1) if user else None,
    }


# Busca el juego por API con su nombre y el primer título alternativo de IGDB (también sin
# subtítulo), preselecciona las 3 mejores candidatas por título y año, lee sus fichas, las puntúa
# con matching_juegos.puntuar y devuelve la mejor si supera UMBRAL, o None.
# Conexión: la llama servicios.procesar_videojuego.
def buscar_en_metacritic(driver, ref):
    """ref = dict de IGDB. La búsqueda va por API y las puntuaciones se leen de la ficha."""
    consultas = list(dict.fromkeys(t for t in ref["titulos"][:2] if t))
    # Variante sin subtítulo (como hacía tu script): "Saga: Subtítulo" -> "Saga"
    for t in list(consultas):
        if ":" in t:
            consultas.append(t.split(":", 1)[0].strip())

    candidatos = {}
    for q in dict.fromkeys(consultas):
        try:
            for item in _buscar_items(q):
                if item.get("slug"):
                    candidatos.setdefault(item["slug"], item)
        except Exception as e:
            print(f"  [Metacritic] error buscando '{q}': {e}")
        pausa(1.5, 3.0)

    print(f"  [Metacritic] {len(candidatos)} candidatos")

    # Preselección por título (+ año si la API lo da)
    ordenados = sorted(
        candidatos.values(),
        key=lambda it: puntuar(ref, it.get("title", ""), _anio_item(it)),
        reverse=True,
    )[:MAX_CANDIDATOS]

    mejor, mejor_score = None, 0
    for item in ordenados:
        try:
            datos = _leer_ficha(driver, item["slug"])
        except Exception as e:
            print(f"  [Metacritic] error leyendo {item['slug']}: {e}")
            continue
        anio = datos["anio"] or _anio_item(item)
        score = puntuar(ref, item.get("title", ""), anio)
        print(f"  [Metacritic] {item.get('title')} | {anio} -> {score}")
        if score > mejor_score:
            mejor_score = score
            mejor = {
                "titulo": item.get("title"),
                "anio": anio,
                "metascore": datos["metascore"],
                "userscore": datos["userscore"],
                "score": score,
                "url": f"https://www.metacritic.com/game/{item['slug']}/",
            }
        if score >= 0.95:
            break
        pausa(4.0, 8.0)

    return mejor if mejor and mejor_score >= UMBRAL else None
