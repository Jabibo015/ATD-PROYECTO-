# =============================================================================
# imdb_juegos.py - Scraper de IMDb con Selenium (videojuegos).
# Conexión: servicios.procesar_videojuego lo importa como imdb_juegos y le pasa el driver de
# Chrome y la ficha de IGDB (igdb_juegos); usa matching_juegos.puntuar para elegir la candidata
# y utils_juegos para pausas, lectura de página y apertura con control de Cloudflare.
# =============================================================================

import json
import time
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from matching_juegos import puntuar, UMBRAL
from utils_juegos import pausa, leer_pagina, abrir

MAX_CANDIDATOS = 3
SELECTOR_BLOQUE = "li.ipc-metadata-list-summary-item"


# Abre la ficha de IMDb de un videojuego y extrae títulos, año y nota (IMDb no da duración de
# juegos). Lee primero __NEXT_DATA__ y, si falta algo, el JSON-LD. Lanza RuntimeError si hay
# bloqueo. Conexión: la llama buscar_en_imdb.
def _leer_ficha(driver, href):
    if not abrir(driver, href):
        raise RuntimeError("Bloqueado por verificación")
    WebDriverWait(driver, 15).until(
        EC.presence_of_element_located((By.CSS_SELECTOR, "script[type='application/ld+json']"))
    )
    leer_pagina(driver)

    ficha = {"titulos": [], "anio": None, "valoracion": None}

    # 1) Datos internos de la página: título original y año de lanzamiento
    try:
        nd = driver.find_element(By.CSS_SELECTOR, "script#__NEXT_DATA__")
        arriba = json.loads(nd.get_attribute("textContent"))["props"]["pageProps"]["aboveTheFoldData"]
        ficha["titulos"] = [t for t in [
            (arriba.get("titleText") or {}).get("text"),
            (arriba.get("originalTitleText") or {}).get("text"),
        ] if t]
        ficha["anio"] = (arriba.get("releaseYear") or {}).get("year")
        ficha["valoracion"] = (arriba.get("ratingsSummary") or {}).get("aggregateRating")
    except Exception:
        pass

    # 2) Respaldo: JSON-LD
    try:
        bloque = driver.find_element(By.CSS_SELECTOR, "script[type='application/ld+json']")
        datos = json.loads(bloque.get_attribute("textContent"))
        for t in [datos.get("name"), datos.get("alternateName")]:
            if t and t not in ficha["titulos"]:
                ficha["titulos"].append(t)
        if ficha["anio"] is None:
            fecha = datos.get("datePublished") or ""
            ficha["anio"] = int(fecha[:4]) if fecha[:4].isdigit() else None
        if ficha["valoracion"] is None:
            ficha["valoracion"] = (datos.get("aggregateRating") or {}).get("ratingValue")
    except Exception:
        pass

    ficha["titulo"] = ficha["titulos"][0] if ficha["titulos"] else ""
    return ficha


# Busca el juego en IMDb (filtro de videojuegos) con su nombre y el primer título alternativo
# de IGDB, lee hasta 6 fichas, las puntúa con matching_juegos.puntuar y devuelve la mejor si
# supera UMBRAL, o None. Conexión: la llama servicios.procesar_videojuego.
def buscar_en_imdb(driver, ref):
    """ref = dict de IGDB. Devuelve la mejor ficha candidata + puntuación."""
    consultas = list(dict.fromkeys(t for t in ref["titulos"][:2] if t))   # nombre + 1er alternativo
    enlaces = {}
    for q in consultas:
        q = f"{q} {ref['year'] or ''}".replace("/", " ").replace("?", " ").replace("#", " ")
        if not abrir(driver, f"https://www.imdb.com/find?q={q}&s=tt&ttype=vg"):   # vg = videojuegos
            continue
        try:
            WebDriverWait(driver, 12).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, SELECTOR_BLOQUE))
            )
        except Exception:
            print(f"  [IMDb] sin resultados para '{q}' (título de la pestaña: '{driver.title}')")
            pausa(3.0, 6.0)
            continue
        pausa(2.0, 4.0)
        for b in driver.find_elements(By.CSS_SELECTOR, SELECTOR_BLOQUE)[:MAX_CANDIDATOS]:
            try:
                href = b.find_element(By.CSS_SELECTOR, "a[href*='/title/']").get_attribute("href")
                enlaces.setdefault(href.split("?")[0], True)
            except Exception:
                continue
        pausa(3.0, 6.0)

    print(f"  [IMDb] {len(enlaces)} candidatos")
    mejor, mejor_score = None, 0
    for href in list(enlaces)[:MAX_CANDIDATOS * 2]:
        try:
            ficha = _leer_ficha(driver, href)
        except Exception as e:
            print(f"  [IMDb] error leyendo {href}: {e}")
            continue
        score = max((puntuar(ref, t, ficha["anio"]) for t in ficha["titulos"]), default=0)
        print(f"  [IMDb] {ficha['titulo']} | {ficha['anio']} -> {score}")
        ficha["score"] = score
        ficha["url"] = href
        if score > mejor_score:
            mejor, mejor_score = ficha, score
        if score >= 0.95:
            break
        pausa(4.0, 8.0)

    return mejor if mejor and mejor_score >= UMBRAL else None
