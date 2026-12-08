"""DFS - Búsqueda en profundidad (no informada).

Utiliza una pila LIFO, por lo que expande primero el nodo más profundo
descubierto. No garantiza el camino más corto ni el de menor costo; se incluye
para contrastar su comportamiento con el de los algoritmos informados.
"""

from __future__ import annotations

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

ALGORITHM_NAME = "DFS"


def dfs(
    graph: nx.Graph,
    origen: NodeId,
    destino: NodeId,
    heuristic: Optional[Heuristic] = None,
) -> SearchResult:
    """Ejecuta una búsqueda en profundidad entre dos nodos.

    Args:
        graph: Grafo (DiGraph o MultiDiGraph) con pesos en ``length``.
        origen: Nodo inicial.
        destino: Nodo objetivo.
        heuristic: Ignorado; DFS es una búsqueda no informada.

    Returns:
        El :class:`SearchResult` correspondiente.

    Raises:
        ValueError: Si los nodos no existen o alguna arista recorrida tiene un
            peso inválido.
    """
    validate_nodes(graph, origen, destino)
    inicio_ns = start_timer()

    pila: list[NodeId] = [origen]
    # El conjunto de visitados es lo que evita los ciclos: un nodo ya
    # expandido no vuelve a expandirse nunca.
    visitados: set[NodeId] = set()
    predecesores: dict[NodeId, PredecessorEntry] = {origen: None}
    orden_expansion: list[NodeId] = []

    while pila:
        nodo = pila.pop()

        # Entrada obsoleta: el nodo ya fue expandido por otra rama. No cuenta
        # como expansión.
        if nodo in visitados:
            continue
        visitados.add(nodo)

        if nodo == destino:
            return build_found_result(
                ALGORITHM_NAME, predecesores, origen, destino, orden_expansion, inicio_ns
            )

        orden_expansion.append(nodo)
        # Se apilan en orden inverso para que el primer sucesor según el orden
        # del grafo quede en la cima y sea el primero en expandirse. Esto hace
        # el recorrido reproducible.
        for sucesor in reversed(successors(graph, nodo)):
            if sucesor.nodo not in visitados:
                # El predecesor se registra al apilar; como un nodo se expande
                # una sola vez, la cadena de predecesores siempre conduce al
                # origen sin ciclos.
                predecesores[sucesor.nodo] = (nodo, sucesor.clave, sucesor.peso)
                pila.append(sucesor.nodo)

    return build_not_found_result(
        ALGORITHM_NAME, orden_expansion, inicio_ns, origen, destino, predecesores
    )
