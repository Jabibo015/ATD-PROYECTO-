# =============================================================================
# socket_servidor.py - Servidor TCP: punto de entrada de la aplicación (python socket_servidor.py).
# Recibe las peticiones del cliente, saca las candidatas de TMDb/IGDB y lanza el scraping completo.
# Conexión: tmdb_pelis, tmdb_series e igdb_juegos que devuelven las (candidatas); servicios.py (scraping del resto
# de fuentes); lo consume socket_cliente.py. Solo atiende a un cliente a la vez.
# =============================================================================

import json
from socket import *
from datetime import datetime, timezone
import tmdb_pelis
import tmdb_series
import igdb_juegos
import servicios

# Puerto en el que escucha el servidor 
PUERTO = 10000


# Excepción propia para avisar de que el cliente cerró la conexión a mitad de una respuesta.
# Hereda de BaseException (no de Exception) a propósito: así los "except Exception" de
# servicios.py no la capturan y el scraping se corta en vez de seguir sin nadie escuchando.
class ClienteDesconectado(BaseException):
    """BaseException a propósito: así los 'except Exception' de servicios no la tragan
    y el scraping se corta si el cliente se va."""


# ---------- Candidatas ----------
# Devuelve el año de lanzamiento de un resultado bruto de TMDb o IGDB (IGDB da un timestamp
# Unix en first_release_date; TMDb da una fecha en texto). Conexión: la usa _candidata.
def _anio(r):
    ts = r.get("first_release_date")          # IGDB: timestamp Unix
    if ts:
        return datetime.fromtimestamp(ts, tz=timezone.utc).year # un ejemplo de cadena sería: "2023-06-15" y devuelve 2023
    return r.get("year") or (r.get("release_date") or r.get("first_air_date") or "")[:4]


# Convierte un resultado bruto de TMDb/IGDB al formato común que se envía al cliente:
# {id, titulo, anio}. Conexión: la usan las tres funciones candidatas_*.
def _candidata(r):
    titulo = r.get("title") or r.get("name") or ""
    return {"id": r["id"], "titulo": titulo, "anio": str(_anio(r) or "")}


# Busca películas en TMDb (tmdb_pelis.buscar_candidatas) y devuelve hasta 5 candidatas en el
# formato común para que la persona elija una.
def candidatas_pelicula(titulo):
    return [_candidata(r) for r in tmdb_pelis.buscar_candidatas(titulo, max_resultados=5)]


# Busca series en TMDb (tmdb_series.buscar_candidatas) y devuelve hasta 5 candidatas en el
# formato común para que la persona elija una.
def candidatas_serie(titulo):
    return [_candidata(r) for r in tmdb_series.buscar_candidatas(titulo, max_resultados=5)]


# Busca juegos en IGDB (igdb_juegos.buscar_candidatas), descarta los que no tienen fecha de
# lanzamiento (suelen ser mods o proyectos de fans), los ordena por número de valoraciones
# y devuelve los 5 primeros en el formato común.
def candidatas_videojuego(titulo):
    brutas = igdb_juegos.buscar_candidatas(titulo, max_resultados=10)
    # Solo juegos con fecha de lanzamiento, los más valorados primero
    con_fecha = [r for r in brutas if r.get("first_release_date") or r.get("year")]
    con_fecha.sort(key=lambda r: r.get("rating_count") or 0, reverse=True) # Para no crear una función auxiliar empleo lambda : r para ordenar por rating_count, si no tiene rating_count devuelve 0. De esta manera los juegos con más valoraciones aparecerán primero en la lista.
    return [_candidata(r) for r in con_fecha[:5]]


# Tabla de portales: tipo -> (función de candidatas, función de scraping de servicios.py).
# Para añadir un portal nuevo basta con añadir una entrada aquí.
PORTALES = {
    "pelicula": (candidatas_pelicula, servicios.procesar_pelicula),
    "serie": (candidatas_serie, servicios.procesar_serie),
    "videojuego": (candidatas_videojuego, servicios.procesar_videojuego),
}


# ---------- Red ----------
# Lee del socket hasta encontrar un salto de línea (TCP es un flujo de bytes: una petición puede
# llegar en varios trozos). Devuelve la petición como texto, sin espacios sobrantes.
#Así detecta cuando el cliente ha cerrado la conexión (recv devuelve b""), y en ese caso lanza ClienteDesconectado.
#Así evitamos el problema de que el cliente cierre la conexión a mitad de una respuesta y el servidor siga intentando enviar datos a un socket cerrado y no se quede colgado.
def recibir_linea(sock):
    datos = b"" 
    while not datos.endswith(b"\n"):
        trozo = sock.recv(4096)
        if not trozo:
            break
        datos += trozo
    return datos.decode().strip()


# Envía un mensaje JSON al cliente en una sola línea (el cliente lee línea a línea). Si el cliente
# ya no está conectado lanza ClienteDesconectado.
# Conexión: la usan atender y los callbacks avance/emitir que recibe servicios.py.
def enviar(sock, mensaje):
    try:
        linea = json.dumps(mensaje, ensure_ascii=False, default=str) + "\n"
        sock.sendall(linea.encode())
    except OSError:
        raise ClienteDesconectado()


# ---------- Lógica ----------
# Procesa una petición "accion|tipo|valor". Con "buscar" devuelve las candidatas; con "detalle"
# lanza el scraping (servicios.procesar_*), envía cada fuente según termina y al final el
# resumen y {"fin": true}. Conexión: la llama el bucle principal de este archivo y elige las
# funciones de cada tipo en PORTALES.
def atender(sock, peticion):
    try:
        accion, tipo, valor = peticion.split("|", 2)
    except ValueError:
        enviar(sock, {"error": "Formato inválido. Usa: accion|tipo|valor"})
        return

    portal = PORTALES.get(tipo.strip().lower())
    if portal is None:
        enviar(sock, {"error": f"Tipo desconocido: {tipo}"})
        return
    candidatas, procesar = portal

    if accion == "buscar":
        try:
            enviar(sock, {"candidatas": candidatas(valor.strip())})
        except Exception as e:
            enviar(sock, {"error": str(e)})

    elif accion == "detalle":
        try:
            item = json.loads(valor)
        except json.JSONDecodeError:
            enviar(sock, {"error": "El item elegido no es un JSON válido"})
            return

        # Callback que se pasa a servicios.py: reenvía al cliente los mensajes de estado
        # ("Buscando en imdb...") mientras el scraping está en marcha.
        def avance(texto):
            enviar(sock, {"estado": texto})

        # Callback que se pasa a servicios.py: envía al cliente el resultado (o el error) de cada fuente
        # en cuanto está listo.
        def emitir(fuente, datos, error=None):
            if error:
                enviar(sock, {"fuente": fuente, "error": error})
            else:
                enviar(sock, {"fuente": fuente, "datos": datos})

        try:
            _, resumen = procesar(item["id"], avance, emitir)
            enviar(sock, {"resumen": resumen})
        except Exception as e:
            enviar(sock, {"error": str(e)})
        enviar(sock, {"fin": True})

    else:
        enviar(sock, {"error": f"Acción desconocida: {accion}"})


# Bucle principal: abre el socket, espera clientes y atiende una conexión cada vez.

socket_servidor = socket(AF_INET, SOCK_STREAM)
socket_servidor.bind(("", PUERTO))
socket_servidor.listen()
print(f"Servidor escuchando en el puerto {PUERTO}")

try:
    while True:
        socket_conexion, direccion = socket_servidor.accept()
        try:
            peticion = recibir_linea(socket_conexion)
            print(direccion, "->", peticion)
            atender(socket_conexion, peticion)
        except ClienteDesconectado:
            print("El cliente cerró la conexión")
        finally:
            socket_conexion.close()
except KeyboardInterrupt:
    print("Servidor detenido")
finally:
    socket_servidor.close()