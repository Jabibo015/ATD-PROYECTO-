# =============================================================================
# backloggd_juegos.py - Scraper de Backloggd para videojuegos, sin navegador (requests +
# BeautifulSoup).
# Conexión: servicios.procesar_videojuego lo llama con la ficha de IGDB (igdb_juegos); usa
# matching_juegos.puntuar para elegir la ficha correcta y utils_juegos.pausa para espaciar peticiones.
# =============================================================================

import re
import time
import unicodedata

import requests
from bs4 import BeautifulSoup  # pip install beautifulsoup4
from urllib.parse import quote
from matching_juegos import puntuar, UMBRAL
from utils_juegos import pausa

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
}


# Excepciones manuales: título (de IGDB) -> slug de Backloggd, para juegos cuyo slug no se puede
# deducir del título. buscar_en_backloggd las prueba antes que cualquier otro candidato.
EXCEPCIONES_BACKLOGGD = {
    # Títulos principales / sagas con subtítulos o nombres particulares
    "Baldur's Gate 3": "baldurs-gate-iii",
    "The Legend of Zelda: Majora's Mask": "the-legend-of-zelda-majora-s-mask",
    "Final Fantasy VI": "final-fantasy-vi--2",
    "Conker's Bad Fur Day": "conker-s-bad-fur-day",
    "Fallout": "fallout-a-post-nuclear-role-playing-game",
    "Shin Megami Tensei: Persona 4": "persona-4",
    "Shin Megami Tensei: Persona 3 Portable": "persona-3-portable",
    "Shin Megami Tensei: Persona 3 FES": "persona-3-fes",
    "Super Mario Advance 4: Super Mario Bros. 3": "super-mario-advance-4-super-mario-bros-3",
    "The Legend of Zelda: A Link to the Past & Four Swords": "the-legend-of-zelda-a-link-to-the-past-and-four-swords",
    # Ediciones Switch 2 / Definitivas / Remasters / Colecciones
    "The Legend of Zelda: Tears of the Kingdom - Nintendo Switch 2 Edition": "the-legend-of-zelda-tears-of-the-kingdom-nintendo-switch-2-edition",
    "The Legend of Zelda: Breath of the Wild - Nintendo Switch 2 Edition": "the-legend-of-zelda-breath-of-the-wild-nintendo-switch-2-edition",
    "Divinity: Original Sin II - Definitive Edition": "divinity-original-sin-ii-definitive-edition",
    "Dragon Quest XI S: Echoes of an Elusive Age - Definitive Edition": "dragon-quest-xi-s-echoes-of-an-elusive-age-definitive-edition",
    "Diablo III: Ultimate Evil Edition": "diablo-iii-reaper-of-souls-ultimate-evil-edition",
    "Super Mario 3D World + Bowser's Fury": "super-mario-3d-world-plus-bowsers-fury",
    "Quake II - Enhanced Edition": "quake-plus-quake-ii-enhanced-bundle",
    # Expansiones / DLCs / Episodios
    "The Witcher 3: Wild Hunt - Blood and Wine": "the-witcher-3-wild-hunt-blood-and-wine",
    "The Witcher 3: Wild Hunt - Hearts of Stone": "the-witcher-3-wild-hunt-hearts-of-stone",
    "Monster Hunter: World - Iceborne": "monster-hunter-world-iceborne",
    "The Walking Dead: A Telltale Games Series": "the-walking-dead",
    "The Walking Dead: Episode 5 - No Time Left": "the-walking-dead-season-one-episode-5-no-time-left",
    # Otros títulos con "N/A"
    "Sid Meier's Civilization IV": "sid-meier-s-civilization-iv",
    "Sid Meier's Civilization III": "sid-meier-s-civilization-iii",
    "Sid Meier's Civilization V": "sid-meier-s-civilization-v",
    "Sid Meier's Gettysburg!": "sid-meier-s-gettysburg",
    "Sid Meier's Alpha Centauri": "sid-meier-s-alpha-centauri",
    "Pro Evolution Soccer 2": "pro-evolution-soccer-2--1",
    "Uncharted 4: A Thief's End": "uncharted-4-a-thief-s-end",
    "Uncharted 3: Drake's Deception": "uncharted-3-drake-s-deception",
    "Eternal Darkness: Sanity's Requiem": "eternal-darkness-sanity-s-requiem",
    "Ratchet & Clank: Up Your Arsenal": "ratchet-clank-up-your-arsenal",
    "Ratchet & Clank: Going Commando": "ratchet-clank-going-commando",
    "Tom Clancy's Ghost Recon Advanced Warfighter": "tom-clancy-s-ghost-recon-advanced-warfighter",
    "Mario & Luigi: Superstar Saga": "mario-luigi-superstar-saga",
    "Mario & Luigi: Bowser's Inside Story": "mario-luigi-bowser-s-inside-story",
    "Marvel vs. Capcom 2": "marvel-vs-capcom-2-new-age-of-heroes",
    "Black & White": "black-white",
    "NBA Street Vol. 2": "nba-street-vol-2",
    "FIFA 10": "fifa-soccer-10",
    "FIFA 13": "fifa-soccer-13",
    "Star Wars Rogue Leader: Rogue Squadron II": "star-wars-rogue-squadron-ii-rogue-leader",
    "WWF SmackDown! 2: Know Your Role": "wwf-smackdown-2-know-your-role",
    "Falcon 4.0: Allied Force": "falcon-4-dot-0",
    "Flight Simulator 2002": "microsoft-flight-simulator-2002",
    "GTR 2": "gtr-2-fia-gt-racing-game",
    "Command & Conquer: Red Alert": "command-conquer-red-alert",
    "Worldwide Soccer Manager 2005": "football-manager-2005",
    "Pokémon Pokopia": "pokemon-pokopia",
    "Thank Goodness You're Here!": "thank-goodness-youre-here",
    "Homeworld: Cataclysm": "homeworld-emergence",
}

MAX_SLUGS = 5


# Convierte un título en el slug que usa Backloggd en sus URLs (sin acentos, minúsculas, guiones).
# Conexión: la usa buscar_en_backloggd como respaldo cuando la búsqueda no da la ficha.
def generar_slug(nombre):
    """Mismo método que tu script: título -> slug de Backloggd."""
    texto = unicodedata.normalize("NFKD", nombre)
    texto = texto.encode("ascii", "ignore").decode("ascii").lower()
    texto = texto.replace("&", " ")
    texto = re.sub(r"[^a-z0-9\s-]", "", texto)
    return re.sub(r"[\s-]+", "-", texto).strip("-")


# Descarga la ficha de un juego en Backloggd por su slug y extrae título, año, nota, duración,
# géneros y plataformas. Devuelve None si la página no existe (404 o la página "Welp, this is
# awkward..."). Conexión: la llama buscar_en_backloggd.
def _leer_ficha(slug):
    url = f"https://backloggd.com/games/{slug}/"
    r = requests.get(url, headers=HEADERS, timeout=15)
    if r.status_code == 404:
        return None
    r.raise_for_status()

    soup = BeautifulSoup(r.text, "html.parser")
    texto = soup.get_text(" ", strip=True)

    h1 = soup.find("h1")
    titulo = h1.get_text(strip=True) if h1 else ""
    if titulo.lower().startswith("welp"):      # página "no existe" (devuelve 200)
        return None

    # Año de lanzamiento: enlace de la ficha a la biblioteca por año (VERIFICAR selector)
    anio = None
    for a in soup.find_all("a", href=True):
        if "release_year" in a["href"]:
            d = "".join(c for c in a.get_text() if c.isdigit())
            if len(d) == 4:
                anio = int(d)
                break

    valoracion = None
    if "Avg Rating" in texto:
        v = texto.split("Avg Rating", 1)[1].split()[0]
        try:
            valoracion = float(v)*2
        except ValueError:
            pass

    duracion = None
    elem = soup.find(class_="mb-0 stat-value element-revealed")
    if elem:
        v = elem.text.strip()[:-1].strip()
        try:
            horas = float(v)
            duracion = round(horas * 60) if horas > 0 else None
        except ValueError:
            pass

    generos = []
    cont = soup.find("div", class_="col-auto col-md ml-auto my-auto")
    if cont:
        generos = [g.get_text(strip=True) for g in cont.find_all("a", class_="game-details-value")
                   if g.get_text(strip=True)]

    plataformas = []
    cont = soup.find("div", id="game-page-platforms")
    if cont:
        plataformas = [p.get_text(strip=True) for p in cont.find_all("a", class_="game-page-platform")
                       if p.get_text(strip=True)]

    return {
        "titulo": titulo, "anio": anio, "valoracion": valoracion,
        "duracion_min": duracion, "generos": generos, "plataformas": plataformas,
        "url": url,
    }


# Busca un título en la búsqueda de Backloggd y devuelve los slugs de las fichas encontradas.
# Así se localizan juegos con sufijos en la URL (remakes, ediciones). Conexión: la usa
# buscar_en_backloggd.

### BLOQUE GENERADO POR IA ### GEMINI -4
def _slugs_por_busqueda(titulo):
    limpio = re.sub(r"[^\w\s]", " ", titulo)
    url = f"https://backloggd.com/search/games/{quote(limpio.strip())}/"
    r = requests.get(url, headers=HEADERS, timeout=15)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "html.parser")
    slugs = []
    for a in soup.find_all("a", href=True):
        href = a["href"].replace("https://backloggd.com", "")
        m = re.fullmatch(r"/games/([^/]+)/?", href)
        if m and m.group(1) not in slugs:
            slugs.append(m.group(1))
    return slugs

### FIN BLOQUE GENERADO POR IA ###


# Reúne candidatos (excepciones manuales, resultados de la búsqueda de Backloggd y slugs generados
# a partir de los títulos de IGDB), lee cada ficha, la puntúa con matching_juegos.puntuar y
# devuelve la mejor si supera UMBRAL, o None. Conexión: la llama servicios.procesar_videojuego.
def buscar_en_backloggd(ref):
    """ref = dict de IGDB. Candidatos: excepciones + búsqueda de Backloggd + slugs generados."""
    slugs = [EXCEPCIONES_BACKLOGGD[t] for t in ref["titulos"] if t in EXCEPCIONES_BACKLOGGD]

    try:
        encontrados = _slugs_por_busqueda(ref["name"])
        print(f"  [Backloggd] la búsqueda devolvió {len(encontrados)} fichas")
        slugs += encontrados
    except Exception as e:
        print(f"  [Backloggd] error en la búsqueda: {e}")
    pausa(1.5, 3.0)

    slugs += [generar_slug(t) for t in ref["titulos"]]     # respaldo
    slugs = list(dict.fromkeys(s for s in slugs if s))[:MAX_SLUGS]

    mejor, mejor_score = None, 0
    for slug in slugs:
        try:
            ficha = _leer_ficha(slug)
        except Exception as e:
            print(f"  [Backloggd] error con '{slug}': {e}")
            pausa(2.0, 4.0)
            continue
        pausa(1.5, 3.0)
        if not ficha:
            continue

        score = puntuar(ref, ficha["titulo"], ficha["anio"], ficha["duracion_min"])
        print(f"  [Backloggd] {ficha['titulo']} | {ficha['anio']} | {ficha['duracion_min']} min -> {score}")
        ficha["score"] = score
        if score > mejor_score:
            mejor, mejor_score = ficha, score
        if score >= 0.95:
            break

    return mejor if mejor and mejor_score >= UMBRAL else None
