"""Funciones heurísticas h(n) para A* y búsqueda voraz.

Una heurística estima el costo que resta desde un nodo hasta el objetivo.
Para que A* conserve la optimalidad la heurística debe ser **admisible**:
nunca sobreestimar el costo real restante, es decir h(n) <= h*(n). Si además
es **consistente** (h(u) <= w(u,v) + h(v) para toda arista y h(objetivo) = 0),
A* no necesita reabrir nodos ya expandidos.

Todas las funciones comparten la firma ``h(grafo, nodo, objetivo) -> float``
para poder pasarse como parámetro a los algoritmos.
"""

from __future__ import annotations

import math
from typing import Mapping

import networkx as nx

from algoritmos.common import WEIGHT_ATTRIBUTE, Heuristic
from models.search_result import NodeId

# Radio medio de la Tierra en metros (IUGG). Se usa en Haversine para que el
# resultado quede expresado en las mismas unidades que el atributo 'length'.
EARTH_RADIUS_METERS = 6_371_008.8


# --------------------------------------------------------------------------- #
# Heurística nula
# --------------------------------------------------------------------------- #
def null_heuristic(graph: nx.Graph, nodo: NodeId, objetivo: NodeId) -> float:
    """h(n) = 0 para todo nodo.

    Es trivialmente admisible y consistente. Con esta heurística A* degenera
    en una búsqueda de costo uniforme, es decir se comporta como Dijkstra:
    f(n) = g(n) + 0 = g(n). Se utiliza para verificar esa equivalencia.
    """
    return 0.0


# --------------------------------------------------------------------------- #
# Distancia euclidiana (coordenadas cartesianas)
# --------------------------------------------------------------------------- #
def euclidean_distance(graph: nx.Graph, nodo: NodeId, objetivo: NodeId) -> float:
    """Distancia euclidiana en línea recta entre dos nodos.

    Pensada para los grafos de prueba cuyas coordenadas ``x`` e ``y`` están
    expresadas en las mismas unidades que los pesos de las aristas. No debe
    usarse con latitud y longitud en grados: un grado de longitud no mide lo
    mismo que un grado de latitud (para eso existe :func:`haversine_distance`).
    """
    x1, y1 = _coordenadas(graph, nodo)
    x2, y2 = _coordenadas(graph, objetivo)
    return math.hypot(x2 - x1, y2 - y1)


# --------------------------------------------------------------------------- #
# Distancia de Haversine (coordenadas geográficas)
# --------------------------------------------------------------------------- #
def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distancia del círculo máximo entre dos coordenadas, en metros.

    Es la distancia "en línea recta" sobre la superficie terrestre. Como
    ninguna calle puede ser más corta que esa línea, la heurística resulta
    admisible frente a pesos que representan longitudes reales de tramos.
    """
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    delta_phi = phi2 - phi1
    delta_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(delta_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    )
    return 2 * EARTH_RADIUS_METERS * math.asin(math.sqrt(a))


def haversine_distance(graph: nx.Graph, nodo: NodeId, objetivo: NodeId) -> float:
    """Heurística geográfica para redes viales reales.

    Los nodos deben tener los atributos de OSMnx: ``x`` = longitud y
    ``y`` = latitud, ambos en grados decimales. El resultado está en metros,
    igual que el atributo ``length`` de las aristas.
    """
    lon1, lat1 = _coordenadas(graph, nodo)
    lon2, lat2 = _coordenadas(graph, objetivo)
    return haversine_meters(lat1, lon1, lat2, lon2)


def scaled_heuristic(base: Heuristic, factor: float) -> Heuristic:
    """Devuelve la heurística ``factor * base(n)``.

    Es la corrección que se aplica cuando la verificación de admisibilidad
    detecta aristas cuyo ``length`` es menor que la línea recta (datos de OSM
    con longitudes redondeadas o geometrías simplificadas). Si ``r`` es la
    peor relación ``length / línea recta`` del grafo, todo camino cuesta al
    menos ``r`` veces la suma de sus líneas rectas y, por la desigualdad
    triangular, al menos ``r * haversine(n, objetivo)``. Escalar por ``r``
    recupera entonces la admisibilidad (y también la consistencia), a costa
    de una heurística algo menos informada.

    Raises:
        ValueError: Si el factor no está en el intervalo (0, 1].
    """
    if not 0.0 < factor <= 1.0:
        raise ValueError(f"El factor de corrección debe estar en (0, 1]: {factor}.")
    if factor == 1.0:
        return base

    def heuristica(graph: nx.Graph, nodo: NodeId, objetivo: NodeId) -> float:
        return factor * base(graph, nodo, objetivo)

    return heuristica


# --------------------------------------------------------------------------- #
# Heurística tabulada
# --------------------------------------------------------------------------- #
def table_heuristic(tabla: Mapping[NodeId, float]) -> Heuristic:
    """Crea una heurística a partir de una tabla nodo -> valor estimado.

    Permite validar A* y la búsqueda voraz con valores calculados a mano,
    antes de incorporar coordenadas geográficas reales.

    Raises:
        ValueError: Durante la búsqueda, si un nodo consultado no está en la
            tabla (preferible a devolver 0 en silencio, que alteraría f(n)).
    """

    def heuristica(graph: nx.Graph, nodo: NodeId, objetivo: NodeId) -> float:
        if nodo not in tabla:
            raise ValueError(f"La tabla heurística no define h({nodo!r}).")
        return float(tabla[nodo])

    return heuristica


# --------------------------------------------------------------------------- #
# Verificación de admisibilidad / consistencia
# --------------------------------------------------------------------------- #
def is_consistent(graph: nx.Graph, heuristic: Heuristic, objetivo: NodeId) -> bool:
    """Verifica la consistencia (monotonía) de una heurística sobre el grafo.

    Comprueba h(objetivo) = 0 y h(u) <= w(u,v) + h(v) para toda arista.
    La consistencia implica admisibilidad, por lo que esta verificación local
    y barata alcanza para justificar la optimalidad de A*.
    """
    if heuristic(graph, objetivo, objetivo) != 0:
        return False
    aristas = (
        graph.edges(keys=True, data=True)
        if graph.is_multigraph()
        else graph.edges(data=True)
    )
    for arista in aristas:
        origen, destino, datos = arista[0], arista[1], arista[-1]
        peso = float(datos[WEIGHT_ATTRIBUTE])
        if heuristic(graph, origen, objetivo) > peso + heuristic(graph, destino, objetivo) + 1e-9:
            return False
    return True


# --------------------------------------------------------------------------- #
# Utilidades internas
# --------------------------------------------------------------------------- #
def _coordenadas(graph: nx.Graph, nodo: NodeId) -> tuple[float, float]:
    """Devuelve (x, y) de un nodo, validando que los atributos existan."""
    datos = graph.nodes[nodo]
    if "x" not in datos or "y" not in datos:
        raise ValueError(
            f"El nodo {nodo!r} no tiene coordenadas 'x' e 'y'; "
            "no se puede aplicar una heurística geométrica."
        )
    return float(datos["x"]), float(datos["y"])
