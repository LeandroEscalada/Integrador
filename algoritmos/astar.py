"""A* - Búsqueda informada óptima. Algoritmo principal del proyecto.

Función de evaluación:

    f(n) = g(n) + h(n)

donde:
    g(n): costo real acumulado desde el origen hasta n.
    h(n): costo estimado desde n hasta el destino (heurística).
    f(n): costo total estimado del mejor camino que pasa por n.

A* expande siempre el nodo de menor f(n). Combina lo mejor de Dijkstra
(considera el costo ya recorrido) y de la búsqueda voraz (considera la
distancia que resta). Si h(n) es admisible, el camino devuelto es óptimo; si
además es consistente, ningún nodo necesita reabrirse.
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
from algoritmos.heuristics import null_heuristic
from models.search_result import NodeId, SearchResult

ALGORITHM_NAME = "A*"


def astar(
    graph: nx.Graph,
    origen: NodeId,
    destino: NodeId,
    heuristic: Optional[Heuristic] = None,
) -> SearchResult:
    """Ejecuta A* entre dos nodos.

    Args:
        graph: Grafo (DiGraph o MultiDiGraph) con pesos en ``length``.
        origen: Nodo inicial.
        destino: Nodo objetivo.
        heuristic: Función h(grafo, nodo, objetivo). Si se omite se utiliza la
            heurística nula y A* se comporta como una búsqueda de costo
            uniforme (equivalente a Dijkstra).

    Returns:
        El :class:`SearchResult` correspondiente. Con una heurística admisible
        el camino es de costo mínimo.

    Raises:
        ValueError: Si los nodos no existen o alguna arista recorrida tiene un
            peso inválido.
    """
    validate_nodes(graph, origen, destino)
    mensaje = ""
    if heuristic is None:
        heuristic = null_heuristic
        mensaje = "Ejecutado con heurística nula: equivale a una búsqueda de costo uniforme."
    inicio_ns = start_timer()

    # g(origen) = 0: el costo de llegar al origen es nulo.
    g: dict[NodeId, float] = {origen: 0.0}
    predecesores: dict[NodeId, PredecessorEntry] = {origen: None}
    orden_expansion: list[NodeId] = []

    # Cola de prioridad ordenada por f(n). El contador desempata por orden de
    # inserción, de modo que el comportamiento es reproducible.
    contador = itertools.count()
    f_origen = 0.0 + heuristic(graph, origen, destino)
    frontera: list[tuple[float, int, float, NodeId]] = [
        (f_origen, next(contador), 0.0, origen)
    ]

    while frontera:
        _, _, costo, nodo = heapq.heappop(frontera)

        # Entrada obsoleta: después de encolarla se halló un camino más
        # económico hacia el mismo nodo. Se descarta y no cuenta como
        # expansión.
        if costo > g.get(nodo, math.inf):
            continue

        # Finalización correcta: el objetivo se acepta al ser extraído de la
        # frontera (no al ser generado), porque solo entonces se sabe que
        # ningún camino pendiente puede mejorar su f(n).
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
            # Se acumula el costo real de la arista recorrida.
            tentativo = costo + sucesor.peso
            if tentativo < g.get(sucesor.nodo, math.inf):
                # Camino mejor: se actualizan g(n) y el predecesor. No se usa
                # un conjunto de nodos cerrados, de modo que un nodo ya
                # expandido puede reabrirse si aparece un camino más
                # económico (necesario con heurísticas no consistentes).
                g[sucesor.nodo] = tentativo
                predecesores[sucesor.nodo] = (nodo, sucesor.clave, sucesor.peso)
                f_sucesor = tentativo + heuristic(graph, sucesor.nodo, destino)
                heapq.heappush(
                    frontera, (f_sucesor, next(contador), tentativo, sucesor.nodo)
                )

    return build_not_found_result(
        ALGORITHM_NAME, orden_expansion, inicio_ns, origen, destino, predecesores
    )
