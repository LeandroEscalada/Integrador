"""Pruebas de la medición y comparación de algoritmos."""

from __future__ import annotations

import pandas as pd
import pytest

from algoritmos import ALGORITHMS
from algoritmos.heuristics import haversine_distance
from core.metrics import (
    DEFAULT_REPETITIONS,
    REFERENCE_ALGORITHM,
    benchmark,
    measure_algorithm,
    to_dataframe,
)


# --------------------------------------------------------------------------- #
# measure_algorithm
# --------------------------------------------------------------------------- #
def test_measure_algorithm_devuelve_un_tiempo_por_repeticion(
    grafo_ejemplo, heuristica_ejemplo
):
    resultado, tiempos = measure_algorithm(
        grafo_ejemplo, "S", "M", "A*", heuristica_ejemplo, repeticiones=4
    )

    assert resultado.algoritmo == "A*"
    assert len(tiempos) == 4
    assert all(tiempo >= 0 for tiempo in tiempos)


def test_measure_algorithm_admite_cero_calentamientos(grafo_ejemplo):
    _, tiempos = measure_algorithm(
        grafo_ejemplo, "S", "M", "BFS", repeticiones=2, calentamientos=0
    )
    assert len(tiempos) == 2


def test_measure_algorithm_rechaza_parametros_invalidos(grafo_ejemplo):
    with pytest.raises(ValueError, match="desconocido"):
        measure_algorithm(grafo_ejemplo, "S", "M", "Inexistente")
    with pytest.raises(ValueError, match="repetición"):
        measure_algorithm(grafo_ejemplo, "S", "M", "BFS", repeticiones=0)
    with pytest.raises(ValueError, match="calentamiento"):
        measure_algorithm(grafo_ejemplo, "S", "M", "BFS", calentamientos=-1)


def test_measure_algorithm_no_pasa_heuristica_a_los_no_informados(grafo_ejemplo):
    """Una heurística que falla al invocarse delata quién la usa."""

    def heuristica_explosiva(graph, nodo, objetivo):
        raise AssertionError("un algoritmo no informado no debe usar h(n)")

    for nombre in ("BFS", "DFS", "Dijkstra"):
        resultado, _ = measure_algorithm(
            grafo_ejemplo, "S", "M", nombre, heuristica_explosiva, repeticiones=1
        )
        assert resultado.encontrado


# --------------------------------------------------------------------------- #
# benchmark
# --------------------------------------------------------------------------- #
def test_benchmark_incluye_los_cinco_algoritmos(grafo_ejemplo, heuristica_ejemplo):
    comparacion = benchmark(grafo_ejemplo, "S", "M", heuristica_ejemplo, repeticiones=3)

    assert [fila.algoritmo for fila in comparacion] == list(ALGORITHMS)
    assert all(fila.repeticiones == 3 for fila in comparacion)


def test_benchmark_mediana_entre_minimo_y_maximo(grafo_ejemplo, heuristica_ejemplo):
    comparacion = benchmark(grafo_ejemplo, "S", "M", heuristica_ejemplo, repeticiones=5)

    for fila in comparacion:
        assert fila.tiempo_ms_min <= fila.tiempo_ms_mediana <= fila.tiempo_ms_max


def test_benchmark_marca_como_optimos_a_dijkstra_y_astar(
    grafo_ejemplo, heuristica_ejemplo
):
    comparacion = {
        fila.algoritmo: fila
        for fila in benchmark(grafo_ejemplo, "S", "M", heuristica_ejemplo, repeticiones=2)
    }

    assert comparacion[REFERENCE_ALGORITHM].distancia_metros == pytest.approx(900.0)
    assert comparacion["Dijkstra"].exceso_sobre_optimo_pct == 0.0
    assert comparacion["A*"].exceso_sobre_optimo_pct == 0.0
    assert comparacion["A*"].es_optimo is True


def test_benchmark_cuantifica_el_exceso_de_los_suboptimos(
    grafo_ejemplo, heuristica_ejemplo
):
    comparacion = {
        fila.algoritmo: fila
        for fila in benchmark(grafo_ejemplo, "S", "M", heuristica_ejemplo, repeticiones=2)
    }

    # Voraz recorre 1000 m contra los 900 m óptimos: 11.11 % de exceso.
    assert comparacion["Voraz"].exceso_sobre_optimo_pct == pytest.approx(100 / 9)
    assert comparacion["Voraz"].es_optimo is False
    # BFS recorre 1300 m: 44.44 % de exceso.
    assert comparacion["BFS"].exceso_sobre_optimo_pct == pytest.approx(400 / 9)


def test_benchmark_conserva_camino_y_orden_de_expansion(
    grafo_ejemplo, heuristica_ejemplo
):
    comparacion = {
        fila.algoritmo: fila
        for fila in benchmark(grafo_ejemplo, "S", "M", heuristica_ejemplo, repeticiones=1)
    }

    assert comparacion["A*"].camino == ["S", "A", "B", "D", "M"]
    assert comparacion["A*"].saltos == 4
    assert comparacion["A*"].orden_expansion == ["S", "A", "B", "D"]


def test_benchmark_sin_camino(grafo_sin_camino):
    comparacion = benchmark(grafo_sin_camino, "X", "Z", repeticiones=2)

    for fila in comparacion:
        assert fila.encontrado is False
        assert fila.distancia_metros is None
        # Sin camino no hay referencia: el exceso no está definido.
        assert fila.exceso_sobre_optimo_pct is None
        assert fila.es_optimo is False
        assert fila.camino == []
        assert fila.mensaje


def test_benchmark_origen_igual_a_destino(grafo_ejemplo, heuristica_ejemplo):
    """Con un óptimo de 0 metros el porcentaje no está definido."""
    comparacion = benchmark(grafo_ejemplo, "S", "S", heuristica_ejemplo, repeticiones=1)

    for fila in comparacion:
        assert fila.encontrado is True
        assert fila.distancia_metros == 0.0
        assert fila.saltos == 0
        assert fila.nodos_expandidos == 0
        assert fila.exceso_sobre_optimo_pct is None


def test_benchmark_sobre_grafo_geografico(grafo_geografico):
    comparacion = {
        fila.algoritmo: fila
        for fila in benchmark(
            grafo_geografico, "N1", "N3", haversine_distance, repeticiones=2
        )
    }

    assert comparacion["A*"].exceso_sobre_optimo_pct == 0.0
    assert comparacion["A*"].distancia_metros == pytest.approx(
        comparacion["Dijkstra"].distancia_metros
    )


def test_benchmark_usa_los_valores_por_defecto(grafo_ejemplo, heuristica_ejemplo):
    comparacion = benchmark(grafo_ejemplo, "S", "M", heuristica_ejemplo)
    assert all(fila.repeticiones == DEFAULT_REPETITIONS for fila in comparacion)


# --------------------------------------------------------------------------- #
# to_dataframe
# --------------------------------------------------------------------------- #
def test_to_dataframe_una_fila_por_algoritmo(grafo_ejemplo, heuristica_ejemplo):
    comparacion = benchmark(grafo_ejemplo, "S", "M", heuristica_ejemplo, repeticiones=2)
    tabla = to_dataframe(comparacion)

    assert isinstance(tabla, pd.DataFrame)
    assert len(tabla) == len(ALGORITHMS)
    assert list(tabla["Algoritmo"]) == list(ALGORITHMS)
    for columna in (
        "Distancia (m)",
        "Nodos expandidos",
        "Tiempo mediana (ms)",
        "Repeticiones",
    ):
        assert columna in tabla.columns


def test_to_dataframe_sin_camino_deja_la_distancia_vacia(grafo_sin_camino):
    tabla = to_dataframe(benchmark(grafo_sin_camino, "X", "Z", repeticiones=1))

    assert tabla["Distancia (m)"].isna().all()
    assert (tabla["Halló camino"] == "no").all()


# --------------------------------------------------------------------------- #
# Empates, tolerancia y aristas concretas
# --------------------------------------------------------------------------- #
def test_best_by_devuelve_todos_los_empatados(grafo_empates):
    from core.metrics import benchmark, best_by

    comparacion = benchmark(grafo_empates, "I", "F", repeticiones=1)
    distancias = {fila.algoritmo: fila.distancia_metros for fila in comparacion}
    assert set(distancias.values()) == {200.0}
    assert best_by(comparacion, "distancia_metros") == list(distancias)
    assert best_by(comparacion, "distancia_metros", mayor=True) == list(distancias)


def test_best_by_ignora_los_algoritmos_sin_camino(grafo_sin_camino):
    from core.metrics import benchmark, best_by

    comparacion = benchmark(grafo_sin_camino, "X", "Z", repeticiones=1)
    assert best_by(comparacion, "distancia_metros") == []


def test_es_optimo_tolera_el_redondeo_de_punto_flotante():
    from core.metrics import AlgorithmBenchmark

    fila = AlgorithmBenchmark(
        algoritmo="A*", encontrado=True, distancia_metros=100.0 + 1e-9, saltos=1,
        nodos_expandidos=1, tiempo_ms_mediana=0.0, tiempo_ms_min=0.0,
        tiempo_ms_max=0.0, repeticiones=1, distancia_optima_metros=100.0,
    )
    assert fila.es_optimo is True


def test_el_benchmark_conserva_las_aristas_elegidas(grafo_aristas_paralelas):
    from core.metrics import benchmark

    comparacion = {f.algoritmo: f for f in benchmark(grafo_aristas_paralelas, 1, 3, repeticiones=1)}
    # Dijkstra usa la paralela corta (clave 1) entre 1 y 2.
    assert comparacion["Dijkstra"].aristas == [(1, 2, 1), (2, 3, 0)]
