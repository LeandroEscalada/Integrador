"""Pruebas de la lógica de presentación del comparador.

Se verifican sin levantar Streamlit: la huella de los parámetros
experimentales, la lectura de resultados con **empates**, la exportación a
CSV y la oferta de tramos del plan para el modo «Tramo de la planificación».
"""

from __future__ import annotations

import io

import pandas as pd
import pytest

from algoritmos.heuristics import null_heuristic
from core import planner
from core.metrics import AlgorithmBenchmark, benchmark
from views import selection
from views.comparison import (
    LIBRE,
    TRAMO,
    conclusiones,
    exportar_csv,
    firma_comparacion,
    tramos_disponibles,
)


def fila(nombre, distancia, expandidos=10, saltos=3, optima=100.0, encontrado=True):
    """Resultado sintético de un algoritmo."""
    return AlgorithmBenchmark(
        algoritmo=nombre,
        encontrado=encontrado,
        distancia_metros=distancia if encontrado else None,
        saltos=saltos,
        nodos_expandidos=expandidos,
        tiempo_ms_mediana=1.0,
        tiempo_ms_min=1.0,
        tiempo_ms_max=1.0,
        repeticiones=5,
        exceso_sobre_optimo_pct=(
            None if not encontrado else (distancia - optima) / optima * 100
        ),
        distancia_optima_metros=optima,
    )


# --------------------------------------------------------------------------- #
# Huella de parámetros
# --------------------------------------------------------------------------- #
def test_la_firma_distingue_cada_parametro():
    base = firma_comparacion("zona", LIBRE, 1, 2, 5)
    assert base == firma_comparacion("zona", LIBRE, 1, 2, 5)
    for otra in (
        firma_comparacion("otra", LIBRE, 1, 2, 5),
        firma_comparacion("zona", TRAMO, 1, 2, 5),
        firma_comparacion("zona", LIBRE, 3, 2, 5),
        firma_comparacion("zona", LIBRE, 1, 3, 5),
        firma_comparacion("zona", LIBRE, 1, 2, 6),
    ):
        assert otra != base


# --------------------------------------------------------------------------- #
# Conclusiones con empates
# --------------------------------------------------------------------------- #
def test_los_empates_en_nodos_expandidos_nombran_a_todos():
    resultado = [
        fila("BFS", 120.0, expandidos=40),
        fila("Dijkstra", 100.0, expandidos=7),
        fila("A*", 100.0, expandidos=7),
    ]
    texto = "\n".join(conclusiones(resultado))
    assert "Menos nodos expandidos:** Dijkstra y A* (7" in texto


def test_el_optimo_se_atribuye_a_todos_los_que_lo_alcanzan():
    resultado = [fila("BFS", 120.0), fila("Dijkstra", 100.0), fila("A*", 100.0)]
    texto = "\n".join(conclusiones(resultado))
    assert "Costo óptimo alcanzado por:** Dijkstra y A*." in texto
    assert "Mayor distancia:** BFS (120 m, un 20,0 %" in texto


def test_si_todos_empatan_en_distancia_no_se_senala_a_ninguno():
    resultado = [fila(n, 100.0) for n in ("BFS", "DFS", "Dijkstra")]
    texto = "\n".join(conclusiones(resultado))
    assert "Mayor distancia" not in texto
    assert "misma distancia" in texto


def test_se_informan_los_algoritmos_sin_camino():
    resultado = [fila("BFS", 100.0), fila("DFS", None, encontrado=False)]
    assert any("Sin camino:** DFS" in linea for linea in conclusiones(resultado))


def test_sin_ningun_camino_hay_un_unico_mensaje():
    resultado = [fila("BFS", None, encontrado=False)]
    assert conclusiones(resultado) == [
        "Ningún algoritmo encontró un camino entre los puntos elegidos."
    ]


def test_los_empates_reales_del_grafo_de_empates(grafo_empates):
    """Dos caminos de igual costo: todos los que hallan 200 m son óptimos."""
    resultado = benchmark(grafo_empates, "I", "F", repeticiones=1)
    texto = "\n".join(conclusiones(resultado))
    assert "misma distancia" in texto
    assert "BFS, DFS, Dijkstra, Voraz y A*" in texto


# --------------------------------------------------------------------------- #
# CSV
# --------------------------------------------------------------------------- #
def test_el_csv_incluye_contexto_y_metricas():
    resultado = [fila("BFS", 120.5), fila("A*", 100.25)]
    datos = exportar_csv(resultado, {"Zona": "Obelisco", "Radio (m)": 1500})
    assert datos.startswith("﻿".encode("utf-8"))  # Excel reconoce UTF-8
    tabla = pd.read_csv(io.BytesIO(datos), sep=";", decimal=",", encoding="utf-8-sig")
    assert list(tabla.columns[:3]) == ["Zona", "Radio (m)", "Algoritmo"]
    assert list(tabla["Zona"]) == ["Obelisco", "Obelisco"]
    assert list(tabla["Distancia (m)"]) == [120.5, 100.25]
    assert "Nodos expandidos" in tabla.columns
    assert "Cómputo mediana (ms)" in tabla.columns


def test_el_csv_usa_coma_decimal():
    texto = exportar_csv([fila("A*", 100.25)], {}).decode("utf-8-sig")
    assert "100,25" in texto
    assert ";" in texto.splitlines()[0]


# --------------------------------------------------------------------------- #
# Modo tramo
# --------------------------------------------------------------------------- #
def test_sin_plan_no_hay_tramos():
    assert tramos_disponibles(None, {}) == []


def test_los_tramos_usan_las_letras_de_las_entregas(grafo_reparto):
    estado: dict = {}
    selection.definir_deposito(estado, "D")
    for nodo in ("A", "B", "C"):
        selection.agregar_entrega(estado, nodo)
    plan = planner.plan_route(
        grafo_reparto, "D", ["A", "B", "C"], heuristic=null_heuristic
    )
    opciones = tramos_disponibles(plan, estado)
    assert len(opciones) == plan.cantidad_tramos
    etiqueta, origen, destino = opciones[0]
    assert etiqueta.startswith("1. Depósito → Entrega A")
    assert (origen, destino) == ("D", "A")
    assert opciones[-1][0].startswith(f"{plan.cantidad_tramos}. Entrega C → Depósito")


def test_a_estrella_reproduce_la_distancia_del_tramo(grafo_reparto):
    """Coherencia entre módulos: misma red y heurística, misma distancia."""
    plan = planner.plan_route(
        grafo_reparto, "D", ["A", "B", "C"], heuristic=null_heuristic
    )
    for tramo in plan.tramos:
        resultado = benchmark(
            grafo_reparto, tramo.origen, tramo.destino,
            heuristic=null_heuristic, repeticiones=1,
        )
        astar = next(f for f in resultado if f.algoritmo == "A*")
        assert astar.distancia_metros == pytest.approx(tramo.distancia_metros)
