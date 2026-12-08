"""Pruebas del árbol de búsqueda y de su dibujo."""

from __future__ import annotations

import pytest

from core.metrics import benchmark
from core.search_tree import build_search_tree
from views import search_trees


def _por_nodo(arbol):
    return {nodo.nodo: nodo for nodo in arbol.nodos}


def test_el_arbol_del_resultado_contiene_el_camino(grafo_ejemplo, heuristica_ejemplo, algoritmo):
    nombre, buscar = algoritmo
    resultado = buscar(grafo_ejemplo, "S", "M", heuristica_ejemplo)

    assert "S" not in resultado.arbol, "el origen es la raíz y no tiene padre"
    for padre, hijo in zip(resultado.camino, resultado.camino[1:]):
        assert resultado.arbol[hijo] == (padre, grafo_ejemplo[padre][hijo]["length"])
    assert set(resultado.orden_expansion) <= {"S", *resultado.arbol}


def test_sin_camino_el_arbol_conserva_lo_explorado(grafo_sin_camino, algoritmo):
    _, buscar = algoritmo
    resultado = buscar(grafo_sin_camino, "X", "Z", None)

    assert not resultado.encontrado
    assert set(resultado.orden_expansion) == {"X", *resultado.arbol}


def test_profundidad_y_costo_acumulado(grafo_ejemplo, heuristica_ejemplo, algoritmo):
    _, buscar = algoritmo
    resultado = buscar(grafo_ejemplo, "S", "M", heuristica_ejemplo)
    arbol = build_search_tree("S", resultado.arbol, resultado.orden_expansion)
    nodos = _por_nodo(arbol)

    assert nodos["M"].profundidad == resultado.cantidad_aristas
    assert nodos["M"].g == pytest.approx(resultado.distancia_metros)
    assert nodos["S"].padre is None and nodos["S"].g == 0
    assert nodos["S"].orden == 1
    assert nodos["M"].orden is None, "el destino se reconoce sin expandirlo"
    assert arbol.generados == len(resultado.arbol) + 1
    assert arbol.expandidos == resultado.nodos_expandidos


def test_los_padres_se_listan_antes_que_sus_hijos():
    arbol = {"B": ("A", 1.0), "C": ("A", 1.0), "D": ("B", 2.0), "E": ("B", 2.0)}
    armado = build_search_tree("A", arbol, ["A", "B", "C"])
    vistos = set()
    for nodo in armado.nodos:
        assert nodo.padre is None or nodo.padre in vistos
        vistos.add(nodo.nodo)


def test_las_hojas_no_se_superponen_y_el_padre_queda_centrado():
    arbol = {"B": ("A", 1.0), "C": ("A", 1.0), "D": ("B", 2.0), "E": ("B", 2.0)}
    nodos = _por_nodo(build_search_tree("A", arbol, ["A", "B"]))

    assert [nodos[n].x for n in ("D", "E", "C")] == [0.0, 1.0, 2.0]
    assert nodos["B"].x == 0.5
    assert nodos["A"].x == (nodos["B"].x + nodos["C"].x) / 2
    assert build_search_tree("A", arbol, ["A", "B"]).profundidad_maxima == 2


def test_la_vista_parcial_muestra_las_primeras_expansiones_y_sus_hijos():
    arbol = {"B": ("A", 1.0), "C": ("A", 1.0), "D": ("B", 1.0), "E": ("D", 1.0)}
    parcial = build_search_tree("A", arbol, ["A", "B", "C", "D"], limite=2)
    nodos = _por_nodo(parcial)

    assert set(nodos) == {"A", "B", "C", "D"}
    assert nodos["C"].orden is None, "todavía no se había expandido"
    # Las cifras del resumen siguen siendo las del árbol completo.
    assert parcial.generados == 5
    assert parcial.expandidos == 4
    assert parcial.profundidad_maxima == 3


def test_un_arbol_muy_profundo_no_agota_la_recursion():
    arbol = {i: (i - 1, 1.0) for i in range(1, 5001)}
    armado = build_search_tree(0, arbol, list(range(5000)))

    assert armado.profundidad_maxima == 5000
    assert armado.nodos[-1].g == 5000


def test_la_comparacion_entrega_un_arbol_por_algoritmo(grafo_ejemplo, heuristica_ejemplo):
    comparacion = benchmark(grafo_ejemplo, "S", "M", heuristic=heuristica_ejemplo, repeticiones=1)

    assert len(comparacion) == 5
    assert all(fila.arbol for fila in comparacion)


def test_el_dibujo_resalta_el_camino_solucion(grafo_ejemplo, heuristica_ejemplo):
    fila = benchmark(grafo_ejemplo, "S", "M", heuristic=heuristica_ejemplo, repeticiones=1)[-1]
    arbol = build_search_tree("S", fila.arbol, fila.orden_expansion)
    textos = {nodo.nodo: str(nodo.nodo) for nodo in arbol.nodos}

    figura = search_trees.figura_arbol(arbol, fila.algoritmo, "#9467bd", fila.camino, "M", textos)
    trazas = {traza.name: traza for traza in figura.data}

    # Tres coordenadas por rama: padre, hijo y separador.
    assert len(trazas["Camino solución"].x) == 3 * fila.saltos
    assert trazas["Origen"].hovertext == ("S",)
    assert trazas["Destino"].hovertext == ("M",)


def test_el_detalle_muestra_f_solo_en_a_estrella():
    nodo = _por_nodo(build_search_tree("A", {"B": ("A", 100.0)}, ["A"]))["B"]

    a_estrella = search_trees.detalle_nodo(nodo, "A*", "Calle", "Z", 50.0)
    voraz = search_trees.detalle_nodo(nodo, "Voraz", "Calle", "Z", 50.0)
    bfs = search_trees.detalle_nodo(nodo, "BFS", "Calle", "Z", None)

    assert "f(n) = 150 m" in a_estrella
    assert "h(n) = 50 m" in voraz and "f(n)" not in voraz
    assert "h(n)" not in bfs and "Generado, sin expandir" in bfs
