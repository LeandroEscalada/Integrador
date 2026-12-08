"""BFS - Búsqueda en amplitud (no informada).

Explora el grafo por niveles de profundidad crecientes utilizando una cola
FIFO. No utiliza los pesos de las aristas como criterio de expansión: por eso
encuentra el camino con la **menor cantidad de conexiones**, que no es
necesariamente el de menor distancia. La distancia real del camino hallado se
calcula igualmente, para poder comparar BFS con los demás algoritmos.
"""

from __future__ import annotations

from collections import deque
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

ALGORITHM_NAME = "BFS"


def bfs(
    graph: nx.Graph,
    origen: NodeId,
    destino: NodeId,
    heuristic: Optional[Heuristic] = None,
) -> SearchResult:
    """Ejecuta una búsqueda en amplitud entre dos nodos.

    Args:
        graph: Grafo (DiGraph o MultiDiGraph) con pesos en ``length``.
        origen: Nodo inicial.
        destino: Nodo objetivo.
        heuristic: Ignorado. Se acepta solo para mantener la interfaz común de
            los cinco algoritmos; BFS es una búsqueda no informada.

    Returns:
        El :class:`SearchResult` correspondiente.

    Raises:
        ValueError: Si los nodos no existen o alguna arista recorrida tiene un
            peso inválido.
    """
    validate_nodes(graph, origen, destino)
    inicio_ns = start_timer()

    # Cola FIFO: el primero en entrar es el primero en expandirse, lo que
    # garantiza recorrer el grafo por niveles de profundidad.
    frontera: deque[NodeId] = deque([origen])
    # Un nodo se marca como descubierto al ser encolado (no al expandirse),
    # para no encolarlo dos veces.
    descubiertos: set[NodeId] = {origen}
    predecesores: dict[NodeId, PredecessorEntry] = {origen: None}
    orden_expansion: list[NodeId] = []

    while frontera:
        nodo = frontera.popleft()

        # Prueba de objetivo al extraer de la frontera. Es el mismo criterio
        # en los cinco algoritmos, de modo que la métrica de nodos expandidos
        # sea comparable entre ellos.
        if nodo == destino:
            return build_found_result(
                ALGORITHM_NAME, predecesores, origen, destino, orden_expansion, inicio_ns
            )

        # Expansión efectiva: se examinan los sucesores del nodo.
        orden_expansion.append(nodo)
        for sucesor in successors(graph, nodo):
            if sucesor.nodo not in descubiertos:
                descubiertos.add(sucesor.nodo)
                predecesores[sucesor.nodo] = (nodo, sucesor.clave, sucesor.peso)
                frontera.append(sucesor.nodo)

    return build_not_found_result(
        ALGORITHM_NAME, orden_expansion, inicio_ns, origen, destino, predecesores
    )
