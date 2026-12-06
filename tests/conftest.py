"""Grafos de prueba pequeños, controlados y reproducibles.

Ninguna prueba requiere conexión a Internet ni descarga de mapas: todos los
grafos se construyen a mano para poder calcular los resultados esperados de
forma manual.
"""

from __future__ import annotations

import math

import networkx as nx
import pytest

from algoritmos import ALGORITHMS
from algoritmos.heuristics import haversine_meters, table_heuristic

# --------------------------------------------------------------------------- #
# Grafo de ejemplo de la cátedra
# --------------------------------------------------------------------------- #
# Aristas del grafo dirigido de ejemplo (origen, destino, metros).
ARISTAS_EJEMPLO: list[tuple[str, str, float]] = [
    ("S", "A", 300),
    ("S", "B", 500),
    ("A", "C", 400),
    ("A", "B", 100),
    ("B", "D", 200),
    ("C", "M", 600),
    ("D", "M", 300),
]

# Camino óptimo esperado entre S y M, calculado manualmente: 900 metros.
CAMINO_OPTIMO_EJEMPLO = ["S", "A", "B", "D", "M"]
DISTANCIA_OPTIMA_EJEMPLO = 900.0

# Tabla heurística admisible y consistente para el grafo de ejemplo.
TABLA_HEURISTICA_EJEMPLO: dict[str, float] = {
    "S": 700,
    "A": 500,
    "B": 400,
    "C": 500,
    "D": 300,
    "M": 0,
}


@pytest.fixture
def grafo_ejemplo() -> nx.DiGraph:
    """Grafo dirigido y ponderado del ejemplo S, A, B, C, D, M."""
    grafo = nx.DiGraph()
    for origen, destino, metros in ARISTAS_EJEMPLO:
        grafo.add_edge(origen, destino, length=metros)
    return grafo


@pytest.fixture
def heuristica_ejemplo():
    """Heurística tabulada admisible y consistente del grafo de ejemplo."""
    return table_heuristic(TABLA_HEURISTICA_EJEMPLO)


# --------------------------------------------------------------------------- #
# Casos particulares
# --------------------------------------------------------------------------- #
@pytest.fixture
def grafo_sin_camino() -> nx.DiGraph:
    """Dos componentes aisladas: no hay camino de 'X' a 'Z'."""
    grafo = nx.DiGraph()
    grafo.add_edge("X", "Y", length=100)
    grafo.add_edge("Z", "W", length=100)
    return grafo


@pytest.fixture
def grafo_una_via() -> nx.DiGraph:
    """Calle de sentido único: existe A -> B pero no B -> A."""
    grafo = nx.DiGraph()
    grafo.add_edge("A", "B", length=150)
    grafo.add_edge("B", "C", length=150)
    return grafo


@pytest.fixture
def grafo_con_ciclos() -> nx.DiGraph:
    """Grafo con un ciclo A -> B -> C -> A y una salida hacia D."""
    grafo = nx.DiGraph()
    grafo.add_edge("A", "B", length=100)
    grafo.add_edge("B", "C", length=100)
    grafo.add_edge("C", "A", length=100)
    grafo.add_edge("C", "D", length=100)
    return grafo


@pytest.fixture
def grafo_aristas_paralelas() -> nx.MultiDiGraph:
    """MultiDiGraph con dos tramos paralelos 1 -> 2 de distinta longitud."""
    grafo = nx.MultiDiGraph()
    grafo.add_edge(1, 2, key=0, length=500)  # tramo largo
    grafo.add_edge(1, 2, key=1, length=200)  # tramo corto (el que debe usarse)
    grafo.add_edge(2, 3, key=0, length=100)
    grafo.add_edge(1, 3, key=0, length=900)  # alternativa directa más costosa
    return grafo


@pytest.fixture
def grafo_ids_no_consecutivos() -> nx.DiGraph:
    """Identificadores de nodo arbitrarios, como los de OpenStreetMap."""
    grafo = nx.DiGraph()
    grafo.add_edge(982374651, 17, length=250)
    grafo.add_edge(17, "deposito", length=250)
    grafo.add_edge(982374651, "deposito", length=700)
    return grafo


@pytest.fixture
def grafo_empates() -> nx.DiGraph:
    """Dos caminos de costo idéntico entre 'I' y 'F' (empate de f(n))."""
    grafo = nx.DiGraph()
    grafo.add_edge("I", "P1", length=100)
    grafo.add_edge("P1", "F", length=100)
    grafo.add_edge("I", "P2", length=100)
    grafo.add_edge("P2", "F", length=100)
    return grafo


# --------------------------------------------------------------------------- #
# Grafos con coordenadas
# --------------------------------------------------------------------------- #
@pytest.fixture
def grafo_cartesiano() -> nx.DiGraph:
    """Grafo con coordenadas cartesianas y pesos euclidianos exactos.

    Disposición (x, y):  A(0,0) - B(4,0) - C(8,0) y D(4,3).
    Caminos: A-B-C = 8 (óptimo) y A-D-C = 10.
    Como los pesos son exactamente las distancias en línea recta, la
    heurística euclidiana es admisible y consistente.
    """
    grafo = nx.DiGraph()
    coordenadas = {"A": (0, 0), "B": (4, 0), "C": (8, 0), "D": (4, 3)}
    for nodo, (x, y) in coordenadas.items():
        grafo.add_node(nodo, x=x, y=y)
    for origen, destino in [("A", "B"), ("B", "C"), ("A", "D"), ("D", "C")]:
        x1, y1 = coordenadas[origen]
        x2, y2 = coordenadas[destino]
        grafo.add_edge(origen, destino, length=math.hypot(x2 - x1, y2 - y1))
    return grafo


@pytest.fixture
def grafo_geografico() -> nx.MultiDiGraph:
    """Grafo geográfico con atributos x (longitud) e y (latitud).

    Los pesos son la distancia en línea recta multiplicada por 1.3, que
    simula el recorrido real de una calle. Al ser siempre mayores que la
    distancia de Haversine, esa heurística resulta admisible.
    """
    grafo = nx.MultiDiGraph()
    coordenadas = {
        "N1": (-58.3816, -34.6037),
        "N2": (-58.3700, -34.6090),
        "N3": (-58.3600, -34.6150),
    }
    for nodo, (lon, lat) in coordenadas.items():
        grafo.add_node(nodo, x=lon, y=lat)
    for origen, destino in [("N1", "N2"), ("N2", "N3"), ("N1", "N3")]:
        lon1, lat1 = coordenadas[origen]
        lon2, lat2 = coordenadas[destino]
        recta = haversine_meters(lat1, lon1, lat2, lon2)
        grafo.add_edge(origen, destino, key=0, length=recta * 1.3)
    return grafo


# --------------------------------------------------------------------------- #
# Grafos con pesos inválidos
# --------------------------------------------------------------------------- #
@pytest.fixture
def grafo_peso_negativo() -> nx.DiGraph:
    grafo = nx.DiGraph()
    grafo.add_edge("A", "B", length=-100)
    grafo.add_edge("B", "C", length=100)
    return grafo


@pytest.fixture
def grafo_peso_infinito() -> nx.DiGraph:
    grafo = nx.DiGraph()
    grafo.add_edge("A", "B", length=math.inf)
    grafo.add_edge("B", "C", length=100)
    return grafo


@pytest.fixture
def grafo_peso_nan() -> nx.DiGraph:
    grafo = nx.DiGraph()
    grafo.add_edge("A", "B", length=math.nan)
    return grafo


@pytest.fixture
def grafo_sin_peso() -> nx.DiGraph:
    """Arista sin el atributo 'length'."""
    grafo = nx.DiGraph()
    grafo.add_edge("A", "B")
    return grafo


@pytest.fixture
def grafo_peso_no_numerico() -> nx.DiGraph:
    grafo = nx.DiGraph()
    grafo.add_edge("A", "B", length="300")
    return grafo


# --------------------------------------------------------------------------- #
# Parametrización común
# --------------------------------------------------------------------------- #
@pytest.fixture(params=list(ALGORITHMS.items()), ids=list(ALGORITHMS))
def algoritmo(request) -> tuple[str, object]:
    """Parametriza una prueba sobre los cinco algoritmos: (nombre, función)."""
    return request.param
