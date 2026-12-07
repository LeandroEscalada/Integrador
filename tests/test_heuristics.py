"""Pruebas de las funciones heurísticas."""

from __future__ import annotations

import math

import networkx as nx
import pytest

from algoritmos.heuristics import (
    EARTH_RADIUS_METERS,
    euclidean_distance,
    haversine_distance,
    haversine_meters,
    is_consistent,
    null_heuristic,
    table_heuristic,
)
from tests.conftest import TABLA_HEURISTICA_EJEMPLO


# --------------------------------------------------------------------------- #
# Heurística nula
# --------------------------------------------------------------------------- #
def test_heuristica_nula_siempre_devuelve_cero(grafo_ejemplo):
    for nodo in grafo_ejemplo.nodes:
        assert null_heuristic(grafo_ejemplo, nodo, "M") == 0.0


def test_heuristica_nula_es_consistente(grafo_ejemplo):
    assert is_consistent(grafo_ejemplo, null_heuristic, "M")


# --------------------------------------------------------------------------- #
# Distancia euclidiana
# --------------------------------------------------------------------------- #
def test_euclidiana_triangulo_3_4_5():
    grafo = nx.DiGraph()
    grafo.add_node("P", x=0, y=0)
    grafo.add_node("Q", x=3, y=4)
    assert euclidean_distance(grafo, "P", "Q") == pytest.approx(5.0)


def test_euclidiana_es_cero_y_simetrica(grafo_cartesiano):
    assert euclidean_distance(grafo_cartesiano, "A", "A") == 0.0
    assert euclidean_distance(grafo_cartesiano, "A", "C") == pytest.approx(
        euclidean_distance(grafo_cartesiano, "C", "A")
    )


def test_euclidiana_exige_coordenadas(grafo_ejemplo):
    with pytest.raises(ValueError, match="coordenadas"):
        euclidean_distance(grafo_ejemplo, "S", "M")


def test_euclidiana_es_admisible_en_el_grafo_cartesiano(grafo_cartesiano):
    """Nunca sobrestima: los pesos son las distancias en línea recta."""
    assert is_consistent(grafo_cartesiano, euclidean_distance, "C")
    assert euclidean_distance(grafo_cartesiano, "A", "C") == pytest.approx(8.0)


# --------------------------------------------------------------------------- #
# Distancia de Haversine
# --------------------------------------------------------------------------- #
def test_haversine_mismo_punto_es_cero():
    assert haversine_meters(-34.6, -58.4, -34.6, -58.4) == pytest.approx(0.0)


def test_haversine_un_grado_de_latitud():
    """Un grado de latitud equivale a ~111 km en cualquier meridiano."""
    esperado = math.pi * EARTH_RADIUS_METERS / 180
    assert haversine_meters(0.0, 0.0, 1.0, 0.0) == pytest.approx(esperado, rel=1e-9)
    assert haversine_meters(45.0, 10.0, 46.0, 10.0) == pytest.approx(esperado, rel=1e-9)


def test_haversine_un_grado_de_longitud_depende_de_la_latitud():
    """Por eso no pueden restarse grados como si fueran metros."""
    en_ecuador = haversine_meters(0.0, 0.0, 0.0, 1.0)
    en_latitud_60 = haversine_meters(60.0, 0.0, 60.0, 1.0)
    assert en_ecuador > en_latitud_60
    # cos(60°) = 0.5: el grado de longitud mide la mitad.
    assert en_latitud_60 == pytest.approx(en_ecuador * 0.5, rel=1e-3)


def test_haversine_es_simetrica():
    ida = haversine_meters(-34.6037, -58.3816, -34.6090, -58.3700)
    vuelta = haversine_meters(-34.6090, -58.3700, -34.6037, -58.3816)
    assert ida == pytest.approx(vuelta)


def test_haversine_distance_lee_x_como_longitud(grafo_geografico):
    """x = longitud, y = latitud, igual que en OSMnx."""
    n1 = grafo_geografico.nodes["N1"]
    n3 = grafo_geografico.nodes["N3"]
    esperado = haversine_meters(n1["y"], n1["x"], n3["y"], n3["x"])
    assert haversine_distance(grafo_geografico, "N1", "N3") == pytest.approx(esperado)


def test_haversine_es_admisible_sobre_pesos_viales(grafo_geografico):
    """La línea recta nunca supera la longitud real del tramo."""
    assert is_consistent(grafo_geografico, haversine_distance, "N3")
    for origen, destino, datos in grafo_geografico.edges(data=True):
        recta = haversine_distance(grafo_geografico, origen, destino)
        assert recta <= datos["length"] + 1e-9


def test_euclidiana_sobre_grados_no_es_valida(grafo_geografico):
    """Restar grados como si fueran metros produce una heurística inútil.

    La distancia euclidiana entre coordenadas geográficas da valores del orden
    de 0.01 (grados), muy por debajo de los metros reales: deja de informar.
    """
    estimacion_en_grados = euclidean_distance(grafo_geografico, "N1", "N3")
    estimacion_real = haversine_distance(grafo_geografico, "N1", "N3")
    assert estimacion_en_grados < 1.0
    assert estimacion_real > 1000.0


# --------------------------------------------------------------------------- #
# Heurística tabulada
# --------------------------------------------------------------------------- #
def test_tabla_heuristica_devuelve_los_valores_cargados(grafo_ejemplo):
    heuristica = table_heuristic(TABLA_HEURISTICA_EJEMPLO)
    for nodo, valor in TABLA_HEURISTICA_EJEMPLO.items():
        assert heuristica(grafo_ejemplo, nodo, "M") == float(valor)


def test_tabla_heuristica_falla_ante_nodo_desconocido(grafo_ejemplo):
    heuristica = table_heuristic({"S": 700})
    with pytest.raises(ValueError, match="tabla heurística"):
        heuristica(grafo_ejemplo, "A", "M")


def test_tabla_del_ejemplo_es_admisible_y_consistente(grafo_ejemplo):
    heuristica = table_heuristic(TABLA_HEURISTICA_EJEMPLO)
    assert is_consistent(grafo_ejemplo, heuristica, "M")
    # Admisibilidad: h(n) nunca supera el costo real de n hasta M.
    costos_reales = {"S": 900, "A": 600, "B": 500, "C": 600, "D": 300, "M": 0}
    for nodo, real in costos_reales.items():
        assert heuristica(grafo_ejemplo, nodo, "M") <= real


def test_is_consistent_detecta_una_heuristica_inconsistente(grafo_ejemplo):
    # h(D) = 1000 sobrestima enormemente el tramo D -> M (300 m).
    inconsistente = table_heuristic(
        {"S": 700, "A": 500, "B": 400, "C": 500, "D": 1000, "M": 0}
    )
    assert not is_consistent(grafo_ejemplo, inconsistente, "M")


def test_is_consistent_exige_h_cero_en_el_objetivo(grafo_ejemplo):
    con_objetivo_no_nulo = table_heuristic(
        {"S": 700, "A": 500, "B": 400, "C": 500, "D": 300, "M": 50}
    )
    assert not is_consistent(grafo_ejemplo, con_objetivo_no_nulo, "M")


# --------------------------------------------------------------------------- #
# Heurística escalada (corrección de admisibilidad)
# --------------------------------------------------------------------------- #
def test_escalar_por_uno_devuelve_la_misma_heuristica():
    from algoritmos.heuristics import haversine_distance, scaled_heuristic

    assert scaled_heuristic(haversine_distance, 1.0) is haversine_distance


@pytest.mark.parametrize("factor", [0.0, -0.5, 1.5])
def test_un_factor_fuera_de_rango_es_un_error(factor):
    from algoritmos.heuristics import haversine_distance, scaled_heuristic

    with pytest.raises(ValueError):
        scaled_heuristic(haversine_distance, factor)


def test_escalar_recupera_la_admisibilidad_y_la_optimalidad():
    """Una arista más corta que la línea recta engaña a Haversine sin escalar."""
    from algoritmos.astar import astar
    from algoritmos.dijkstra import dijkstra
    from algoritmos.heuristics import (
        haversine_distance,
        haversine_meters,
        is_consistent,
        scaled_heuristic,
    )

    grafo = nx.MultiDiGraph()
    coordenadas = {"S": (0.0, 0.0), "A": (0.0, 0.01), "M": (0.0, 0.02), "B": (0.005, 0.01)}
    for nodo, (lat, lon) in coordenadas.items():
        grafo.add_node(nodo, x=lon, y=lat)

    def recta(a, b):
        (la1, lo1), (la2, lo2) = coordenadas[a], coordenadas[b]
        return haversine_meters(la1, lo1, la2, lo2)

    # S -> A tiene un length de la mitad de la línea recta (dato defectuoso).
    grafo.add_edge("S", "A", key=0, length=recta("S", "A") * 0.5)
    grafo.add_edge("A", "M", key=0, length=recta("A", "M"))
    grafo.add_edge("S", "B", key=0, length=recta("S", "B"))
    grafo.add_edge("B", "M", key=0, length=recta("B", "M"))

    assert not is_consistent(grafo, haversine_distance, "M")
    corregida = scaled_heuristic(haversine_distance, 0.5)
    assert is_consistent(grafo, corregida, "M")
    assert astar(grafo, "S", "M", corregida).distancia_metros == pytest.approx(
        dijkstra(grafo, "S", "M").distancia_metros
    )
