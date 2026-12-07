# =============================================================================
# utils_juegos.py - Utilidades de navegación compartidas: pausas "humanas", scroll y Cloudflare.
# Conexión: las usan imdb_juegos, metacritic_juegos y backloggd_juegos (pausa, leer_pagina,
# abrir) y servicios.py (esperar_cloudflare).
# =============================================================================

import time
from selenium.webdriver.common.by import By

ESPERA_CLOUDFLARE = 90
TITULOS_CLOUDFLARE = ("just a moment", "un momento", "checking your browser",
                      "attention required", "verifying you are human")


# Número pseudoaleatorio entre 0 y 1 sacado del reloj (sin usar la librería random).
# Conexión: lo usan pausa y leer_pagina.
def _azar():
    """Número entre 0 y 1 sacado del reloj."""
    return (time.time_ns() // 1000 % 1000) / 1000


# Espera un tiempo variable entre mínimo y máximo segundos para imitar a una persona y no
# parecer un bot. Conexión: la usan imdb_juegos, metacritic_juegos y backloggd_juegos.
def pausa(minimo, maximo):
    """Espera un tiempo variable entre minimo y maximo segundos."""
    time.sleep(minimo + (maximo - minimo) * _azar())


# Simula la lectura de una página (pausa, scrolls graduales, pausa) para que carguen los datos
# tardíos y no se detecte un bot. Conexión: la usan imdb_juegos y metacritic_juegos tras abrir
# cada ficha.
def leer_pagina(driver):
    """Simula lectura: pausa, scroll poco a poco y pausa."""
    pausa(2.0, 4.0)
    for _ in range(2 + int(_azar() * 3)):
        driver.execute_script(f"window.scrollBy(0, {250 + int(_azar() * 400)});")
        pausa(0.6, 1.8)
    pausa(1.0, 2.5)


# Detecta si el navegador está en la pantalla de verificación de Cloudflare (por el título de la
# pestaña o por sus elementos típicos). Conexión: la usa esperar_cloudflare.
def _hay_cloudflare(driver):
    try:
        if any(t in (driver.title or "").lower() for t in TITULOS_CLOUDFLARE):
            return True
        return bool(driver.find_elements(
            By.CSS_SELECTOR,
            "#challenge-running, #challenge-form, #cf-chl-widget, "
            "iframe[src*='challenges.cloudflare.com'], div.cf-turnstile"
        ))
    except Exception:
        return False


# Si hay verificación de Cloudflare, espera hasta "timeout" segundos a que se resuelva . Devuelve True si se superó.
# Conexión: la usan abrir() y servicios.aceptar_cookies.
def esperar_cloudflare(driver, timeout=ESPERA_CLOUDFLARE):
    if not _hay_cloudflare(driver):
        return True
    print("Verificación de Cloudflare detectada, esperando... ")
    fin = time.time() + timeout
    while time.time() < fin:
        time.sleep(1)
        if not _hay_cloudflare(driver):
            pausa(2.5, 4.5)
            print("Cloudflare superado.")
            return True
    print("Tiempo agotado esperando a Cloudflare.")
    return False


# Navega a una URL con pausa previa y espera a Cloudflare. Devuelve True si la página cargó.
# Conexión: es la forma estándar de abrir páginas en imdb_juegos y metacritic_juegos.
def abrir(driver, url):
    """Espera, navega y espera a Cloudflare. Devuelve True si la página cargó."""
    pausa(1.5, 3.5)
    driver.get(url)
    return esperar_cloudflare(driver)
