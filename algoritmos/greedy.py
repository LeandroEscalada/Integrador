"""Búsqueda voraz (greedy best-first search) - informada.

Expande el nodo que *parece* más cercano al objetivo según la heurística.

Función de evaluación:

    f(n) = h(n)

El costo acumulado g(n) NO interviene como criterio de expansión: si se
incluyera, el algoritmo dejaría de ser voraz y pasaría a comportarse como A*.
Por eso la búsqueda voraz es rápida pero no garantiza la solución óptima.
"""

from __future__ import annotations

import heapq
import itertools
from typing import Optional

import networkx as nx

from algoritmos.common import (
    Heuristic,
    PredecessorEntry,
    build_found_result,
    build_not_found_result,
    start_timer,
    successors,
    validate_nodes,
)
from algoritmos.heuristics import null_heuristic
from models.search_result import NodeId, SearchResult

ALGORITHM_NAME = "Voraz"


def greedy(
    graph: nx.Graph,
    origen: NodeId,
    destino: NodeId,
    heuristic: Optional[Heuristic] = None,
) -> SearchResult:
    """Ejecuta la búsqueda voraz entre dos nodos.

    Args:
        graph: Grafo (DiGraph o MultiDiGraph) con pesos en ``length``.
        origen: Nodo inicial.
        destino: Nodo objetivo.
        heuristic: Función h(grafo, nodo, objetivo). Si se omite se utiliza la
            heurística nula, caso en el que el algoritmo pierde toda su
            información y degenera en un recorrido arbitrario del grafo.

    Returns:
        El :class:`SearchResult` correspondiente. El camino puede ser
        subóptimo.

    Raises:
        ValueError: Si los nodos no existen o alguna arista recorrida tiene un
            peso inválido.
    """
    validate_nodes(graph, origen, destino)
    mensaje = ""
    if heuristic is None:
        heuristic = null_heuristic
        mensaje = "Ejecutado con heurística nula: la búsqueda voraz pierde su guía."
    inicio_ns = start_timer()

    predecesores: dict[NodeId, PredecessorEntry] = {origen: None}
    visitados: set[NodeId] = set()
    # Cada nodo se encola una sola vez (al ser descubierto), porque el valor
    # h(n) no cambia durante la búsqueda: no hay entradas obsoletas posibles.
    descubiertos: set[NodeId] = {origen}
    orden_expansion: list[NodeId] = []

    contador = itertools.count()
    frontera: list[tuple[float, int, NodeId]] = [
        (heuristic(graph, origen, destino), next(contador), origen)
    ]

    while frontera:
        _, _, nodo = heapq.heappop(frontera)
        if nodo in visitados:
            continue
        visitados.add(nodo)

        if nodo == destino:
            return build_found_result(
                ALGORITHM_NAME,
                predecesores,
                origen,
                destino,
                orden_expansion,
                inicio_ns,
                mensaje,
            )

        orden_expansion.append(nodo)
        for sucesor in successors(graph, nodo):
            if sucesor.nodo not in descubiertos:
                descubiertos.add(sucesor.nodo)
                # El predecesor se fija en el primer descubrimiento: no se
                # revisa si existe un camino más económico, porque g(n) no es
                # el criterio de este algoritmo.
                predecesores[sucesor.nodo] = (nodo, sucesor.clave, sucesor.peso)
                heapq.heappush(
                    frontera,
                    (heuristic(graph, sucesor.nodo, destino), next(contador), sucesor.nodo),
                )

    return build_not_found_result(
        ALGORITHM_NAME, orden_expansion, inicio_ns, origen, destino, predecesores
    )
