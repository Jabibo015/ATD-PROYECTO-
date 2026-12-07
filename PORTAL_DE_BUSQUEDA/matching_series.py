# =============================================================================
# matching_series.py - Emparejamiento de series: decide si una ficha encontrada en otra web es la
# misma serie que la ficha de TMDb.
# Conexión: lo usa imdb_series (puntuar y UMBRAL).
# =============================================================================

from rapidfuzz import fuzz  # pip install rapidfuzz

# Mismo sistema que en películas, pero con tolerancias de duración más amplias:
# en series la duración por episodio varía mucho entre fuentes (45 vs 50 min, etc.).
PESO_TITULO = 0.30
PESO_ANIO = 0.35
PESO_DURACION = 0.35
UMBRAL = 0.65


# Pasa un título a minúsculas y quita signos y símbolos raros para poder comparar títulos que
# vienen de webs distintas. Conexión: la usa sim_titulo.
def normalizar(titulo):
    titulo = titulo.lower().replace("’", "'").replace("–", "-").replace("⁄", "/")
    return "".join(c for c in titulo if c.isalnum() or c == " ").strip()


# Similitud (0 a 1) entre el título de un candidato y los de referencia (nombre y nombre original)
# con RapidFuzz; se queda con la mejor. Conexión: la usa puntuar. Empleamos la distancia de Levenshtein con ponderación de caracteres (WRatio).
def sim_titulo(candidato, titulos_ref):
    candidato = normalizar(candidato)
    return max(fuzz.WRatio(candidato, normalizar(t)) for t in titulos_ref if t) / 100


# Compara años de estreno: 1.0 si coinciden y baja con cada año de diferencia; 0.5 si falta algún
# dato. Conexión: la usa puntuar.
def sim_anio(a, b):
    if a is None or b is None:
        return 0.5
    dif = abs(a - b)
    return 1.0 if dif == 0 else 0.6 if dif == 1 else 0.2 if dif == 2 else 0.0


# Compara la duración por episodio en minutos, con más tolerancia que en películas (5, 10 y 20
# minutos); 0.5 si falta algún dato. Conexión: la usa puntuar.
def sim_duracion(a, b):
    if a is None or b is None:
        return 0.5
    dif = abs(a - b)
    return 1.0 if dif <= 5 else 0.7 if dif <= 10 else 0.3 if dif <= 20 else 0.0


# Puntuación total (0 a 1) = 30% título + 35% año + 35% duración. Si el título no se parece, solo
# vale cuando año y duración son casi exactos. ref es la ficha de TMDb de la serie. imdb_series la
# compara con UMBRAL para aceptar o rechazar un candidato.
def puntuar(ref, titulo, anio, duracion):
    """ref = dict de TMDb series (name, original_name, year, runtime)."""
    t = sim_titulo(titulo, [ref["name"], ref.get("original_name")])
    y = sim_anio(ref["year"], anio)
    d = sim_duracion(ref["runtime"], duracion)
    score = PESO_TITULO * t + PESO_ANIO * y + PESO_DURACION * d

    # Si el título no se parece, solo vale si año Y duración son casi exactos
    if t < 0.5 and not (y == 1.0 and d == 1.0):
        score = min(score, 0.5)
    return round(score, 3)
