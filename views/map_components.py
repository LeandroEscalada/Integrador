"""Componentes de mapa compartidos por los dos módulos.

Concentra las **convenciones visuales** (un mismo color significa lo mismo en
toda la aplicación), la creación del mapa con el encuadre recordado y las
piezas de dibujo. Las calles se dibujan con su geometría real y con la arista
concreta que eligió el algoritmo (``graph_manager.edge_coordinates``).

Capa de presentación: no calcula recorridos.
"""

from __future__ import annotations

import hashlib
import html
import math
from typing import Any, Iterable, MutableMapping, Optional, Sequence

import folium
import networkx as nx
import streamlit as st
from streamlit_folium import st_folium

from algoritmos.heuristics import haversine_meters
from core import graph_manager as gm
from models.delivery import DeliveryStatus
from models.search_result import EdgeRef, NodeId
from views import session_state as ss

# --------------------------------------------------------------------------- #
# Convenciones visuales
# --------------------------------------------------------------------------- #
COLOR_DEPOSITO = "#1b2a41"  # azul muy oscuro
COLOR_PENDIENTE = "#1f6fb2"  # azul: entrega pendiente y recorrido por hacer
COLOR_COMPLETADA = "#2e8540"  # verde: entrega hecha y recorrido realizado
COLOR_INALCANZABLE = "#c62828"  # rojo: entrega sin camino y calle cortada
COLOR_VEHICULO = "#ef7d00"  # naranja
COLOR_ORIGINAL = "#7d7d7d"  # gris discontinuo: plan original de referencia
COLOR_CANDIDATO = "#7b1fa2"  # violeta: calle seleccionada, sin confirmar

COLOR_RECORRIDO_PENDIENTE = COLOR_PENDIENTE
COLOR_RECORRIDO_REALIZADO = COLOR_COMPLETADA
COLOR_BLOQUEO = COLOR_INALCANZABLE

COLOR_ENTREGA = {
    DeliveryStatus.PENDIENTE: COLOR_PENDIENTE,
    DeliveryStatus.ENTREGADA: COLOR_COMPLETADA,
    DeliveryStatus.INALCANZABLE: COLOR_INALCANZABLE,
}

# Identificadores de los mapas: uno por módulo.
MAPA_OPERACION = "operacion"
MAPA_COMPARADOR = "comparador"
MAPA_ZONA = "zona"  # vista previa y selección del centro de la zona

ALTURA_MAPA = 600
TESELAS = "OpenStreetMap"  # teselas públicas de OSM, sin clave de API

# Medidas del mapa en pantalla, usadas para elegir un zoom que encuadre un
# recorrido. El ancho depende de la ventana: este valor solo se usa hasta que el
# navegador informa el real (ver ancho_visible).
ANCHO_ENCUADRE_PX = 650
CLAVE_ANCHO = "ancho_mapa_"
ALTO_ENCUADRE_PX = ALTURA_MAPA
ZOOM_MAXIMO = 17
ZOOM_MINIMO = 3


# --------------------------------------------------------------------------- #
# Límite de la zona de trabajo
# --------------------------------------------------------------------------- #
COLOR_LIMITE = "#5f4b8b"
METROS_POR_GRADO = 111_320.0
AVISO_FUERA_DE_ZONA = (
    "El clic quedó fuera de la zona de trabajo. Marcá un punto dentro del "
    "recuadro punteado."
)


def limites_zona(zona: gm.Zone) -> list[tuple[float, float]]:
    """Esquinas (suroeste y noreste) del cuadrado que abarca la zona.

    La red vial se descarga en un cuadrado de lado igual a dos radios, no en un
    círculo.
    """
    d_lat = zona.radio_m / METROS_POR_GRADO
    d_lon = d_lat / max(math.cos(math.radians(zona.lat)), 1e-6)
    return [
        (zona.lat - d_lat, zona.lon - d_lon),
        (zona.lat + d_lat, zona.lon + d_lon),
    ]


def dentro_de_zona(zona: gm.Zone, lat: float, lon: float) -> bool:
    """True si el punto cae dentro del cuadrado de la zona (borde incluido)."""
    (sur, oeste), (norte, este) = limites_zona(zona)
    return sur <= lat <= norte and oeste <= lon <= este


def dibujar_limite_zona(contenedor, zona: gm.Zone) -> None:
    """Borde de la zona y sombreado de lo que queda fuera.

    Ninguna de las dos capas intercepta los clics.
    """
    (sur, oeste), (norte, este) = limites_zona(zona)
    zona_interior = [(sur, oeste), (sur, este), (norte, este), (norte, oeste)]
    mundo = [(-85.0, -180.0), (-85.0, 180.0), (85.0, 180.0), (85.0, -180.0)]
    # Un polígono con un hueco: se sombrea todo menos la zona.
    folium.Polygon(
        [mundo, zona_interior],
        stroke=False,
        fill=True,
        fill_color="#000000",
        fill_opacity=0.22,
        interactive=False,
    ).add_to(contenedor)
    folium.Rectangle(
        [(sur, oeste), (norte, este)],
        color=COLOR_LIMITE,
        weight=3,
        dash_array="8 6",
        fill=False,
        interactive=False,
    ).add_to(contenedor)


# --------------------------------------------------------------------------- #
# Encuadre
# --------------------------------------------------------------------------- #
def _mercator_y(lat: float) -> float:
    """Ordenada de Web Mercator (en radianes) para una latitud."""
    lat = max(min(lat, 85.0), -85.0)
    return math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))


def vista_para_limites(
    puntos: Iterable[tuple[float, float]],
    ancho_px: int = ANCHO_ENCUADRE_PX,
    alto_px: int = ALTO_ENCUADRE_PX,
    margen: float = 0.85,
) -> Optional[tuple[tuple[float, float], int]]:
    """Centro y zoom que encuadran todos los puntos (lat, lon).

    Se calcula aquí, y no con ``fit_bounds`` de Leaflet, para poder **guardar**
    el encuadre resultante: así la ejecución siguiente redibuja el mapa en el
    mismo lugar en vez de volver al encuadre anterior.

    Returns:
        ((lat, lon), zoom), o None si no hay puntos.
    """
    lista = list(puntos)
    if not lista:
        return None
    lats = [p[0] for p in lista]
    lons = [p[1] for p in lista]
    sur, norte, oeste, este = min(lats), max(lats), min(lons), max(lons)
    centro = ((sur + norte) / 2, (oeste + este) / 2)

    fraccion_lon = max((este - oeste) / 360.0, 1e-9)
    fraccion_lat = max((_mercator_y(norte) - _mercator_y(sur)) / (2 * math.pi), 1e-9)
    zoom_lon = math.log2(ancho_px * margen / 256.0 / fraccion_lon)
    zoom_lat = math.log2(alto_px * margen / 256.0 / fraccion_lat)
    zoom = int(math.floor(min(zoom_lon, zoom_lat)))
    return centro, max(ZOOM_MINIMO, min(ZOOM_MAXIMO, zoom))


def ancho_visible(datos: Any, altura: int = ALTURA_MAPA) -> Optional[int]:
    """Ancho en píxeles del mapa, deducido del área que informa el navegador.

    Antes de la primera interacción ``st_folium`` no informa lo que se ve sino
    la extensión de lo dibujado. Se distingue porque la altura que resulta de
    esos límites no coincide con la del mapa: en ese caso se devuelve None.
    """
    try:
        suroeste = datos["bounds"]["_southWest"]
        noreste = datos["bounds"]["_northEast"]
        pixeles_mundo = 256.0 * 2 ** float(datos["zoom"])
        ancho = (noreste["lng"] - suroeste["lng"]) / 360.0 * pixeles_mundo
        alto = (
            (_mercator_y(noreste["lat"]) - _mercator_y(suroeste["lat"]))
            / (2 * math.pi)
            * pixeles_mundo
        )
    except (KeyError, TypeError, ValueError):
        return None
    if ancho <= 0 or abs(alto - altura) > altura * 0.05:
        return None
    return round(ancho)


def encuadrar(
    estado: MutableMapping[str, Any], mapa: str, puntos: Iterable[tuple[float, float]]
) -> None:
    """Guarda como encuadre del mapa el que muestra todos los puntos."""
    ancho = estado.get(CLAVE_ANCHO + mapa, ANCHO_ENCUADRE_PX)
    vista = vista_para_limites(puntos, ancho_px=ancho)
    if vista is not None:
        ss.fijar_vista(estado, mapa, *vista)


def encuadrar_zona_si_falta(
    estado: MutableMapping[str, Any], mapa: str, zona: gm.Zone
) -> None:
    """La primera vez muestra la zona entera, para que se vea su límite."""
    if estado.get(ss.PREFIJO_VISTA + mapa) is None:
        encuadrar(estado, mapa, limites_zona(zona))


# --------------------------------------------------------------------------- #
# Mapa
# --------------------------------------------------------------------------- #
def nuevo_mapa(mapa: str, zona: gm.Zone) -> folium.Map:
    """Crea el mapa con el último encuadre del usuario."""
    centro, zoom = ss.vista_guardada(st.session_state, mapa, zona)
    return folium.Map(
        location=list(centro),
        zoom_start=zoom,
        tiles=TESELAS,
        control_scale=True,
    )


# Atributos que describen lo dibujado por un elemento de folium. Los
# identificadores internos (aleatorios en cada ejecución) quedan afuera.
_ATRIBUTOS_HUELLA = ("location", "locations", "options", "text")


def huella_contenido(contenido: folium.Map) -> str:
    """Resumen de lo que se dibuja en el mapa, sin su centro ni su zoom.

    Recorre los elementos agregados (líneas, marcadores, íconos, textos) y
    resume su tipo, coordenadas y opciones. Es mucho más barato que generar
    el HTML del mapa y no depende de los identificadores aleatorios de folium.
    """
    partes: list[str] = []

    def recorrer(elemento) -> None:
        for hijo in getattr(elemento, "_children", {}).values():
            partes.append(type(hijo).__name__)
            for atributo in _ATRIBUTOS_HUELLA:
                valor = getattr(hijo, atributo, None)
                if valor is not None:
                    partes.append(f"{atributo}={valor!r}")
            recorrer(hijo)

    recorrer(contenido)
    return hashlib.sha256("|".join(partes).encode("utf-8")).hexdigest()


def mostrar_mapa(contenido: folium.Map, mapa: str, altura: int = ALTURA_MAPA) -> Any:
    """Dibuja el mapa y recuerda su encuadre. Devuelve los datos de st_folium.

    Se piden siempre los mismos objetos (clic, centro, zoom y límites) para que
    el componente no cambie de configuración entre fases y no se reinicie.

    La vista inicial del mapa es la de :func:`session_state.vista_base`: no
    cambia mientras lo dibujado sea el mismo, de modo que hacer zoom o mover
    el mapa no lo vuelve a montar (ver allí el motivo).
    """
    vista = ((float(contenido.location[0]), float(contenido.location[1])),
             int(contenido.options.get("zoom", ss.ZOOM_INICIAL)))
    (lat, lon), zoom = ss.vista_base(
        st.session_state, mapa, huella_contenido(contenido), vista
    )
    contenido.location = [lat, lon]
    contenido.options["zoom"] = zoom

    datos = st_folium(
        contenido,
        height=altura,
        use_container_width=True,
        key=f"mapa_{mapa}",
        returned_objects=["last_clicked", "center", "zoom", "bounds"],
    )
    ancho = ancho_visible(datos, altura)
    if ancho is not None:
        st.session_state[CLAVE_ANCHO + mapa] = ancho
    ss.recordar_vista(st.session_state, mapa, datos)
    return datos


# --------------------------------------------------------------------------- #
# Dibujo de calles
# --------------------------------------------------------------------------- #
def dibujar_recorrido(
    contenedor,
    grafo: nx.Graph,
    aristas: Sequence[EdgeRef],
    color: str,
    peso: int = 5,
    opacidad: float = 0.85,
    guiones: Optional[str] = None,
    tooltip: Optional[str] = None,
) -> None:
    """Dibuja una secuencia continua de aristas como una sola línea."""
    if not aristas:
        return
    extremos = {}
    if guiones is not None:
        # Con extremos redondeados un trazo grueso cerraría sus propios huecos.
        extremos["line_cap"] = "butt"
    folium.PolyLine(
        gm.edges_coordinates(grafo, list(aristas)),
        color=color,
        weight=peso,
        opacity=opacidad,
        dash_array=guiones,
        tooltip=tooltip,
        **extremos,
    ).add_to(contenedor)


# --------------------------------------------------------------------------- #
# Sentido de circulación y símbolos sobre las calles
# --------------------------------------------------------------------------- #
SEPARACION_FLECHAS_M = 220.0
MAXIMO_FLECHAS = 45


def rumbo(origen: tuple[float, float], destino: tuple[float, float]) -> float:
    """Rumbo en grados (0 = norte, 90 = este) entre dos puntos cercanos."""
    d_lat = destino[0] - origen[0]
    d_lon = (destino[1] - origen[1]) * math.cos(math.radians(origen[0]))
    return math.degrees(math.atan2(d_lon, d_lat)) % 360.0


def posiciones_de_flechas(
    puntos: Sequence[tuple[float, float]], distancias_m: Sequence[float]
) -> list[tuple[float, float, float]]:
    """Ubicación y rumbo de las flechas a las distancias pedidas de una línea.

    Args:
        puntos: Vértices (lat, lon) en el sentido de recorrido.
        distancias_m: Distancias desde el inicio, en orden creciente.

    Returns:
        Lista de (lat, lon, rumbo). Las distancias que exceden la línea se
        ignoran.
    """
    resultado: list[tuple[float, float, float]] = []
    pendientes = list(distancias_m)
    recorrido = 0.0
    for inicio, fin in zip(puntos, puntos[1:]):
        largo = haversine_meters(inicio[0], inicio[1], fin[0], fin[1])
        if largo <= 0:
            continue
        while pendientes and pendientes[0] <= recorrido + largo:
            t = (pendientes.pop(0) - recorrido) / largo
            resultado.append(
                (
                    inicio[0] + (fin[0] - inicio[0]) * t,
                    inicio[1] + (fin[1] - inicio[1]) * t,
                    rumbo(inicio, fin),
                )
            )
        recorrido += largo
    return resultado


def _largo(puntos: Sequence[tuple[float, float]]) -> float:
    return sum(
        haversine_meters(a[0], a[1], b[0], b[1]) for a, b in zip(puntos, puntos[1:])
    )


def _marca(contenedor, posicion: tuple[float, float], contenido: str, lado: int) -> None:
    """Símbolo decorativo sobre el mapa que **no intercepta los clics**."""
    folium.Marker(
        posicion,
        interactive=False,
        keyboard=False,
        icon=folium.DivIcon(
            icon_size=(lado, lado),
            icon_anchor=(lado // 2, lado // 2),
            html=contenido,
        ),
    ).add_to(contenedor)


def _flecha(contenedor, lat: float, lon: float, grados: float, color: str) -> None:
    _marca(
        contenedor,
        (lat, lon),
        f'<svg width="16" height="16" viewBox="0 0 16 16" '
        f'style="transform:rotate({grados:.0f}deg);">'
        f'<path d="M8 1 L14 13 L8 10 L2 13 Z" fill="{color}" stroke="#fff" '
        'stroke-width="1.5"/></svg>',
        16,
    )


def dibujar_sentido(
    contenedor, grafo: nx.Graph, aristas: Sequence[EdgeRef], color: str
) -> None:
    """Flechas espaciadas a lo largo de un recorrido, en el sentido de marcha."""
    if not aristas:
        return
    puntos = gm.edges_coordinates(grafo, list(aristas))
    largo = _largo(puntos)
    separacion = max(SEPARACION_FLECHAS_M, largo / MAXIMO_FLECHAS)
    cantidad = max(1, int(largo // separacion))
    distancias = [largo * (i + 0.5) / cantidad for i in range(cantidad)]
    for lat, lon, grados in posiciones_de_flechas(puntos, distancias):
        _flecha(contenedor, lat, lon, grados, color)


def flecha_en_calle(
    contenedor, grafo: nx.Graph, arista: EdgeRef, color: str, fraccion: float = 0.3
) -> None:
    """Una flecha sobre una calle.

    Se ubica antes de la mitad para que, en una calle de doble mano, las
    flechas de los dos sentidos no se superpongan.
    """
    puntos = gm.edge_coordinates(grafo, arista)
    for lat, lon, grados in posiciones_de_flechas(puntos, [_largo(puntos) * fraccion]):
        _flecha(contenedor, lat, lon, grados, color)


def simbolo_bloqueo(contenedor, grafo: nx.Graph, arista: EdgeRef) -> None:
    """Señal de «prohibido pasar» en la mitad de una calle cortada."""
    puntos = gm.edge_coordinates(grafo, arista)
    for lat, lon, _ in posiciones_de_flechas(puntos, [_largo(puntos) * 0.5]):
        _marca(contenedor, (lat, lon), _html_bloqueo(18), 18)


def _html_bloqueo(lado: int) -> str:
    return (
        f'<div style="width:{lado}px;height:{lado}px;border-radius:50%;'
        f"background:{COLOR_BLOQUEO};border:1px solid #fff;box-sizing:border-box;"
        'position:relative;display:inline-block;vertical-align:middle;">'
        f'<div style="position:absolute;left:3px;right:3px;top:{lado // 2 - 3}px;'
        'height:4px;background:#fff;"></div></div>'
    )


def dibujar_calles(
    contenedor,
    grafo: nx.Graph,
    aristas: Iterable[EdgeRef],
    color: str,
    peso: int = 7,
    opacidad: float = 0.9,
    tooltip_por_arista: bool = True,
) -> None:
    """Dibuja cada arista por separado (calles sueltas, como los cortes)."""
    for arista in aristas:
        folium.PolyLine(
            gm.edge_coordinates(grafo, arista),
            color=color,
            weight=peso,
            opacity=opacidad,
            tooltip=gm.edge_label(grafo, arista) if tooltip_por_arista else None,
        ).add_to(contenedor)


# --------------------------------------------------------------------------- #
# Marcadores
# --------------------------------------------------------------------------- #
# Símbolo según el estado de la entrega (valores de DeliveryStatus).
SIMBOLOS_ENTREGA = {"entregada": "✓", "inalcanzable": "✕"}
def _html_almacen(lado: int, borde: int) -> str:
    """Almacén blanco sobre un cuadrado azul oscuro, dibujado en SVG."""
    dibujo = round(lado * 0.72)
    return (
        f'<div style="width:{lado}px;height:{lado}px;border-radius:4px;'
        f"background:{COLOR_DEPOSITO};border:{borde}px solid #fff;"
        "box-sizing:border-box;display:inline-flex;align-items:center;"
        "justify-content:center;vertical-align:middle;"
        'box-shadow:0 0 2px rgba(0,0,0,.6);">'
        f'<svg width="{dibujo}" height="{dibujo}" viewBox="0 0 24 24">'
        # Nave con techo a dos aguas.
        '<path fill="#fff" d="M12 2l11 6v14H1V8z"/>'
        # Portón de carga y sus listones.
        f'<path fill="{COLOR_DEPOSITO}" d="M5 11h14v11H5z"/>'
        '<path stroke="#fff" stroke-width="1.6" d="M5 14.5h14M5 18h14"/>'
        "</svg></div>"
    )


def marcador_deposito(contenedor, grafo: nx.Graph, nodo: NodeId) -> None:
    """Depósito: almacén sobre un cuadrado oscuro, distinto de toda entrega."""
    folium.Marker(
        gm.node_coordinates(grafo, nodo),
        tooltip=f"Depósito · {html.escape(gm.node_label(grafo, nodo))}",
        icon=folium.DivIcon(
            icon_size=(30, 30),
            icon_anchor=(15, 15),
            html=_html_almacen(30, 2),
        ),
        z_index_offset=500,
    ).add_to(contenedor)


def marcador_entrega(
    contenedor,
    grafo: nx.Graph,
    nodo: NodeId,
    letra: str,
    color: str,
    orden: Optional[int] = None,
    estado_texto: str = "",
) -> None:
    """Entrega: círculo con su **letra** (identidad) y, si hay, su orden.

    La letra no cambia nunca; el número pequeño es la posición en el orden de
    visita del recorrido vigente. Una entrega hecha o inalcanzable lleva
    además un símbolo, para no distinguirla solo por el color.
    """
    etiqueta = html.escape(gm.node_label(grafo, nodo))
    tooltip = f"Entrega {letra} · {etiqueta}"
    if orden is not None:
        tooltip += f" · {orden}.ª parada"
    if estado_texto:
        tooltip += f" · {estado_texto}"
    insignia = ""
    if orden is not None:
        insignia = (
            '<div style="position:absolute;top:-7px;right:-9px;background:#fff;'
            f"color:{COLOR_DEPOSITO};border:1px solid {COLOR_DEPOSITO};"
            "border-radius:7px;min-width:14px;height:14px;line-height:12px;"
            f'font:bold 9px sans-serif;text-align:center;padding:0 2px;">{orden}</div>'
        )
    simbolo = SIMBOLOS_ENTREGA.get(estado_texto)
    if simbolo is not None:
        insignia += (
            '<div style="position:absolute;bottom:-7px;right:-9px;background:#fff;'
            f"color:{color};border:1px solid {color};border-radius:50%;width:14px;"
            "height:14px;line-height:13px;font:bold 11px sans-serif;"
            f'text-align:center;">{simbolo}</div>'
        )
    folium.Marker(
        gm.node_coordinates(grafo, nodo),
        tooltip=tooltip,
        icon=folium.DivIcon(
            icon_size=(26, 26),
            icon_anchor=(13, 13),
            html=(
                f'<div style="position:relative;background:{color};color:#fff;'
                "border-radius:50%;width:24px;height:24px;line-height:24px;"
                "text-align:center;font:bold 12px sans-serif;border:2px solid #fff;"
                f'box-shadow:0 0 2px rgba(0,0,0,.6);">{letra}{insignia}</div>'
            ),
        ),
        z_index_offset=400,
    ).add_to(contenedor)


def _html_camion(lado: int, borde: int) -> str:
    """Camión blanco sobre un círculo naranja, dibujado en SVG (sin archivos)."""
    dibujo = round(lado * 0.72)
    return (
        f'<div style="width:{lado}px;height:{lado}px;border-radius:50%;'
        f"background:{COLOR_VEHICULO};border:{borde}px solid #fff;"
        "box-sizing:border-box;display:inline-flex;align-items:center;"
        "justify-content:center;vertical-align:middle;"
        'box-shadow:0 0 3px rgba(0,0,0,.7);">'
        f'<svg width="{dibujo}" height="{dibujo}" viewBox="0 0 24 24">'
        # Caja de carga y cabina.
        '<path fill="#fff" d="M1 5h13v11H1zM15 8h4.5l3.5 4.5V16h-8z"/>'
        # Ventanilla.
        f'<path fill="{COLOR_VEHICULO}" d="M16.5 9.5h2.3l2.2 3h-4.5z"/>'
        # Ruedas.
        f'<g fill="#fff" stroke="{COLOR_VEHICULO}" stroke-width="1.4">'
        '<circle cx="6" cy="17" r="2.8"/><circle cx="18" cy="17" r="2.8"/></g>'
        "</svg></div>"
    )


def marcador_vehiculo(contenedor, grafo: nx.Graph, nodo: NodeId) -> None:
    """Vehículo: camión sobre fondo naranja, siempre por encima del resto."""
    folium.Marker(
        gm.node_coordinates(grafo, nodo),
        tooltip=f"Vehículo · {html.escape(gm.node_label(grafo, nodo))}",
        icon=folium.DivIcon(
            icon_size=(34, 34),
            icon_anchor=(17, 17),
            html=_html_camion(34, 2),
        ),
        z_index_offset=1000,
    ).add_to(contenedor)


def marcador_punto(
    contenedor, grafo: nx.Graph, nodo: NodeId, texto: str, color: str
) -> None:
    """Marcador de origen o destino del comparador."""
    folium.Marker(
        gm.node_coordinates(grafo, nodo),
        tooltip=f"{texto} · {html.escape(gm.node_label(grafo, nodo))}",
        icon=folium.DivIcon(
            icon_size=(26, 26),
            icon_anchor=(13, 13),
            html=(
                f'<div style="background:{color};color:#fff;border-radius:50%;'
                "width:24px;height:24px;line-height:24px;text-align:center;"
                "font:bold 12px sans-serif;border:2px solid #fff;"
                f'box-shadow:0 0 2px rgba(0,0,0,.6);">{texto[0]}</div>'
            ),
        ),
        z_index_offset=500,
    ).add_to(contenedor)


# --------------------------------------------------------------------------- #
# Leyenda
# --------------------------------------------------------------------------- #
def _muestra(tipo: str, color: str) -> str:
    """Pequeña muestra gráfica para la leyenda.

    Además de las formas básicas admite ``marca:<símbolo>`` (círculo con un
    símbolo), ``patron:<guiones>`` (línea con ese patrón), ``bloqueo``,
    ``camion``, ``almacen`` y ``flecha``.
    """
    if tipo.startswith("marca:"):
        return (
            f'<span style="display:inline-block;width:15px;height:15px;'
            f"border-radius:50%;background:{color};color:#fff;line-height:15px;"
            "text-align:center;font:bold 10px sans-serif;vertical-align:middle;"
            f'">{html.escape(tipo[6:])}</span>'
        )
    if tipo.startswith("patron:"):
        return (
            '<svg width="30" height="6" style="vertical-align:middle;">'
            f'<line x1="0" y1="3" x2="30" y2="3" stroke="{color}" stroke-width="4" '
            f'stroke-dasharray="{html.escape(tipo[7:])}"/></svg>'
        )
    if tipo == "bloqueo":
        return _html_bloqueo(14)
    if tipo == "flecha":
        return (
            f'<span style="color:{color};font-weight:bold;'
            'vertical-align:middle;">➤</span>'
        )
    if tipo == "linea":
        return (
            f'<span style="display:inline-block;width:22px;height:0;'
            f'border-top:4px solid {color};vertical-align:middle;"></span>'
        )
    if tipo == "guiones":
        return (
            f'<span style="display:inline-block;width:22px;height:0;'
            f'border-top:3px dashed {color};vertical-align:middle;"></span>'
        )
    if tipo == "almacen":
        return _html_almacen(20, 1)
    if tipo == "camion":
        return _html_camion(20, 1)
    return (
        f'<span style="display:inline-block;width:12px;height:12px;border-radius:50%;'
        f'background:{color};vertical-align:middle;"></span>'
    )


def leyenda(elementos: Sequence[tuple[str, str, str]]) -> None:
    """Leyenda compacta bajo el mapa. Cada elemento es (tipo, color, texto)."""
    partes = [
        f'<span style="margin-right:16px;white-space:nowrap;">'
        f"{_muestra(tipo, color)}&nbsp;{html.escape(texto)}</span>"
        for tipo, color, texto in elementos
    ]
    st.markdown(
        '<div style="font-size:0.9rem;line-height:2;">'
        + "".join(partes)
        + "</div>",
        unsafe_allow_html=True,
    )


LEYENDA_LIMITE = ("guiones", COLOR_LIMITE, "Límite de la zona")
LEYENDA_DEPOSITO = ("almacen", COLOR_DEPOSITO, "Depósito")
LEYENDA_PENDIENTE = ("punto", COLOR_PENDIENTE, "Entrega pendiente")
LEYENDA_COMPLETADA = ("marca:✓", COLOR_COMPLETADA, "Entrega completada")
LEYENDA_INALCANZABLE = ("marca:✕", COLOR_INALCANZABLE, "Entrega inalcanzable")
LEYENDA_VEHICULO = ("camion", COLOR_VEHICULO, "Vehículo")
LEYENDA_ORIGINAL = ("guiones", COLOR_ORIGINAL, "Recorrido original")
LEYENDA_RECORRIDO_PENDIENTE = ("linea", COLOR_RECORRIDO_PENDIENTE, "Recorrido pendiente")
LEYENDA_RECORRIDO_REALIZADO = ("linea", COLOR_RECORRIDO_REALIZADO, "Recorrido realizado")
LEYENDA_BLOQUEO = ("bloqueo", COLOR_BLOQUEO, "Calle cortada")
LEYENDA_CANDIDATO = ("patron:6 4", COLOR_CANDIDATO, "Calle seleccionada (sin cortar)")
LEYENDA_SENTIDO = ("flecha", COLOR_RECORRIDO_PENDIENTE, "Sentido de marcha")
