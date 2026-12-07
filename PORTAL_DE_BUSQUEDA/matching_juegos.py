# =============================================================================
# matching_juegos.py - Emparejamiento de videojuegos: decide si una ficha encontrada en otra web
# es el mismo juego que la ficha de IGDB.
# Conexión: lo usan imdb_juegos, metacritic_juegos y backloggd_juegos (puntuar y UMBRAL).
# =============================================================================

from rapidfuzz import fuzz  # pip install rapidfuzz

UMBRAL = 0.70


# Pasa un título a minúsculas y lo divide en palabras, cambiando "&" por "and" y quitando signos.
# Conexión: la usan sim_titulo y, a través de ella, _numeros.
def normalizar(titulo):
    titulo = titulo.lower().replace("’", "'").replace("–", "-").replace("&", " and ")
    return "".join(c if c.isalnum() else " " for c in titulo).split()


# Devuelve los números que aparecen en una lista de palabras ("halo 2" -> {"2"}).
# Conexión: la usa sim_titulo para distinguir secuelas.
def _numeros(tokens):
    return {t for t in tokens if t.isdigit()}


# Similitud (0 a 1) entre un título candidato y todos los de referencia (nombre y alternativos de
# IGDB); se queda con la mejor. Si los números no coinciden (Halo 2 frente a Halo 3) la reduce.
# Conexión: la usa puntuar. Emplea la distancia de Levenshtein (fuzz.ratio) y la distancia ponderada (fuzz.WRatio) de rapidfuzz.
def sim_titulo(candidato, titulos_ref):
    """Mejor similitud contra cualquiera de los títulos de referencia (nombre + alternativos).
    Si los números no coinciden (secuelas: 'Halo 2' vs 'Halo 3'), se penaliza."""
    cand = normalizar(candidato)
    mejor = 0.0
    for t in titulos_ref:
        if not t:
            continue
        ref = normalizar(t)
        base = max(fuzz.ratio(" ".join(cand), " ".join(ref)),
                   0.9 * fuzz.WRatio(" ".join(cand), " ".join(ref))) / 100
        if _numeros(cand) != _numeros(ref):
            base *= 0.7
        mejor = max(mejor, base)
    return mejor


# Compara años con más tolerancia que en cine (un juego sale en años distintos según plataforma o
# región); 0.5 si falta algún dato. Conexión: la usa puntuar.
def sim_anio(a, b):
    """Más tolerante que en cine: un juego sale en años distintos según plataforma/región."""
    if a is None or b is None:
        return 0.5
    dif = abs(a - b)
    return 1.0 if dif == 0 else 0.7 if dif == 1 else 0.4 if dif == 2 else 0.2 if dif == 3 else 0.0


# Compara duraciones con diferencia relativa (las horas de juego varían mucho entre fuentes).
# Devuelve None si falta algún dato, para que puntuar no la tenga en cuenta.
# Conexión: la usa puntuar.
def sim_duracion(a, b):
    """Diferencia relativa (las horas de juego varían mucho entre fuentes)."""
    if not a or not b:
        return None
    dif = abs(a - b) / max(a, b)
    return 1.0 if dif <= 0.25 else 0.7 if dif <= 0.5 else 0.3 if dif <= 0.75 else 0.0


# Puntuación total (0 a 1). Con duración: 40% título + 35% año + 25% duración. Sin duración:
# 55% título + 45% año. Si el título no se parece (menos de 0.5) nunca supera 0.5. ref es la ficha
# de IGDB. imdb_juegos, metacritic_juegos y backloggd_juegos la comparan con UMBRAL (0.70).
def puntuar(ref, titulo, anio, duracion=None):
    """ref = dict de IGDB (titulos, year, runtime)."""
    t = sim_titulo(titulo, ref["titulos"])
    y = sim_anio(ref["year"], anio)
    d = sim_duracion(ref["runtime"], duracion)

    if d is None:   # la mayoría de fuentes no dan duración: pesa más el año
        score = 0.55 * t + 0.45 * y
    else:
        score = 0.40 * t + 0.35 * y + 0.25 * d

    if t < 0.5:     # sin parecido de título no se acepta (no hay duración fiable en juegos)
        score = min(score, 0.5)
    return round(score, 3)
