"""Árbol de búsqueda de un algoritmo, listo para dibujar.

Cada algoritmo deja en su resultado la relación ``hijo -> (padre, peso)``. Aquí
solo se la ordena: profundidad y costo g(n) de cada nodo, el momento en que fue
expandido y una posición horizontal para que las ramas no se crucen. No se
vuelve a buscar nada y no se usa NetworkX.

Los recorridos son iterativos porque un árbol de DFS puede tener cientos de
niveles, más de lo que conviene resolver con recursión.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Optional, Sequence

from models.search_result import NodeId


@dataclass(frozen=True)
class TreeNode:
    """Un nodo del árbol de búsqueda.

    Attributes:
        nodo: Identificador del nodo en la red vial.
        padre: Nodo desde el que se lo alcanzó (None en la raíz).
        profundidad: Cantidad de aristas desde la raíz.
        g: Costo acumulado desde la raíz por las ramas del árbol, en metros.
        orden: Número de expansión (1, 2, 3…); None si no llegó a expandirse.
        x: Posición horizontal en el dibujo.
    """

    nodo: NodeId
    padre: Optional[NodeId]
    profundidad: int
    g: float
    orden: Optional[int]
    x: float


@dataclass(frozen=True)
class SearchTree:
    """Árbol de búsqueda, completo o recortado a las primeras expansiones.

    Attributes:
        nodos: Nodos a dibujar; cada padre aparece antes que sus hijos.
        generados: Nodos del árbol completo, raíz incluida.
        expandidos: Expansiones del algoritmo.
        profundidad_maxima: Profundidad del árbol completo.
    """

    nodos: list[TreeNode]
    generados: int
    expandidos: int
    profundidad_maxima: int


def _hijos(
    arbol: Mapping[NodeId, tuple[NodeId, float]],
) -> dict[NodeId, list[NodeId]]:
    """Invierte la relación hijo -> padre, conservando el orden de generación."""
    hijos: dict[NodeId, list[NodeId]] = {}
    for hijo, (padre, _) in arbol.items():
        hijos.setdefault(padre, []).append(hijo)
    return hijos


def _profundidad_maxima(origen: NodeId, hijos: Mapping[NodeId, list[NodeId]]) -> int:
    """Nivel más hondo del árbol."""
    maxima = 0
    pendientes = [(origen, 0)]
    while pendientes:
        nodo, nivel = pendientes.pop()
        maxima = max(maxima, nivel)
        pendientes.extend((hijo, nivel + 1) for hijo in hijos.get(nodo, []))
    return maxima


def build_search_tree(
    origen: NodeId,
    arbol: Mapping[NodeId, tuple[NodeId, float]],
    orden_expansion: Sequence[NodeId],
    limite: Optional[int] = None,
) -> SearchTree:
    """Arma el árbol de búsqueda a partir de los datos de un resultado.

    Args:
        origen: Raíz del árbol.
        arbol: Relación ``hijo -> (padre, peso)``.
        orden_expansion: Nodos en el orden en que fueron expandidos.
        limite: Si se indica, solo se incluyen las primeras ``limite``
            expansiones y los nodos que ellas generaron. Cada nodo cuelga de su
            padre definitivo.

    Returns:
        El :class:`SearchTree`, con los hijos ordenados de izquierda a derecha
        según el orden en que se expandieron.
    """
    hijos = _hijos(arbol)

    # Número de la primera expansión de cada nodo.
    orden: dict[NodeId, int] = {}
    for posicion, nodo in enumerate(orden_expansion[:limite], start=1):
        orden.setdefault(nodo, posicion)

    if limite is None:
        incluidos = {origen, *arbol}
    else:
        incluidos = {origen, *orden}
        for nodo in orden:
            incluidos.update(hijos.get(nodo, []))
        # Ningún nodo puede quedar colgando: se agregan sus antecesores.
        for nodo in list(incluidos):
            while nodo != origen and arbol[nodo][0] not in incluidos:
                nodo = arbol[nodo][0]
                incluidos.add(nodo)

    def ordenados(nodo: NodeId) -> list[NodeId]:
        presentes = [h for h in hijos.get(nodo, []) if h in incluidos]
        # Primero los expandidos, en su orden; después el resto, como se generó.
        return sorted(presentes, key=lambda h: orden.get(h, float("inf")))

    # Recorrido en preorden: las hojas aparecen de izquierda a derecha.
    preorden: list[NodeId] = []
    profundidad: dict[NodeId, int] = {origen: 0}
    g: dict[NodeId, float] = {origen: 0.0}
    descendientes: dict[NodeId, list[NodeId]] = {}
    pila = [origen]
    while pila:
        nodo = pila.pop()
        preorden.append(nodo)
        descendientes[nodo] = ordenados(nodo)
        for hijo in descendientes[nodo]:
            profundidad[hijo] = profundidad[nodo] + 1
            g[hijo] = g[nodo] + arbol[hijo][1]
        pila.extend(reversed(descendientes[nodo]))

    # Cada hoja ocupa una columna; cada padre se centra sobre sus hijos.
    x: dict[NodeId, float] = {}
    columna = 0
    for nodo in preorden:
        if not descendientes[nodo]:
            x[nodo] = float(columna)
            columna += 1
    for nodo in reversed(preorden):
        if descendientes[nodo]:
            x[nodo] = (x[descendientes[nodo][0]] + x[descendientes[nodo][-1]]) / 2

    nodos = [
        TreeNode(
            nodo=nodo,
            padre=None if nodo == origen else arbol[nodo][0],
            profundidad=profundidad[nodo],
            g=g[nodo],
            orden=orden.get(nodo),
            x=x[nodo],
        )
        for nodo in preorden
    ]
    return SearchTree(
        nodos=nodos,
        generados=len(arbol) + 1,
        expandidos=len(orden_expansion),
        profundidad_maxima=_profundidad_maxima(origen, hijos),
    )
