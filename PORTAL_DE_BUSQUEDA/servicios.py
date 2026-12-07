# =============================================================================
# servicios.py - Capa de servicios: Es la lanzadera del scraping completo de cada portal.
# Conexión: lo llama socket_servidor.py (procesar_pelicula / procesar_serie / procesar_videojuego).
# Obtiene la ficha de referencia con tmdb_pelis, tmdb_series o igdb_juegos, abre Chrome y llama a
# los scrapers: letterboxd_scraper, imdb_scraper y metacritic_scraper (películas); imdb_series
# (series); imdb_juegos, metacritic_juegos y backloggd_juegos (videojuegos).
# Usa utils_juegos.esperar_cloudflare al aceptar cookies.
# =============================================================================


import time
from contextlib import contextmanager

import undetected_chromedriver as uc
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

import tmdb_pelis
import tmdb_series
import igdb_juegos
from utils_juegos import esperar_cloudflare
from letterboxd_scraper import buscar_en_letterboxd
from imdb_scraper import buscar_en_imdb as imdb_peliculas
from metacritic_scraper import buscar_en_metacritic as metacritic_peliculas
from imdb_series import buscar_en_imdb as imdb_series
from imdb_juegos import buscar_en_imdb as imdb_juegos
from metacritic_juegos import buscar_en_metacritic as metacritic_juegos
from backloggd_juegos import buscar_en_backloggd

uc.Chrome.__del__ = lambda self: None  # evita el OSError al cerrar en Windows

# Versión principal de Chrome instalada en el equipo. undetected_chromedriver necesita que coincida.
VERSION_CHROME = 157


# ---------------------------------------------------------------- navegador
# Crea un Chrome con undetected_chromedriver (evita la detección de bots) y las opciones del
# proyecto. Conexión: lo usa navegador().
def crear_driver():
    options = uc.ChromeOptions()
    for arg in ["--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage",
                "--disable-extensions", "--disable-infobars"]:
        options.add_argument(arg)
    options.add_experimental_option("prefs", {
        "profile.default_content_setting_values.notifications": 2,
    })
    return uc.Chrome(options=options, version_main=VERSION_CHROME)


# Gestor de contexto ("with navegador() as driver"): abre Chrome y garantiza que se cierre al
# salir, aunque haya errores. Conexión: lo usan procesar_pelicula, procesar_serie y
# procesar_videojuego para pasar el driver a los scrapers.
@contextmanager
def navegador():
    """Abre Chrome y garantiza que se cierre al terminar (aunque haya errores)."""
    driver = crear_driver()
    try:
        yield driver # Creamos un objeto generador del driver para que pueda ser usado en un contexto "with" , así aprovechamos la gestión automática de recursos y aseguramos que el driver se cierre correctamente al salir del bloque "with" , es una solución que evita muchos problemas de cierre.
    finally:
        try:
            driver.quit()
        except OSError:
            pass


# Abre una web, espera a Cloudflare (utils_juegos.esperar_cloudflare) y pulsa el botón de cookies
# si aparece, para que no tape los resultados al hacer scraping. Conexión: se llama antes de
# cada scraper que usa el navegador (Letterboxd, IMDb, Metacritic de juegos).
def aceptar_cookies(driver, url, selector):
    driver.get(url)
    esperar_cloudflare(driver)
    time.sleep(2)
    try:
        WebDriverWait(driver, 6).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, selector))
        ).click()
        time.sleep(1)
    except Exception:
        pass


# Función vacía: valor por defecto de los callbacks avance/emitir cuando nadie los escucha.
#Esto sirve para que los scrapers puedan avisar de su estado y resultados a socket_servidor.py, pero si se llama a servicios.py directamente no hay nadie escuchando y no hace falta avisar.
def _nada(*args, **kwargs):
    pass


# Ejecuta una fuente (un scraper) de forma aislada: si falla, anota el error y sigue con las
# demás. Avisa por avance/emitir (callbacks de socket_servidor.py) del estado y del resultado
# de cada fuente en cuanto lo tiene.
def _intentar(fuente, funcion, errores, avance, emitir=_nada):
    """Ejecuta una fuente; avisa del resultado en cuanto lo tiene."""
    avance(f"Buscando en {fuente}...")
    try:
        datos = funcion()
    except Exception as e:
        errores[fuente] = str(e)
        emitir(fuente, None, str(e))
        return None
    emitir(fuente, datos, None if datos else "Sin coincidencia suficiente")
    return datos


# Devuelve dic[clave], o None si dic es None (fuente sin resultados). Sirve para montar el resúmen final de forma más sencilla.
def _g(dic, clave):
    """dic[clave] o None si dic es None (para construir los resúmenes)."""
    return dic.get(clave) if dic else None


# --------------- PELÍCULAS-------------------------------------------------------------------------------
# Flujo completo de una película: ficha de TMDb (tmdb_pelis) -> Letterboxd (letterboxd_scraper)
# -> IMDb (imdb_scraper) con el mismo Chrome -> Metacritic (metacritic_scraper, sin navegador).
# Devuelve (resultado completo, resumen con las notas). Conexión: la llama socket_servidor.py.
#Avance y emitir son callbacks que se pasan desde socket_servidor.py para avisar al cliente de cada paso del scraping y de los resultados de cada fuente.
def procesar_pelicula(id_tmdb, avance, emitir=_nada):
    avance("Consultando TMDb...")
    ref = tmdb_pelis.obtener_detalles(id_tmdb)
    emitir("tmdb", ref)
    errores, letterboxd, imdb = {}, None, None

    try:
        with navegador() as driver:
            aceptar_cookies(driver, "https://letterboxd.com/", "button.fc-cta-consent")
            letterboxd = _intentar("letterboxd", lambda: buscar_en_letterboxd(driver, ref), errores, avance, emitir)
            aceptar_cookies(driver, "https://www.imdb.com/es/", ".icb-btn")
            imdb = _intentar("imdb", lambda: imdb_peliculas(driver, ref), errores, avance, emitir)
    except Exception as e:
        errores["navegador"] = str(e)

    metacritic = _intentar("metacritic", lambda: metacritic_peliculas(ref), errores, avance, emitir)

    resultado = {"tmdb": ref, "letterboxd": letterboxd, "imdb": imdb,
                 "metacritic": metacritic, "errores": errores}
    resumen = {
        "titulo": ref["title"], "titulo_original": ref.get("original_title"),
        "anio": ref["year"], "duracion_min": ref["runtime"],
        "nota_tmdb": ref["vote_average"],
        "nota_letterboxd": _g(letterboxd, "valoracion"),
        "nota_imdb": _g(imdb, "valoracion"),
        "metascore": _g(metacritic, "metascore"),
        "userscore_metacritic": _g(metacritic, "userscore"),
    }
    return resultado, resumen


# ---------------------------------------------------------------- SERIES
# Flujo completo de una serie: ficha de TMDb (tmdb_series) -> IMDb (imdb_series).
# Devuelve (resultado completo, resumen). Conexión: la llama socket_servidor.py.
def procesar_serie(id_tmdb, avance, emitir=_nada):
    avance("Consultando TMDb...")
    ref = tmdb_series.obtener_detalles(id_tmdb)
    emitir("tmdb", ref)
    errores, imdb = {}, None

    try:
        with navegador() as driver:
            aceptar_cookies(driver, "https://www.imdb.com/es/", ".icb-btn")
            imdb = _intentar("imdb", lambda: imdb_series(driver, ref), errores, avance, emitir)
    except Exception as e:
        errores["navegador"] = str(e)

    resultado = {"tmdb": ref, "imdb": imdb, "errores": errores}
    resumen = {
        "titulo": ref["name"], "titulo_original": ref.get("original_name"),
        "anio": ref["year"], "duracion_episodio_min": ref["runtime"],
        "temporadas": ref["number_of_seasons"], "episodios": ref["number_of_episodes"],
        "nota_tmdb": ref["vote_average"],
        "nota_imdb": _g(imdb, "valoracion"),
    }
    return resultado, resumen


# ---------------------------------------------------------------- VIDEOJUEGOS
# Flujo completo de un videojuego: ficha de IGDB (igdb_juegos) -> IMDb (imdb_juegos) y Metacritic
# (metacritic_juegos) con el mismo Chrome -> Backloggd (backloggd_juegos, sin navegador).
# Devuelve (resultado completo, resumen). Conexión: la llama socket_servidor.py.
def procesar_videojuego(id_igdb, avance, emitir=_nada):
    avance("Consultando IGDB...")
    ref = igdb_juegos.obtener_detalles(id_igdb)
    if ref is None:
        raise ValueError(f"No existe el juego {id_igdb} en IGDB")
    emitir("igdb", ref)
    errores, imdb, metacritic = {}, None, None

    try:
        with navegador() as driver:
            aceptar_cookies(driver, "https://www.imdb.com/es/", ".icb-btn")
            imdb = _intentar("imdb", lambda: imdb_juegos(driver, ref), errores, avance, emitir)
            aceptar_cookies(driver, "https://www.metacritic.com/", "#onetrust-accept-btn-handler")
            metacritic = _intentar("metacritic", lambda: metacritic_juegos(driver, ref), errores, avance, emitir)
    except Exception as e:
        errores["navegador"] = str(e)

    backloggd = _intentar("backloggd", lambda: buscar_en_backloggd(ref), errores, avance, emitir)

    resultado = {"igdb": ref, "imdb": imdb, "metacritic": metacritic,
                 "backloggd": backloggd, "errores": errores}
    resumen = {
        "titulo": ref["name"], "anio": ref["year"],
        "nota_igdb": ref["user_score"],
        "nota_imdb": _g(imdb, "valoracion"),
        "metascore": _g(metacritic, "metascore"),
        "userscore_metacritic": _g(metacritic, "userscore"),
        "nota_backloggd": _g(backloggd, "valoracion"),
        "duracion_backloggd_min": _g(backloggd, "duracion_min"),
        "tiempo_para_acabar_igdb_min": ref["runtime"],
    }
    return resultado, resumen