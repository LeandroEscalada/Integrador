"""Funciones comunes a los cinco algoritmos de búsqueda.

Este módulo concentra todo lo que los algoritmos comparten: validaciones,
lectura de pesos, generación de sucesores, reconstrucción del camino y
medición del tiempo. De esta forma los cinco algoritmos miden sus métricas
exactamente con el mismo criterio y la comparación experimental es válida.

NetworkX se utiliza únicamente como estructura de datos del grafo. Ninguna
función de búsqueda de NetworkX es invocada aquí.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Callable, Iterable, Mapping, Optional

import networkx as nx

from models.search_result import EdgeKey, EdgeRef, NodeId, SearchResult

# Nombre del atributo de arista que contiene la distancia del tramo en metros.
# Es el nombre que utiliza OSMnx para las redes viales reales.
WEIGHT_ATTRIBUTE = "length"

# Firma de una función heurística: h(grafo, nodo, objetivo) -> metros estimados.
# Recibe el grafo para poder leer las coordenadas de los nodos cuando la
# heurística es geométrica (euclidiana, Haversine).
Heuristic = Callable[[nx.Graph, NodeId, NodeId], float]


@dataclass(frozen=True)
class Successor:
    """Sucesor alcanzable desde un nodo mediante una arista concreta.

    Attributes:
        nodo: Nodo destino de la arista.
        clave: Clave de la arista utilizada (None en grafos no múltiples).
        peso: Distancia del tramo en metros.
    """

    nodo: NodeId
    clave: EdgeKey
    peso: float


# --------------------------------------------------------------------------- #
# Validaciones
# --------------------------------------------------------------------------- #
def validate_nodes(graph: nx.Graph, origen: NodeId, destino: NodeId) -> None:
    """Verifica que origen y destino existan en el grafo.

    Raises:
        ValueError: Si alguno de los nodos no pertenece al grafo.
    """
    if origen not in graph:
        raise ValueError(f"El nodo de origen {origen!r} no existe en el grafo.")
    if destino not in graph:
        raise ValueError(f"El nodo de destino {destino!r} no existe en el grafo.")


def read_weight(
    datos: Mapping[str, object],
    origen: NodeId,
    destino: NodeId,
    clave: EdgeKey = None,
) -> float:
    """Lee y valida el peso de una arista.

    Un peso inválido (ausente, no numérico, no finito o negativo) es un error
    de los datos del grafo, no un caso que los algoritmos deban interpretar:
    por eso se interrumpe la búsqueda con una excepción explícita.

    Raises:
        ValueError: Si el peso es inválido.
    """
    identificacion = f"({origen!r} -> {destino!r}, clave={clave!r})"
    if WEIGHT_ATTRIBUTE not in datos:
        raise ValueError(
            f"La arista {identificacion} no tiene el atributo '{WEIGHT_ATTRIBUTE}'."
        )
    valor = datos[WEIGHT_ATTRIBUTE]
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ValueError(
            f"El peso de la arista {identificacion} no es numérico: {valor!r}."
        )
    peso = float(valor)
    if not math.isfinite(peso):
        raise ValueError(f"El peso de la arista {identificacion} no es finito: {peso}.")
    if peso < 0:
        raise ValueError(f"El peso de la arista {identificacion} es negativo: {peso}.")
    return peso


def validate_graph_weights(graph: nx.Graph) -> None:
    """Valida los pesos de todas las aristas del grafo.

    Los algoritmos validan de forma diferida (solo las aristas que recorren).
    Esta función permite verificar el grafo completo de antemano, por ejemplo
    al cargar una red vial o en las pruebas automatizadas.

    Raises:
        ValueError: Ante la primera arista con peso inválido.
    """
    if graph.is_multigraph():
        for origen, destino, clave, datos in graph.edges(keys=True, data=True):
            read_weight(datos, origen, destino, clave)
    else:
        for origen, destino, datos in graph.edges(data=True):
            read_weight(datos, origen, destino, None)


# --------------------------------------------------------------------------- #
# Exploración del grafo
# --------------------------------------------------------------------------- #
def _best_parallel_edge(
    graph: nx.Graph, origen: NodeId, destino: NodeId
) -> tuple[EdgeKey, float]:
    """Elige, entre las aristas paralelas origen -> destino, la de menor peso.

    Las redes viales de OSMnx son MultiDiGraph y pueden tener varios tramos
    entre las mismas dos intersecciones. Al conservar la clave de la arista
    elegida es posible dibujar el recorrido real y, más adelante, bloquear un
    tramo concreto. Ante empate de pesos se conserva la primera arista según
    el orden de inserción, lo que hace el comportamiento reproducible.
    """
    mejor_clave: EdgeKey = None
    mejor_peso = math.inf
    for clave, datos in graph[origen][destino].items():
        peso = read_weight(datos, origen, destino, clave)
        if peso < mejor_peso:
            mejor_clave, mejor_peso = clave, peso
    return mejor_clave, mejor_peso


def edge_weight(
    graph: nx.Graph, origen: NodeId, destino: NodeId, clave: EdgeKey = None
) -> float:
    """Peso de una arista concreta, identificada por su clave.

    A diferencia de :func:`_best_parallel_edge`, que elige entre las aristas
    paralelas, aquí la arista ya está decidida: es la que un algoritmo
    recorrió y guardó en el resultado. Se usa para avanzar por el camino paso
    a paso sin volver a elegir.

    Raises:
        KeyError: Si la arista no existe en el grafo.
        ValueError: Si su peso es inválido.
    """
    datos = graph[origen][destino]
    if graph.is_multigraph():
        datos = datos[clave]
    return read_weight(datos, origen, destino, clave)


def successors(graph: nx.Graph, nodo: NodeId) -> list[Successor]:
    """Devuelve los sucesores de un nodo respetando el sentido de circulación.

    ``graph[nodo]`` recorre únicamente las aristas salientes en los grafos
    dirigidos, de modo que la misma función sirve para DiGraph, MultiDiGraph y
    también para grafos no dirigidos. El orden es el de inserción de las
    aristas en el grafo: estable y por lo tanto reproducible.
    """
    resultado: list[Successor] = []
    es_multigrafo = graph.is_multigraph()
    for vecino, datos in graph[nodo].items():
        if es_multigrafo:
            clave, peso = _best_parallel_edge(graph, nodo, vecino)
        else:
            clave, peso = None, read_weight(datos, nodo, vecino, None)
        resultado.append(Successor(vecino, clave, peso))
    return resultado


# --------------------------------------------------------------------------- #
# Reconstrucción del camino
# --------------------------------------------------------------------------- #
# Entrada de la tabla de predecesores: (nodo previo, clave de arista, peso).
PredecessorEntry = Optional[tuple[NodeId, EdgeKey, float]]


def reconstruct_path(
    predecesores: Mapping[NodeId, PredecessorEntry],
    origen: NodeId,
    destino: NodeId,
) -> tuple[list[NodeId], list[EdgeRef], float]:
    """Reconstruye el camino desde el destino hacia el origen.

    Se recorre la tabla de predecesores en sentido inverso y luego se invierte
    el resultado. La distancia se acumula con los pesos de las aristas
    efectivamente utilizadas, de modo que coincide exactamente con el camino
    devuelto.

    Returns:
        Tupla (camino, aristas, distancia_metros). Si origen y destino
        coinciden, el camino es [origen], sin aristas y con distancia 0.0.
    """
    camino: list[NodeId] = [destino]
    aristas: list[EdgeRef] = []
    distancia = 0.0
    actual = destino
    while actual != origen:
        entrada = predecesores.get(actual)
        if entrada is None:
            raise ValueError(
                f"Tabla de predecesores inconsistente: no se puede llegar a {actual!r}."
            )
        previo, clave, peso = entrada
        aristas.append((previo, actual, clave))
        distancia += peso
        camino.append(previo)
        actual = previo
    camino.reverse()
    aristas.reverse()
    return camino, aristas, distancia


def path_distance(graph: nx.Graph, camino: Iterable[NodeId]) -> float:
    """Calcula la distancia real de una secuencia de nodos.

    Se utiliza como verificación independiente de la distancia informada por
    los algoritmos. En grafos con aristas paralelas se toma la de menor peso,
    el mismo criterio que utiliza :func:`successors`.

    Raises:
        ValueError: Si dos nodos consecutivos no están conectados.
    """
    nodos = list(camino)
    total = 0.0
    for origen, destino in zip(nodos, nodos[1:]):
        if not graph.has_edge(origen, destino):
            raise ValueError(f"No existe la arista {origen!r} -> {destino!r}.")
        if graph.is_multigraph():
            _, peso = _best_parallel_edge(graph, origen, destino)
        else:
            peso = read_weight(graph[origen][destino], origen, destino, None)
        total += peso
    return total


def search_tree_edges(
    predecesores: Mapping[NodeId, PredecessorEntry],
) -> dict[NodeId, tuple[NodeId, float]]:
    """Árbol de búsqueda como ``hijo -> (padre, peso)``.

    La tabla de predecesores ya es el árbol: contiene todos los nodos que el
    algoritmo generó, expandidos o todavía en la frontera. El origen no figura
    porque es la raíz.
    """
    return {
        nodo: (entrada[0], entrada[2])
        for nodo, entrada in predecesores.items()
        if entrada is not None
    }


# --------------------------------------------------------------------------- #
# Medición del tiempo y construcción del resultado
# --------------------------------------------------------------------------- #
def start_timer() -> int:
    """Marca de tiempo monotónica en nanosegundos para medir la búsqueda."""
    return time.perf_counter_ns()


def elapsed_ms(inicio_ns: int) -> float:
    """Milisegundos transcurridos desde ``inicio_ns``."""
    return (time.perf_counter_ns() - inicio_ns) / 1_000_000


def build_found_result(
    algoritmo: str,
    predecesores: Mapping[NodeId, PredecessorEntry],
    origen: NodeId,
    destino: NodeId,
    orden_expansion: list[NodeId],
    inicio_ns: int,
    mensaje: str = "",
) -> SearchResult:
    """Construye el resultado de una búsqueda con solución."""
    camino, aristas, distancia = reconstruct_path(predecesores, origen, destino)
    return SearchResult(
        algoritmo=algoritmo,
        encontrado=True,
        camino=camino,
        aristas=aristas,
        distancia_metros=distancia,
        nodos_expandidos=len(orden_expansion),
        tiempo_ms=elapsed_ms(inicio_ns),
        orden_expansion=list(orden_expansion),
        mensaje=mensaje,
        # Se copia después de medir el tiempo, para no contaminar la métrica.
        arbol=search_tree_edges(predecesores),
    )


def build_not_found_result(
    algoritmo: str,
    orden_expansion: list[NodeId],
    inicio_ns: int,
    origen: NodeId,
    destino: NodeId,
    predecesores: Optional[Mapping[NodeId, PredecessorEntry]] = None,
) -> SearchResult:
    """Construye el resultado de una búsqueda sin solución.

    La distancia queda en None (no en 0.0) para no confundir la ausencia de
    camino con un recorrido válido de longitud nula.
    """
    return SearchResult(
        algoritmo=algoritmo,
        encontrado=False,
        camino=[],
        aristas=[],
        distancia_metros=None,
        nodos_expandidos=len(orden_expansion),
        tiempo_ms=elapsed_ms(inicio_ns),
        orden_expansion=list(orden_expansion),
        mensaje=f"No existe un camino de {origen!r} a {destino!r}.",
        arbol=search_tree_edges(predecesores or {}),
    )
