# =============================================================================
# socket_cliente.py - Cliente TCP: portal de consola que usa la persona.
# Pide el tipo de portal (película, serie, videojuego) y un título, deja elegir entre las
# candidatas y va mostrando cada fuente según llega.
# Conexión: habla por socket (puerto 10000) con socket_servidor.py 
# Protocolo: envía "accion|tipo|valor" y recibe mensajes JSON
# Presentación: usa la librería rich (pip install rich) para menús, tablas, paneles y spinner.
# =============================================================================

import json
from socket import *

from rich import box
from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.prompt import Prompt
from rich.table import Table
from rich.text import Text

# Dirección y puerto del servidor (socket_servidor.py)
SERVIDOR = "localhost"
PUERTO = 10000

TIPOS = {"1": "pelicula", "2": "serie", "3": "videojuego"}

# Nombre con el que se muestra cada tipo en el menú
NOMBRES_TIPO = {"1": "Películas", "2": "Series", "3": "Videojuegos"}

# Color de cada fuente (los nombres coinciden con los que envía servicios.py por socket)
COLORES = {
    "tmdb": "cyan", "igdb": "cyan", "letterboxd": "green",
    "imdb": "yellow", "metacritic": "magenta", "backloggd": "blue",
}

# Consola de rich: todas las salidas por pantalla pasan por ella
console = Console()


# Envía una petición al servidor (una conexión nueva por petición) y devuelve un generador que
# entrega cada mensaje JSON en cuanto llega, sin esperar al final.
# Conexión: la usan el paso 1 (accion "buscar": candidatas) y el paso 2 (accion "detalle":
# scraping de las fuentes) del bucle principal; quien responde es socket_servidor.py.
def consultar(accion, tipo, valor):
    """Envía la petición y devuelve un generador con cada línea JSON según llega."""
    s = socket(AF_INET, SOCK_STREAM)
    s.connect((SERVIDOR, PUERTO))
    s.sendall(f"{accion}|{tipo}|{valor}\n".encode()) #sendall envía todos los bytes de la cadena en UTF-8
    with s.makefile("r", encoding="utf-8") as f:  # makefile lee línea a línea y decodifica 
        for linea in f:
            if linea.strip():
                yield json.loads(linea) # Convertimos el JSON en diccionario para trabajar cómodamente
    s.close()


ETIQUETAS = {
    "score": "Nivel de coincidencia",
    "titulo": "Título",
    "anio": "Año",
    "duracion_min": "Duración (min)",
    "generos": "Géneros",
}


# ------- BLOQUE GENERADO POR IA: PRESENTACIÓN CON RICH (menú, tablas, paneles, spinner) -------

# Convierte el nombre de un campo de los datos ("nota_imdb") en una etiqueta legible ("Nota imdb").
# Conexión: la usan mostrar_fuente y mostrar_resumen con las claves que envía socket_servidor.py.
def etiqueta(clave):
    return ETIQUETAS.get(clave, clave.replace("_", " ").capitalize()) # capitalize convierte la primera letra en mayúscula y el resto en minúscula


# Prepara un valor recibido del servidor para mostrarlo: las listas se unen con comas y los vacíos
# salen como un guion tenue. Devuelve un Text para que rich no interprete corchetes del título
# como formato (por ejemplo "[REC]").
# Conexión: la usan mostrar_candidatas, mostrar_fuente y mostrar_resumen.
def formatear_valor(valor):
    if valor in (None, "", [], {}):
        return Text("—", style="dim")
    if isinstance(valor, list):
        valor = ", ".join(str(v) for v in valor)
    return Text(str(valor))


# Muestra un mensaje de error en un panel rojo.
# Conexión: la usan elegir_candidata, mostrar_detalle y el bucle principal (portal) cuando
# socket_servidor.py responde con un error o no se puede conectar con él.
def mostrar_error(texto):
    console.print(Panel(Text(str(texto)), title="[bold red]Error[/]", border_style="red", expand=False))


# Muestra el menú principal con los tres portales y la opción de salir.
# Conexión: la llama el bucle principal (portal); las opciones salen de NOMBRES_TIPO.
def mostrar_menu():
    tabla = Table(show_header=False, box=None, padding=(0, 2))
    tabla.add_column(style="bold cyan", justify="right")
    tabla.add_column()
    for numero, nombre in NOMBRES_TIPO.items():
        tabla.add_row(numero, nombre)
    tabla.add_row("0", "Salir")
    console.print()
    console.print(Panel(tabla, title="[bold]PORTAL DE BÚSQUEDA[/]", border_style="cyan", expand=False))


# Muestra las candidatas que devolvió el servidor (TMDb o IGDB) en una tabla numerada para que
# la persona elija una. Conexión: la llama elegir_candidata con la lista de socket_servidor.py.
def mostrar_candidatas(candidatas):
    tabla = Table(title="Resultados encontrados", box=box.ROUNDED, header_style="bold cyan",
                  title_style="bold")
    tabla.add_column("#", justify="right", style="bold")
    tabla.add_column("Título", overflow="fold")
    tabla.add_column("Año", justify="center")
    for i, c in enumerate(candidatas, 1):
        tabla.add_row(str(i), Text(c["titulo"]), formatear_valor(c["anio"]))
    console.print()
    console.print(tabla)


# Muestra los datos de UNA fuente (TMDb, IMDb, Metacritic...) en un panel del color de esa fuente.
# Si la fuente falló o no encontró coincidencia, muestra un panel de aviso en su lugar.
# Conexión: la llama mostrar_detalle por cada mensaje {"fuente": ...} que emite servicios.py.
def mostrar_fuente(msg):
    nombre = msg["fuente"]
    color = COLORES.get(nombre, "white")
    titulo = f"[bold {color}]{nombre.upper()}[/]"

    if "error" in msg:
        sin_coincidencia = "Sin coincidencia" in msg["error"]
        estilo = "yellow" if sin_coincidencia else "red"
        aviso = msg["error"] if sin_coincidencia else f"No disponible: {msg['error']}"
        console.print(Panel(Text(aviso, style=estilo), title=titulo, border_style=estilo,
                            expand=False))
        return

    tabla = Table(show_header=False, box=None, padding=(0, 1))
    tabla.add_column(style="bold", no_wrap=True)
    tabla.add_column(overflow="fold")
    for clave, valor in msg["datos"].items():
        tabla.add_row(etiqueta(clave), formatear_valor(valor))
    console.print(Panel(tabla, title=titulo, border_style=color, box=box.ROUNDED))


# Muestra el resumen final (las notas de todas las fuentes juntas) en una tabla, con las notas
# resaltadas para poder compararlas de un vistazo.
# Conexión: la llama mostrar_detalle con el mensaje {"resumen": ...} que envía socket_servidor.py.
def mostrar_resumen(resumen):
    tabla = Table(title="RESUMEN", box=box.ROUNDED, header_style="bold", title_style="bold green",
                  border_style="green")
    tabla.add_column("Campo", style="bold")
    tabla.add_column("Valor", overflow="fold")
    for clave, valor in resumen.items():
        celda = formatear_valor(valor)
        if valor is not None and (clave.startswith("nota") or "score" in clave):
            celda.stylize("bold green")
        tabla.add_row(etiqueta(clave), celda)
    console.print()
    console.print(tabla)


# Paso 2: pide al servidor el detalle de la candidata elegida y va mostrando cada fuente según
# llega, con un spinner que indica en qué fuente está trabajando el servidor.
# Conexión: usa consultar("detalle") contra socket_servidor.py; la llama el bucle principal (portal).
def mostrar_detalle(tipo, elegida):
    anio = f" ({elegida['anio']})" if elegida["anio"] else ""
    console.print()
    console.rule(Text(f"{elegida['titulo']}{anio}", style="bold"))
    with console.status("[bold]Conectando con el servidor...[/]") as estado:
        for msg in consultar("detalle", tipo, json.dumps(elegida, ensure_ascii=False)):
            if "estado" in msg:
                estado.update(f"[bold]{escape(msg['estado'])}[/]")
            elif "fuente" in msg:
                mostrar_fuente(msg)
            elif "resumen" in msg:
                mostrar_resumen(msg["resumen"])
            elif "error" in msg:
                mostrar_error(msg["error"])
            elif msg.get("fin"):
                console.rule("[dim]Fin[/]")

# ------- FIN BLOQUE GENERADO POR IA -------


# Paso 1: pide al servidor las candidatas del título (TMDb o IGDB), las muestra y deja elegir una.
# Devuelve la candidata elegida, o None si hubo un error, no hay resultados o se cancela con Enter.
# Conexión: usa consultar("buscar") contra socket_servidor.py; la llama el bucle principal (portal).
def elegir_candidata(tipo, titulo):
    with console.status("[bold]Buscando candidatas...[/]"):
        respuesta = next(consultar("buscar", tipo, titulo), None) # Esto lo que hace es enviar la petición al servidor y esperar la primera línea de respuesta, que contiene las candidatas
    if respuesta is None:
        mostrar_error("El servidor cerró la conexión sin responder")
        return None
    if "error" in respuesta:
        mostrar_error(respuesta["error"])
        return None

    candidatas = respuesta["candidatas"]
    if not candidatas:
        console.print("[yellow]Sin resultados[/]")
        return None

    # Una vez tenemos las primeras busquedas de las API'S se muestran al usuario para que elija una de ellas y se le muestre la información detallada de la misma.
    mostrar_candidatas(candidatas)
    eleccion = Prompt.ask("Elige un número (Enter para cancelar)", default="", show_default=False).strip()
    if not eleccion.isdigit() or not (1 <= int(eleccion) <= len(candidatas)):
        return None
    return candidatas[int(eleccion) - 1]


# --------------CÓDIGO CLIENTE ---------------------------------------------------

# Bucle principal del portal: elegir tipo -> escribir título -> elegir candidata -> ver fuentes.
# Si no se puede hablar con socket_servidor.py avisa y vuelve al menú en lugar de cerrarse.
def portal():
    while True:
        mostrar_menu()
        opcion = Prompt.ask("Elige portal", choices=[*TIPOS, "0"])

        if opcion == "0":
            break
        tipo = TIPOS[opcion]

        titulo = Prompt.ask("Título").strip()
        if not titulo:
            continue # Si no se escribe nada, vuelve a pedir el tipo de portal

        try:
            elegida = elegir_candidata(tipo, titulo)
            if elegida:
                mostrar_detalle(tipo, elegida)
        except ConnectionRefusedError:
            mostrar_error(f"No se pudo conectar con el servidor en {SERVIDOR}:{PUERTO}.\n"
                          "¿Está arrancado socket_servidor.py?")
        except OSError as e:
            mostrar_error(f"Se perdió la conexión con el servidor: {e}")


# Punto de entrada: Ctrl+C sale con un mensaje en lugar de mostrar el traceback.
if __name__ == "__main__":
    try:
        portal()
    except (KeyboardInterrupt, EOFError):
        console.print("\n[dim]Hasta luego[/]")
