"""Planificación del orden de las entregas (Módulo 1).

Resuelve el problema que el núcleo de búsqueda no cubre: los cinco algoritmos
saben ir **de un punto a otro**, pero un reparto tiene un depósito y varias
entregas, y hay que decidir **en qué orden** visitarlas.

Elegir el mejor orden es el problema del viajante de comercio (TSP), que es
NP-difícil: con n entregas hay n! recorridos posibles. Se usa entonces una
heurística constructiva, la del **vecino más cercano**: desde la posición
actual se va a la entrega pendiente más próxima, y se repite.

Dos advertencias que conviene no perder de vista:

1. La heurística del vecino más cercano **no es la h(n) de A***. Una ordena
   los destinos (nivel del recorrido); la otra guía la búsqueda dentro de
   cada tramo (nivel del camino). Son decisiones independientes.
2. A* devuelve el camino óptimo de cada tramo, pero el recorrido completo
   **no es necesariamente el óptimo global**: el vecino más cercano es voraz
   y no reconsidera sus decisiones. Es una buena solución, no la mejor.
   :func:`optimal_route` permite medir esa diferencia en casos pequeños.

La cercanía se mide con la **distancia real por calles** calculada con A*, no
con la distancia en línea recta. En una ciudad con calles de mano única el
punto más próximo a vuelo de pájaro puede exigir un rodeo considerable, y
decidir con la línea recta produciría órdenes de visita peores.

Este módulo no implementa búsquedas: delega en ``algoritmos``. Ninguna función
de búsqueda de NetworkX es invocada aquí.
"""

from __future__ import annotations

import itertools
import math
from typing import Iterable, Optional, Sequence

import networkx as nx

from algoritmos.astar import astar
from algoritmos.common import Heuristic
from algoritmos.heuristics import haversine_distance
from models.delivery import RouteLeg, RoutePlan, unique_nodes
from models.search_result import EdgeRef, NodeId, SearchResult

# Tope de entregas para el cálculo exacto por fuerza bruta. Con 8 entregas son
# 8! = 40 320 permutaciones; a partir de ahí el tiempo crece de forma
# inmanejable. El límite protege a la interfaz de un cálculo interminable.
MAX_ENTREGAS_FUERZA_BRUTA = 8


# --------------------------------------------------------------------------- #
# Tramos bloqueados
# --------------------------------------------------------------------------- #
def blocked_view(
    graph: nx.Graph, bloqueos: Optional[Iterable[EdgeRef]] = None
) -> nx.Graph:
    """Devuelve una vista del grafo sin los tramos bloqueados.

    Se usa ``networkx.restricted_view``, que no copia el grafo: filtra las
    aristas al momento de consultarlas. Esto permite bloquear calles **sin
    tocar los cinco algoritmos de búsqueda**, que siguen recorriendo el grafo
    con la misma función ``successors`` de siempre.

    Es un uso de NetworkX como estructura de datos, no como motor de búsqueda:
    el proyecto prohíbe sus funciones de búsqueda (``nx.shortest_path`` y
    similares), no su manipulación de grafos.

    Cuando se bloquean todas las aristas paralelas entre dos intersecciones,
    el par desaparece de la adyacencia; si queda alguna, la búsqueda la usa.

    Args:
        graph: Grafo vial completo.
        bloqueos: Aristas a excluir, como ``(origen, destino, clave)``. En un
            grafo no múltiple la clave es None y se descarta.
    """
    if not bloqueos:
        return graph
    if graph.is_multigraph():
        excluidas = [(origen, destino, clave) for origen, destino, clave in bloqueos]
    else:
        excluidas = [(origen, destino) for origen, destino, _ in bloqueos]
    return nx.restricted_view(graph, [], excluidas)


# --------------------------------------------------------------------------- #
# Caché de búsquedas de una planificación
# --------------------------------------------------------------------------- #
class _SearchCache:
    """Memoriza los resultados de A* dentro de una misma planificación.

    El vecino más cercano compara todos los destinos pendientes en cada paso,
    de modo que una planificación ejecuta del orden de n(n+1)/2 búsquedas. La
    caché evita repetir un par origen-destino ya resuelto (algo que ocurre al
    volver a planificar desde la misma posición) y, sobre todo, permite
    contabilizar el esfuerzo real de la planificación.

    Los contadores acumulan solo las búsquedas **efectivamente ejecutadas**,
    no las respondidas desde la caché, para que el tiempo informado sea el
    tiempo de cómputo y no una suma inflada.
    """

    def __init__(self, graph: nx.Graph, heuristic: Heuristic) -> None:
        self._graph = graph
        self._heuristic = heuristic
        self._resultados: dict[tuple[NodeId, NodeId], SearchResult] = {}
        self.ejecuciones = 0
        self.tiempo_ms = 0.0

    def buscar(self, origen: NodeId, destino: NodeId) -> SearchResult:
        """Resultado de A* entre dos nodos, calculándolo solo la primera vez."""
        clave = (origen, destino)
        if clave not in self._resultados:
            resultado = astar(self._graph, origen, destino, self._heuristic)
            self.ejecuciones += 1
            self.tiempo_ms += resultado.tiempo_ms
            self._resultados[clave] = resultado
        return self._resultados[clave]

    def distancia(self, origen: NodeId, destino: NodeId) -> Optional[float]:
        """Distancia real por calles, o None si no existe camino."""
        resultado = self.buscar(origen, destino)
        return resultado.distancia_metros if resultado.encontrado else None


# --------------------------------------------------------------------------- #
# Planificación por vecino más cercano
# --------------------------------------------------------------------------- #
def _validar_extremos(graph: nx.Graph, deposito: NodeId, partida: NodeId) -> None:
    """Valida el depósito y el punto de partida con mensajes distinguibles.

    El depósito se verifica primero: cuando no se indica un punto de partida
    ambos son el mismo nodo, y el mensaje debe hablar del depósito, que es lo
    que el usuario eligió.
    """
    if deposito not in graph:
        raise ValueError(f"El depósito {deposito!r} no existe en el grafo.")
    if partida not in graph:
        raise ValueError(f"El punto de partida {partida!r} no existe en el grafo.")


def plan_route(
    graph: nx.Graph,
    deposito: NodeId,
    entregas: Sequence[NodeId],
    *,
    origen: Optional[NodeId] = None,
    heuristic: Heuristic = haversine_distance,
    volver_al_deposito: bool = True,
    bloqueos: Optional[Iterable[EdgeRef]] = None,
) -> RoutePlan:
    """Planifica el recorrido completo con la heurística del vecino más cercano.

    Args:
        graph: Red vial.
        deposito: Nodo del depósito.
        entregas: Nodos a visitar. Los repetidos y el propio punto de partida
            se descartan.
        origen: Punto de partida. Si es None se parte del depósito; al
            replanificar se pasa la posición actual del vehículo.
        heuristic: Heurística h(n) para A*. Por omisión, Haversine.
        volver_al_deposito: Si True se agrega el tramo de regreso al depósito
            después de la última entrega (circuito cerrado de reparto).
        bloqueos: Tramos de calle intransitables.

    Returns:
        El recorrido planificado. Las entregas sin camino posible quedan en
        ``inalcanzables`` y el resto del recorrido se planifica igual: una
        dirección inaccesible no debe invalidar el reparto completo.

    Raises:
        ValueError: Si el depósito o el punto de partida no están en el grafo.
    """
    partida = deposito if origen is None else origen
    vista = blocked_view(graph, bloqueos)

    _validar_extremos(vista, deposito, partida)

    pendientes = [nodo for nodo in unique_nodes(entregas, excluir=partida) if nodo in vista]
    desconocidas = [
        nodo for nodo in unique_nodes(entregas, excluir=partida) if nodo not in vista
    ]

    cache = _SearchCache(vista, heuristic)
    tramos: list[RouteLeg] = []
    inalcanzables: list[NodeId] = list(desconocidas)
    actual = partida

    while pendientes:
        mejor_nodo, mejor_resultado = _mas_cercano(cache, actual, pendientes)
        if mejor_nodo is None:
            # Ningún destino pendiente es alcanzable desde la posición actual.
            # No se descartan antes de llegar a este punto: en un grafo
            # dirigido un destino inalcanzable ahora puede volverse alcanzable
            # desde la parada siguiente, así que se reintenta en cada paso.
            inalcanzables.extend(pendientes)
            break
        tramos.append(RouteLeg(actual, mejor_nodo, mejor_resultado))
        pendientes.remove(mejor_nodo)
        actual = mejor_nodo

    # El regreso no exige que haya habido entregas: si el vehículo está fuera
    # del depósito (caso típico de una replanificación con todo ya entregado),
    # volver sigue siendo parte del recorrido.
    regreso_realizado = False
    if volver_al_deposito and actual != deposito:
        regreso = cache.buscar(actual, deposito)
        if regreso.encontrado:
            tramos.append(RouteLeg(actual, deposito, regreso))
            regreso_realizado = True

    return RoutePlan(
        deposito=deposito,
        origen=partida,
        tramos=tramos,
        inalcanzables=inalcanzables,
        vuelve_al_deposito=regreso_realizado,
        evaluaciones_astar=cache.ejecuciones,
        tiempo_planificacion_ms=cache.tiempo_ms,
    )


def _mas_cercano(
    cache: _SearchCache, actual: NodeId, candidatos: Sequence[NodeId]
) -> tuple[Optional[NodeId], Optional[SearchResult]]:
    """Elige el candidato a menor distancia real por calles desde ``actual``.

    Ante empate exacto se conserva el primer candidato según el orden en que
    el usuario los cargó, de modo que la planificación sea reproducible.

    Returns:
        Tupla (nodo, resultado), o (None, None) si ninguno es alcanzable.
    """
    mejor_nodo: Optional[NodeId] = None
    mejor_resultado: Optional[SearchResult] = None
    mejor_distancia = math.inf
    for candidato in candidatos:
        resultado = cache.buscar(actual, candidato)
        if not resultado.encontrado:
            continue
        assert resultado.distancia_metros is not None
        if resultado.distancia_metros < mejor_distancia:
            mejor_nodo = candidato
            mejor_resultado = resultado
            mejor_distancia = resultado.distancia_metros
    return mejor_nodo, mejor_resultado


# --------------------------------------------------------------------------- #
# Recorrido óptimo por fuerza bruta (verificación)
# --------------------------------------------------------------------------- #
def optimal_route(
    graph: nx.Graph,
    deposito: NodeId,
    entregas: Sequence[NodeId],
    *,
    origen: Optional[NodeId] = None,
    heuristic: Heuristic = haversine_distance,
    volver_al_deposito: bool = True,
    bloqueos: Optional[Iterable[EdgeRef]] = None,
) -> RoutePlan:
    """Calcula el recorrido de distancia mínima probando todos los órdenes.

    Existe para **medir** cuánto se aparta del óptimo la heurística del vecino
    más cercano, no para usarse en la aplicación: evalúa n! permutaciones y su
    costo crece de forma inmanejable. Es la referencia independiente que
    permite cuantificar la calidad de la heurística en casos pequeños.

    Raises:
        ValueError: Si hay más entregas que :data:`MAX_ENTREGAS_FUERZA_BRUTA`,
            o si ninguna permutación logra visitarlas todas.
    """
    partida = deposito if origen is None else origen
    vista = blocked_view(graph, bloqueos)
    _validar_extremos(vista, deposito, partida)
    destinos = unique_nodes(entregas, excluir=partida)

    if len(destinos) > MAX_ENTREGAS_FUERZA_BRUTA:
        raise ValueError(
            f"La fuerza bruta admite hasta {MAX_ENTREGAS_FUERZA_BRUTA} entregas "
            f"({len(destinos)} solicitadas): habría que evaluar "
            f"{len(destinos)}! permutaciones."
        )

    cache = _SearchCache(vista, heuristic)
    mejor_orden: Optional[tuple[NodeId, ...]] = None
    mejor_distancia = math.inf

    for permutacion in itertools.permutations(destinos):
        secuencia = [partida, *permutacion]
        if volver_al_deposito and permutacion:
            secuencia.append(deposito)
        total = 0.0
        for desde, hasta in zip(secuencia, secuencia[1:]):
            distancia = cache.distancia(desde, hasta)
            if distancia is None:
                total = math.inf
                break
            total += distancia
        if total < mejor_distancia:
            mejor_distancia, mejor_orden = total, permutacion

    if mejor_orden is None or math.isinf(mejor_distancia):
        raise ValueError(
            "No existe ningún recorrido que visite todas las entregas: "
            "al menos un destino es inalcanzable."
        )

    secuencia = [partida, *mejor_orden]
    if volver_al_deposito and mejor_orden:
        secuencia.append(deposito)
    tramos = [
        RouteLeg(desde, hasta, cache.buscar(desde, hasta))
        for desde, hasta in zip(secuencia, secuencia[1:])
    ]
    return RoutePlan(
        deposito=deposito,
        origen=partida,
        tramos=tramos,
        inalcanzables=[],
        vuelve_al_deposito=bool(volver_al_deposito and mejor_orden),
        evaluaciones_astar=cache.ejecuciones,
        tiempo_planificacion_ms=cache.tiempo_ms,
    )


def excess_over_optimal(plan: RoutePlan, optimo: RoutePlan) -> Optional[float]:
    """Porcentaje en que un recorrido supera al óptimo.

    Devuelve None cuando el óptimo tiene distancia nula (no hay nada que
    recorrer) o cuando el recorrido comparado no visitó todas las entregas,
    porque en ese caso las distancias no son comparables.
    """
    if not plan.completo or optimo.distancia_total_metros <= 0:
        return None
    if plan.cantidad_tramos != optimo.cantidad_tramos:
        return None
    exceso = plan.distancia_total_metros - optimo.distancia_total_metros
    return 100.0 * exceso / optimo.distancia_total_metros
