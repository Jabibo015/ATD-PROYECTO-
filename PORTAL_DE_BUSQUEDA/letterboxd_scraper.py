# =============================================================================
# letterboxd_scraper.py - Scraper de Letterboxd con Selenium (películas).
# Conexión: lo llama servicios.procesar_pelicula con el driver de Chrome y la ficha de TMDb
# (tmdb_pelis); usa matching.puntuar para decidir qué candidata es la película buscada.
# Incluye copias propias de los helpers de utils_juegos.py (pausas, Cloudflare).
# =============================================================================

import time
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from matching import puntuar, UMBRAL

MAX_ACTORES = 10
MAX_CANDIDATOS = 3            # menos páginas abiertas = menos señales de bot
SELECTOR_RESULTADOS = "h2.headline-2 span.film-title-wrapper > a" # Apunta a los enlaces de las fichas de película en la página de resultados de Letterboxd.
ESPERA_CLOUDFLARE = 90

TITULOS_CLOUDFLARE = ("just a moment", "un momento", "checking your browser",
                      "attention required", "verifying you are human")


# ---------- Esperas "humanas" ----------
# Número entre 0 y 1 sacado del reloj. 
def _azar():
    """Número entre 0 y 1 sacado del reloj ."""
    return (time.time_ns() // 1000 % 1000) / 1000


# Espera un tiempo variable entre mínimo y máximo segundos. 
def pausa(minimo, maximo):
    """Espera un tiempo variable entre minimo y maximo segundos."""
    time.sleep(minimo + (maximo - minimo) * _azar())


# Simula la lectura de una página (pausas y scrolls).
# Aquí también sirve de espera, porque la nota de Letterboxd se carga tarde.
def _leer_pagina(driver):
    """Simula lectura: pausa, baja la página poco a poco y vuelve a pausar."""
    pausa(2.0, 4.0)
    for _ in range(2 + int(_azar() * 3)):          # 2 a 4 scrolls
        driver.execute_script(f"window.scrollBy(0, {250 + int(_azar() * 400)});")
        pausa(0.6, 1.8)
    pausa(1.0, 2.5)


# ---------- Utilidades ----------
# Devuelve el texto de un elemento web sin espacios (usa textContent, que funciona aunque el
# elemento esté oculto). Conexión: la usa _leer_ficha.
def _txt(el):
    return (el.get_attribute("textContent") or "").strip()


# Devuelve solo los dígitos de un texto ("1,996" -> "1996"). Conexión: la usa _leer_ficha.
def _solo_digitos(texto):
    return "".join(c for c in texto if c.isdigit())


# Detecta la pantalla de verificación de Cloudflare. Copia de utils_juegos._hay_cloudflare.
def _hay_cloudflare(driver):
    try:
        titulo = (driver.title or "").lower()
        if any(t in titulo for t in TITULOS_CLOUDFLARE):
            return True
        return bool(driver.find_elements(
            By.CSS_SELECTOR,
            "#challenge-running, #challenge-form, #cf-chl-widget, "
            "iframe[src*='challenges.cloudflare.com'], div.cf-turnstile"
        ))
    except Exception:
        return False


# Bloquea hasta que desaparezca la verificación de Cloudflare; devuelve True si se superó.
# Copia de utils_juegos.esperar_cloudflare.
def esperar_cloudflare(driver, timeout=ESPERA_CLOUDFLARE):
    """Bloquea hasta que desaparezca la verificación de Cloudflare. True si pasó."""
    if not _hay_cloudflare(driver):
        return True
    print("Verificación de Cloudflare detectada, esperando... "
          "(si aparece el checkbox, púlsalo en la ventana)")
    fin = time.time() + timeout
    while time.time() < fin:
        time.sleep(1)
        if not _hay_cloudflare(driver):
            pausa(2.5, 4.5)  # deja terminar la redirección
            print("Cloudflare superado.")
            return True
    print("Tiempo agotado esperando a Cloudflare.")
    return False


# Navega a una URL con pausa previa y espera a Cloudflare. Devuelve True si cargó.
def _abrir(driver, url):
    pausa(1.5, 3.5)                       # espera antes de cada navegación
    driver.get(url)
    return esperar_cloudflare(driver)


# ---------- Ficha de película ----------
# Abre la ficha de una película en Letterboxd y extrae título, año, duración, nota, directores
# y los 10 primeros actores. La nota de la web va de 0 a 5 y se multiplica por 2 para tener
# escala 0-10. Lanza RuntimeError si Cloudflare bloquea. Conexión: la llama buscar_en_letterboxd.
def _leer_ficha(driver, href):
    if not _abrir(driver, href):
        raise RuntimeError("Bloqueado por Cloudflare")
    WebDriverWait(driver, 20).until(
        EC.presence_of_element_located((By.CSS_SELECTOR, "#film-page-wrapper")) # Este selector apunta al contenedor principal de la ficha de película en Letterboxd, asegurando que la página se haya cargado antes de extraer los datos.
    )
    _leer_pagina(driver)                  # la nota se carga tarde: también sirve de espera

    ficha = {"titulo": None, "anio": None, "duracion": None,
             "valoracion": None, "director": [], "actores": []}
    #Obtenemos el titulo
    h1 = driver.find_elements(By.CSS_SELECTOR, "h1.headline-1")
    if h1:
        ficha["titulo"] = _txt(h1[0])
    # Obtenemos el año de lanzamiento y la duración
    for a in driver.find_elements(By.CSS_SELECTOR, "a[href*='/films/year/']"):
        d = _solo_digitos(_txt(a))
        if len(d) == 4:
            ficha["anio"] = int(d)
            break

    for p in driver.find_elements(By.CSS_SELECTOR, "p.text-link.text-footer"):
        t = _txt(p)
        if "min" in t:
            d = _solo_digitos(t.split("min")[0])
            if d:
                ficha["duracion"] = int(d)
                break

    # Valoración: primero la meta de la cabecera, luego el enlace
    for m in driver.find_elements(By.CSS_SELECTOR, "meta[name='twitter:data2']"):
        v = (m.get_attribute("content") or "").split(" ")[0]
        if v.replace(".", "", 1).isdigit():
            ficha["valoracion"] = float(v)*2
            break
    if ficha["valoracion"] is None:
        for a in driver.find_elements(By.CSS_SELECTOR, "a.average-rating, a[href$='/ratings/']"):
            v = _txt(a)
            if v.replace(".", "", 1).isdigit():
                ficha["valoracion"] = float(v)*2
                break

    for a in driver.find_elements(By.CSS_SELECTOR, "a[href^='/director/']"):
        n = _txt(a)
        if n and n not in ficha["director"]:
            ficha["director"].append(n)

    for a in driver.find_elements(By.CSS_SELECTOR, "a[href^='/actor/']"):
        n = _txt(a)
        if n and n not in ficha["actores"]:
            ficha["actores"].append(n)
    ficha["actores"] = ficha["actores"][:MAX_ACTORES]
    return ficha


# ---------- Búsqueda ----------
# Busca la película en Letterboxd con el título (y el original) de la ficha de TMDb, abre hasta
# 6 candidatas, las puntúa con matching.puntuar (título, año, duración) y devuelve la mejor si
# supera UMBRAL, o None. Conexión: la llama servicios.procesar_pelicula.
def buscar_en_letterboxd(driver, ref):
    """ref = dict de TMDb. Devuelve la mejor ficha candidata + puntuación."""
    consultas = list(dict.fromkeys(t for t in [ref["title"], ref.get("original_title")] if t))
    enlaces = {}
    for q in consultas:
        q = q.replace("/", " ").replace("?", " ").replace("#", " ")
        if not _abrir(driver, f"https://letterboxd.com/search/films/{q}/"):
            continue
        try:
            WebDriverWait(driver, 12).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, SELECTOR_RESULTADOS))
            )
        except Exception:
            continue
        pausa(2.0, 4.0)                   # "mirar" los resultados
        for a in driver.find_elements(By.CSS_SELECTOR, SELECTOR_RESULTADOS)[:MAX_CANDIDATOS]:
            enlaces.setdefault(a.get_attribute("href"), True)
        pausa(3.0, 6.0)                   # pausa larga entre búsquedas

    mejor, mejor_score = None, 0
    for href in list(enlaces)[:MAX_CANDIDATOS * 2]:
        try:
            ficha = _leer_ficha(driver, href)
        except Exception as e:
            print(f"  [Letterboxd] error leyendo {href}: {e}")
            continue
        score = puntuar(ref, ficha["titulo"] or "", ficha["anio"], ficha["duracion"])
        ficha["score"] = score
        ficha["url"] = href
        if score > mejor_score:
            mejor, mejor_score = ficha, score
        if score >= 0.95:
            break                         # ya es un match claro: no abras más fichas
        pausa(4.0, 8.0)                   # pausa larga entre fichas

    return mejor if mejor and mejor_score >= UMBRAL else None
