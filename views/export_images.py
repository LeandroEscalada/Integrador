"""Exportación estática de árboles y recorridos para documentar comparaciones."""

from __future__ import annotations

import math
from io import BytesIO
from typing import Iterable, Mapping

import networkx as nx
from PIL import Image, ImageDraw, ImageFont

from core import graph_manager as gm
from core.metrics import AlgorithmBenchmark
from core.search_tree import build_search_tree
from models.search_result import EdgeRef, NodeId

ANCHO_MAPA = 1600
ALTO_MAPA = 1000
MARGEN_ARBOL = 70
MAX_ANCHO_ARBOL = 6000
MAX_ALTO_ARBOL = 4000

COLOR_RAMA = "#9aa0a6"
COLOR_ORIGEN = "#2e8540"
COLOR_DESTINO = "#c62828"


def _bytes_png(imagen: Image.Image) -> bytes:
    buffer = BytesIO()
    imagen.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def _fuentes() -> tuple[ImageFont.FreeTypeFont, ImageFont.FreeTypeFont]:
    return ImageFont.load_default(size=24), ImageFont.load_default(size=16)


def arbol_png(
    fila: AlgorithmBenchmark,
    grafo: nx.Graph,
    origen: NodeId,
    destino: NodeId,
    color: str,
) -> bytes:
    """Dibuja el árbol completo de un algoritmo en formato PNG."""
    arbol = build_search_tree(origen, fila.arbol, fila.orden_expansion)
    nodos = arbol.nodos
    min_x = min(nodo.x for nodo in nodos)
    max_x = max(nodo.x for nodo in nodos)
    max_profundidad = max(1, arbol.profundidad_maxima)
    ancho = max(
        1200,
        min(MAX_ANCHO_ARBOL, int((max_x - min_x + 1) * 36 + MARGEN_ARBOL * 2)),
    )
    alto = max(
        700,
        min(MAX_ALTO_ARBOL, int((max_profundidad + 1) * 82 + MARGEN_ARBOL * 2)),
    )
    imagen = Image.new("RGB", (ancho, alto), "white")
    dibujo = ImageDraw.Draw(imagen)
    fuente_titulo, fuente_nodo = _fuentes()
    dibujo.text(
        (MARGEN_ARBOL, 24),
        f"Árbol de búsqueda — {fila.algoritmo}",
        fill="#202124",
        font=fuente_titulo,
    )

    escala_x = (ancho - MARGEN_ARBOL * 2) / max(max_x - min_x, 1)
    escala_y = (alto - MARGEN_ARBOL * 2 - 60) / max_profundidad
    posiciones = {
        nodo.nodo: (
            round(MARGEN_ARBOL + (nodo.x - min_x) * escala_x),
            round(100 + nodo.profundidad * escala_y),
        )
        for nodo in nodos
    }
    camino = set(zip(fila.camino, fila.camino[1:]))
    for nodo in nodos:
        if nodo.padre is None:
            continue
        dibujo.line(
            (posiciones[nodo.padre], posiciones[nodo.nodo]),
            fill=color if (nodo.padre, nodo.nodo) in camino else COLOR_RAMA,
            width=5 if (nodo.padre, nodo.nodo) in camino else 2,
        )

    radio = 9 if len(nodos) <= 500 else 5
    etiquetar = len(nodos) <= 80
    for nodo in nodos:
        x, y = posiciones[nodo.nodo]
        caja = (x - radio, y - radio, x + radio, y + radio)
        if nodo.padre is None:
            dibujo.rectangle(caja, fill=COLOR_ORIGEN, outline="white", width=2)
        elif nodo.nodo == destino:
            dibujo.polygon(
                (
                    (x, y - radio - 2),
                    (x + radio + 2, y),
                    (x, y + radio + 2),
                    (x - radio - 2, y),
                ),
                fill=COLOR_DESTINO,
                outline="white",
            )
        else:
            relleno = color if nodo.orden is not None else "white"
            borde = color if nodo.orden is not None else COLOR_RAMA
            dibujo.ellipse(caja, fill=relleno, outline=borde, width=2)
        if etiquetar:
            nombre = gm.node_label(grafo, nodo.nodo)
            texto = (
                f"{nombre[:28]} · {nodo.orden}"
                if nodo.orden is not None
                else nombre[:28]
            )
            dibujo.text(
                (x + radio + 5, y - 10),
                texto,
                fill="#202124",
                font=fuente_nodo,
            )

    y_leyenda = alto - 34
    dibujo.text(
        (MARGEN_ARBOL, y_leyenda), "Origen", fill=COLOR_ORIGEN, font=fuente_nodo
    )
    dibujo.text(
        (MARGEN_ARBOL + 150, y_leyenda),
        "Expandidos",
        fill=color,
        font=fuente_nodo,
    )
    dibujo.text(
        (MARGEN_ARBOL + 340, y_leyenda),
        "Generados sin expandir",
        fill=COLOR_RAMA,
        font=fuente_nodo,
    )
    dibujo.text(
        (MARGEN_ARBOL + 650, y_leyenda),
        "Destino",
        fill=COLOR_DESTINO,
        font=fuente_nodo,
    )
    dibujo.text(
        (MARGEN_ARBOL + 800, y_leyenda),
        f"{arbol.generados} nodos · profundidad máxima {arbol.profundidad_maxima}",
        fill="#5f6368",
        font=fuente_nodo,
    )
    return _bytes_png(imagen)


def _referencias_aristas(grafo: nx.Graph) -> Iterable[EdgeRef]:
    if grafo.is_multigraph():
        return grafo.edges(keys=True)
    return ((origen, destino, None) for origen, destino in grafo.edges)


def _proyeccion_mapa(
    puntos: list[tuple[float, float]],
) -> tuple[float, float, float, float, float, float]:
    latitudes = [lat for lat, _ in puntos]
    lat_media = sum(latitudes) / len(latitudes)
    factor_lon = max(abs(math.cos(math.radians(lat_media))), 1e-6)
    x_valores = [lon * factor_lon for _, lon in puntos]
    y_valores = latitudes
    min_x, max_x = min(x_valores), max(x_valores)
    min_y, max_y = min(y_valores), max(y_valores)
    span_x = max(max_x - min_x, 1e-6)
    span_y = max(max_y - min_y, 1e-6)
    margen_superior = 105
    margen_inferior = 85
    escala = min(
        (ANCHO_MAPA - 100) / span_x,
        (ALTO_MAPA - margen_superior - margen_inferior) / span_y,
    )
    ancho_real = span_x * escala
    alto_real = span_y * escala
    offset_x = (ANCHO_MAPA - ancho_real) / 2
    offset_y = margen_superior + (
        ALTO_MAPA - margen_superior - margen_inferior - alto_real
    ) / 2
    return factor_lon, min_x, max_y, escala, offset_x, offset_y


def _pixel_mapa(
    punto: tuple[float, float],
    proyeccion: tuple[float, float, float, float, float, float],
) -> tuple[int, int]:
    factor_lon, min_x, max_y, escala, offset_x, offset_y = proyeccion
    lat, lon = punto
    return (
        round(offset_x + (lon * factor_lon - min_x) * escala),
        round(offset_y + (max_y - lat) * escala),
    )


def mapas_png(
    comparacion: list[AlgorithmBenchmark],
    grafo: nx.Graph,
    origen: NodeId,
    destino: NodeId,
    colores: Mapping[str, str],
) -> dict[str, bytes]:
    """Genera un mapa PNG por algoritmo, compartiendo la base de calles."""
    nodos_con_coordenadas = {
        nodo
        for nodo, atributos in grafo.nodes(data=True)
        if "x" in atributos and "y" in atributos
    }
    puntos_nodos = [
        gm.node_coordinates(grafo, nodo) for nodo in nodos_con_coordenadas
    ]
    if not puntos_nodos:
        raise ValueError("La red no contiene coordenadas para exportar los mapas.")
    proyeccion = _proyeccion_mapa(puntos_nodos)
    base = Image.new("RGB", (ANCHO_MAPA, ALTO_MAPA), "#fbfcfe")
    dibujo_base = ImageDraw.Draw(base)
    for arista in _referencias_aristas(grafo):
        if (
            arista[0] not in nodos_con_coordenadas
            or arista[1] not in nodos_con_coordenadas
        ):
            continue
        puntos = gm.edge_coordinates(grafo, arista)
        if len(puntos) >= 2:
            dibujo_base.line(
                [_pixel_mapa(punto, proyeccion) for punto in puntos],
                fill="#d2d7de",
                width=2,
            )

    fuente_titulo, fuente_detalle = _fuentes()
    imagenes: dict[str, bytes] = {}
    for fila in comparacion:
        imagen = base.copy()
        dibujo = ImageDraw.Draw(imagen)
        titulo = f"Recorrido de {fila.algoritmo}"
        if fila.encontrado and fila.distancia_metros is not None:
            titulo += f" — {fila.distancia_metros:,.1f} m"
        else:
            titulo += " — sin camino"
        dibujo.text((50, 26), titulo, fill="#202124", font=fuente_titulo)

        if fila.encontrado and fila.aristas:
            puntos_ruta = gm.edges_coordinates(grafo, fila.aristas)
            dibujo.line(
                [_pixel_mapa(punto, proyeccion) for punto in puntos_ruta],
                fill=colores.get(fila.algoritmo, "#9467bd"),
                width=8,
            )

        for nodo, letra, color in (
            (origen, "O", "#2e8540"),
            (destino, "D", "#c62828"),
        ):
            x, y = _pixel_mapa(gm.node_coordinates(grafo, nodo), proyeccion)
            dibujo.ellipse(
                (x - 16, y - 16, x + 16, y + 16),
                fill=color,
                outline="white",
                width=3,
            )
            dibujo.text((x - 5, y - 9), letra, fill="white", font=fuente_detalle)

        leyenda_y = ALTO_MAPA - 50
        dibujo.line((55, leyenda_y + 9, 105, leyenda_y + 9), fill="#d2d7de", width=4)
        dibujo.text((115, leyenda_y), "Red vial", fill="#202124", font=fuente_detalle)
        dibujo.line(
            (260, leyenda_y + 9, 310, leyenda_y + 9),
            fill=colores.get(fila.algoritmo, "#9467bd"),
            width=8,
        )
        dibujo.text((320, leyenda_y), "Recorrido", fill="#202124", font=fuente_detalle)
        dibujo.text(
            (470, leyenda_y),
            "O: origen · D: destino",
            fill="#5f6368",
            font=fuente_detalle,
        )
        dibujo.text(
            (850, leyenda_y),
            "Datos de red: © OpenStreetMap contributors",
            fill="#5f6368",
            font=fuente_detalle,
        )
        imagenes[fila.algoritmo] = _bytes_png(imagen)
    return imagenes


def arboles_png(
    comparacion: list[AlgorithmBenchmark],
    grafo: nx.Graph,
    origen: NodeId,
    destino: NodeId,
    colores: Mapping[str, str],
) -> dict[str, bytes]:
    """Genera un PNG por árbol de búsqueda, incluyendo árboles sin solución."""
    imagenes = {}
    for fila in comparacion:
        imagenes[fila.algoritmo] = arbol_png(
            fila, grafo, origen, destino, colores.get(fila.algoritmo, "#888888")
        )
    return imagenes
