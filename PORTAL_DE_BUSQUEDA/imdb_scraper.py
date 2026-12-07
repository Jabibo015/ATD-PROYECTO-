# =============================================================================
# imdb_scraper.py - Scraper de IMDb con Selenium (películas).
# Conexión: servicios.procesar_pelicula lo importa como imdb_peliculas y le pasa el driver de
# Chrome y la ficha de TMDb (tmdb_pelis); usa matching.puntuar para elegir la candidata.
# Incluye copias propias de los helpers de utils_juegos.py (pausas).
# =============================================================================

import json
import time
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from matching import puntuar, UMBRAL

MAX_CANDIDATOS = 3            # menos páginas abiertas = menos señales de bot
SELECTOR_BLOQUE = "li.ipc-metadata-list-summary-item" # Selector CSS de cada bloque de resultados de búsqueda (películas) en IMDb.


# ---------- Esperas humanas ---------- La implementación era necesaria para evitar detección por comportamientos anómalos   
# Número entre 0 y 1 sacado del reloj.
def _azar():
    """Número entre 0 y 1 sacado del reloj."""
    return (time.time_ns() // 1000 % 1000) / 1000 # Trabajamos en nanosegundos 


# Espera un tiempo variable entre mínimo y máximo segundos. Copia de utils_juegos.pausa.
def pausa(minimo, maximo):
    """Espera un tiempo variable entre minimo y maximo segundos."""
    time.sleep(minimo + (maximo - minimo) * _azar())


# Simula la lectura de una página (pausas y scrolls).
def _leer_pagina(driver):
    """Simula lectura: pausa, baja la página poco a poco y vuelve a pausar."""
    pausa(2.0, 4.0)
    for _ in range(2 + int(_azar() * 3)):          # 2 a 4 scrolls
        driver.execute_script(f"window.scrollBy(0, {250 + int(_azar() * 400)});")
        pausa(0.6, 1.8)
    pausa(1.0, 2.5)


# Navega a una URL con una pausa previa. A diferencia de utils_juegos.abrir, no espera a Cloudflare.
def _abrir(driver, url):
    pausa(1.5, 3.5)                                # espera antes de cada navegación
    driver.get(url)


# ---------- Utilidades ----------
# Convierte una duración ISO 8601 ("PT1H20M") en minutos; None si no se puede.
# Conexión: la usa _leer_ficha con el JSON-LD de respaldo.
def _parse_iso(duracion):
    """'PT1H20M' -> 80 (o None)."""
    if not duracion or not duracion.startswith("PT"):
        return None
    s = duracion[2:]
    horas = mins = 0
    try:
        if "H" in s:
            h, s = s.split("H", 1)
            horas = int(h)
        if "M" in s:
            mins = int(s.split("M")[0])
    except ValueError:
        return None
    return (horas * 60 + mins) or None


# ---------- Ficha de película ----------
# Abre la ficha de IMDb y extrae títulos (principal y original), año, duración y nota. Lee primero
# __NEXT_DATA__ y, si falta algo, el JSON-LD. Conexión: la llama buscar_en_imdb.
def _leer_ficha(driver, href):
    _abrir(driver, href)
    WebDriverWait(driver, 15).until(
        EC.presence_of_element_located((By.CSS_SELECTOR, "script[type='application/ld+json']"))
    )
    _leer_pagina(driver)

    ficha = {"titulos": [], "anio": None, "duracion": None, "valoracion": None}

    # Datos internos de la página: año original, título original, duración
    try:
        nd = driver.find_element(By.CSS_SELECTOR, "script#__NEXT_DATA__") # El selector CSS busca el script con id __NEXT_DATA__, que contiene datos de la película en formato JSON.
        arriba = json.loads(nd.get_attribute("textContent"))["props"]["pageProps"]["aboveTheFoldData"]
        ficha["titulos"] = [t for t in [
            (arriba.get("titleText") or {}).get("text"),
            (arriba.get("originalTitleText") or {}).get("text"),
        ] if t]
        ficha["anio"] = (arriba.get("releaseYear") or {}).get("year")
        seg = (arriba.get("runtime") or {}).get("seconds")
        ficha["duracion"] = round(seg / 60) if seg else None
        ficha["valoracion"] = (arriba.get("ratingsSummary") or {}).get("aggregateRating")
    except Exception:
        pass

    # Un respaldo: JSON-LD (su año puede ser el de estreno en tu país)
    try:
        bloque = driver.find_element(By.CSS_SELECTOR, "script[type='application/ld+json']")
        datos = json.loads(bloque.get_attribute("textContent"))
        for t in [datos.get("name"), datos.get("alternateName")]:
            if t and t not in ficha["titulos"]:
                ficha["titulos"].append(t)
        if ficha["anio"] is None:
            fecha = datos.get("datePublished") or ""
            ficha["anio"] = int(fecha[:4]) if fecha[:4].isdigit() else None
        if ficha["duracion"] is None:
            ficha["duracion"] = _parse_iso(datos.get("duration"))
        if ficha["valoracion"] is None:
            ficha["valoracion"] = (datos.get("aggregateRating") or {}).get("ratingValue")
    except Exception:
        pass

    ficha["titulo"] = ficha["titulos"][0] if ficha["titulos"] else ""
    return ficha


# ---------- Búsqueda ----------
# Busca la película en IMDb (solo largometrajes), lee hasta 6 fichas, las puntúa con
# matching.puntuar (título, año, duración) y devuelve la mejor si supera UMBRAL, o None.
# Conexión: la llama servicios.procesar_pelicula.
def buscar_en_imdb(driver, ref):
    consultas = list(dict.fromkeys(t for t in [ref["title"], ref.get("original_title")] if t))
    enlaces = {}
    for q in consultas:
        q = f"{q} {ref['year'] or ''}".replace("/", " ").replace("?", " ").replace("#", " ")
        _abrir(driver, f"https://www.imdb.com/find?q={q}&s=tt&ttype=ft")
        try:
            WebDriverWait(driver, 12).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, SELECTOR_BLOQUE))
            )
        except Exception:
            print(f"  [IMDb] sin resultados para '{q}' (título de la pestaña: '{driver.title}')")
            pausa(3.0, 6.0)
            continue
        pausa(2.0, 4.0)                            # "mirar" los resultados
        for b in driver.find_elements(By.CSS_SELECTOR, SELECTOR_BLOQUE)[:MAX_CANDIDATOS]:
            try:
                href = b.find_element(By.CSS_SELECTOR, "a[href*='/title/']").get_attribute("href")
                enlaces.setdefault(href.split("?")[0], True)
            except Exception:
                continue
        pausa(3.0, 6.0)                            # pausa larga entre búsquedas

    print(f"  [IMDb] {len(enlaces)} candidatos")
    mejor, mejor_score = None, 0
    for href in list(enlaces)[:MAX_CANDIDATOS * 2]:
        try:
            ficha = _leer_ficha(driver, href)
        except Exception as e:
            print(f"  [IMDb] error leyendo {href}: {e}")
            continue
        score = max(
            (puntuar(ref, t, ficha["anio"], ficha["duracion"]) for t in ficha["titulos"]),
            default=0,
        )
        print(f"  [IMDb] {ficha['titulo']} | {ficha['anio']} | {ficha['duracion']} min -> {score}")
        ficha["score"] = score
        ficha["url"] = href
        if score > mejor_score:
            mejor, mejor_score = ficha, score
        if score >= 0.95:
            break                                  # match claro: no abras más fichas
        pausa(4.0, 8.0)                            # pausa larga entre fichas

    return mejor if mejor and mejor_score >= UMBRAL else None
