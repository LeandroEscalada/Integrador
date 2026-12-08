"""Dijkstra - Búsqueda de costo uniforme (no informada).

Expande siempre el nodo pendiente de menor costo acumulado utilizando una
cola de prioridad.

Función de evaluación:

    f(n) = g(n)

donde g(n) es el costo real acumulado desde el origen hasta n. Al no usar
información sobre el destino, Dijkstra es una búsqueda no informada, pero
garantiza el camino de costo mínimo cuando los pesos no son negativos.
"""

from __future__ import annotations

import heapq
import itertools
import math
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
from models.search_result import NodeId, SearchResult

ALGORITHM_NAME = "Dijkstra"


def dijkstra(
    graph: nx.Graph,
    origen: NodeId,
    destino: NodeId,
    heuristic: Optional[Heuristic] = None,
) -> SearchResult:
    """Ejecuta la búsqueda de costo uniforme entre dos nodos.

    Args:
        graph: Grafo (DiGraph o MultiDiGraph) con pesos en ``length``.
        origen: Nodo inicial.
        destino: Nodo objetivo.
        heuristic: Ignorado; Dijkstra no utiliza información del destino.

    Returns:
        El :class:`SearchResult` correspondiente, con el camino de costo
        mínimo si existe.

    Raises:
        ValueError: Si los nodos no existen o alguna arista recorrida tiene un
            peso inválido.
    """
    validate_nodes(graph, origen, destino)
    inicio_ns = start_timer()

    # g(n): mejor costo acumulado conocido desde el origen hasta n.
    g: dict[NodeId, float] = {origen: 0.0}
    predecesores: dict[NodeId, PredecessorEntry] = {origen: None}
    orden_expansion: list[NodeId] = []

    # El contador desempata las prioridades iguales por orden de inserción,
    # lo que hace la búsqueda reproducible y evita comparar identificadores de
    # nodos (que no siempre son comparables entre sí).
    contador = itertools.count()
    frontera: list[tuple[float, int, NodeId]] = [(0.0, next(contador), origen)]

    while frontera:
        costo, _, nodo = heapq.heappop(frontera)

        # Entrada obsoleta: se encontró un camino más económico hacia este
        # nodo después de haber encolado esta entrada. No cuenta como
        # expansión.
        if costo > g.get(nodo, math.inf):
            continue

        if nodo == destino:
            return build_found_result(
                ALGORITHM_NAME, predecesores, origen, destino, orden_expansion, inicio_ns
            )

        orden_expansion.append(nodo)
        for sucesor in successors(graph, nodo):
            # g(sucesor) tentativo = g(nodo) + peso de la arista.
            tentativo = costo + sucesor.peso
            if tentativo < g.get(sucesor.nodo, math.inf):
                # Camino más económico: se actualizan costo y predecesor.
                g[sucesor.nodo] = tentativo
                predecesores[sucesor.nodo] = (nodo, sucesor.clave, sucesor.peso)
                heapq.heappush(frontera, (tentativo, next(contador), sucesor.nodo))

    return build_not_found_result(
        ALGORITHM_NAME, orden_expansion, inicio_ns, origen, destino, predecesores
    )
