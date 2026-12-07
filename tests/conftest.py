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
# Grafos de reparto (Módulo 1)
# --------------------------------------------------------------------------- #
# Cadena de intersecciones sobre una recta, con el depósito en el medio:
#
#   B --- F1 --- D --- A --- F2 --- F3 --- F4 --- C
#  -200  -100     0   +100  +200   +300   +400  +500
#
# Cada tramo mide 100 m y se recorre en los dos sentidos. Las coordenadas son
# cartesianas (y = 0), de modo que la distancia euclidiana coincide exactamente
# con la distancia por la cadena: la heurística resulta admisible y exacta.
#
# Está construido para que la heurística del vecino más cercano **falle**:
# desde el depósito lo más cerca es A (100 m), pero conviene arrancar por B.
POSICIONES_REPARTO: dict[str, int] = {
    "B": -200,
    "F1": -100,
    "D": 0,
    "A": 100,
    "F2": 200,
    "F3": 300,
    "F4": 400,
    "C": 500,
}

# Resultados calculados a mano para depósito D y entregas A, B, C.
# Vecino más cercano: A (100) -> B (300) -> C (700) = 1100 m; con regreso 1600.
# Óptimo real:        B (200) -> A (300) -> C (400) =  900 m; con regreso 1400.
REPARTO_VECINO_CERCANO = ["A", "B", "C"]
REPARTO_DISTANCIA_VECINO = 1100.0
REPARTO_DISTANCIA_VECINO_CON_REGRESO = 1600.0
REPARTO_DISTANCIA_OPTIMA = 900.0
REPARTO_DISTANCIA_OPTIMA_CON_REGRESO = 1400.0


@pytest.fixture
def grafo_reparto() -> nx.MultiDiGraph:
    """Cadena bidireccional con coordenadas cartesianas, para planificar."""
    grafo = nx.MultiDiGraph()
    orden = sorted(POSICIONES_REPARTO, key=lambda nodo: POSICIONES_REPARTO[nodo])
    for nodo in orden:
        grafo.add_node(nodo, x=float(POSICIONES_REPARTO[nodo]), y=0.0)
    for anterior, siguiente in zip(orden, orden[1:]):
        distancia = float(
            POSICIONES_REPARTO[siguiente] - POSICIONES_REPARTO[anterior]
        )
        grafo.add_edge(anterior, siguiente, key=0, length=distancia)
        grafo.add_edge(siguiente, anterior, key=0, length=distancia)
    return grafo


@pytest.fixture
def grafo_reparto_una_via() -> nx.MultiDiGraph:
    """Ciclo de mano única: la matriz de distancias es asimétrica.

    D -> P1 -> P2 -> P3 -> D, cada tramo de 100 m. Ir de D a P3 cuesta 300 m,
    pero volver de P3 a D cuesta 100 m: es el caso que vuelve insuficiente la
    distancia en línea recta para decidir el orden de las visitas.
    """
    grafo = nx.MultiDiGraph()
    ciclo = ["D", "P1", "P2", "P3"]
    for indice, nodo in enumerate(ciclo):
        angulo = 2 * math.pi * indice / len(ciclo)
        grafo.add_node(nodo, x=math.cos(angulo) * 50, y=math.sin(angulo) * 50)
    for nodo, siguiente in zip(ciclo, ciclo[1:] + ciclo[:1]):
        grafo.add_edge(nodo, siguiente, key=0, length=100.0)
    return grafo


@pytest.fixture
def grafo_reparto_con_isla() -> nx.MultiDiGraph:
    """Cadena de reparto más un nodo aislado, inalcanzable por definición."""
    grafo = nx.MultiDiGraph()
    for nodo, posicion in [("D", 0), ("A", 100)]:
        grafo.add_node(nodo, x=float(posicion), y=0.0)
    grafo.add_edge("D", "A", key=0, length=100.0)
    grafo.add_edge("A", "D", key=0, length=100.0)
    grafo.add_node("ISLA", x=9000.0, y=0.0)
    return grafo


# --------------------------------------------------------------------------- #
# Parametrización común
# --------------------------------------------------------------------------- #
@pytest.fixture(params=list(ALGORITHMS.items()), ids=list(ALGORITHMS))
def algoritmo(request) -> tuple[str, object]:
    """Parametriza una prueba sobre los cinco algoritmos: (nombre, función)."""
    return request.param
