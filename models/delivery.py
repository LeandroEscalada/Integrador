"""Modelos de la planificación de entregas (Módulo 1).

Define los tres datos que el núcleo de búsqueda no cubre por sí solo:

* :class:`Delivery`: un punto de entrega y su estado.
* :class:`RouteLeg`: un tramo del recorrido, que envuelve un
  :class:`~models.search_result.SearchResult` en lugar de duplicar su
  información. Así cada tramo conserva su camino, sus aristas, sus nodos
  expandidos y su tiempo, con el mismo contrato que usa el comparador.
* :class:`RoutePlan`: el recorrido completo, con el orden de visita y los
  destinos que resultaron inalcanzables.

Los modelos no calculan rutas: solo representan el resultado y validan su
coherencia interna. La planificación vive en ``core.planner``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable, Optional

from models.search_result import EdgeRef, NodeId, SearchResult


class DeliveryStatus(str, Enum):
    """Estado de un punto de entrega dentro de una planificación.

    Hereda de ``str`` para que el valor sea legible al mostrarlo en la
    interfaz y al serializarlo, sin necesidad de tablas de traducción.
    """

    PENDIENTE = "pendiente"
    ENTREGADA = "entregada"
    INALCANZABLE = "inalcanzable"


@dataclass
class Delivery:
    """Punto de entrega asociado a un nodo de la red vial.

    El nodo es la identidad de la entrega: no se guardan latitud ni longitud
    porque son un dato derivado del grafo (``graph_manager.node_coordinates``).
    Duplicarlas abriría la posibilidad de que el modelo y el grafo discrepen.

    Attributes:
        nodo: Intersección de la red vial donde se realiza la entrega.
        nombre: Etiqueta legible para la interfaz. Si está vacía se usa el
            identificador del nodo.
        estado: Situación actual de la entrega.
    """

    nodo: NodeId
    nombre: str = ""
    estado: DeliveryStatus = DeliveryStatus.PENDIENTE

    @property
    def etiqueta(self) -> str:
        """Nombre legible, con el identificador del nodo como respaldo."""
        return self.nombre or f"Nodo {self.nodo}"

    @property
    def pendiente(self) -> bool:
        """True si la entrega todavía no fue realizada ni descartada."""
        return self.estado is DeliveryStatus.PENDIENTE


@dataclass(frozen=True)
class RouteLeg:
    """Tramo del recorrido entre dos paradas consecutivas.

    Attributes:
        origen: Nodo de partida del tramo.
        destino: Nodo de llegada del tramo.
        resultado: Resultado de la búsqueda que produjo este tramo. Debe ser
            un resultado con solución: los tramos sin camino no forman parte
            del recorrido, se informan como destinos inalcanzables.
    """

    origen: NodeId
    destino: NodeId
    resultado: SearchResult

    def __post_init__(self) -> None:
        """Verifica que el tramo y su resultado describan el mismo recorrido."""
        if not self.resultado.encontrado:
            raise ValueError(
                "Un tramo del recorrido exige un resultado con camino: "
                "los destinos sin camino se informan como inalcanzables."
            )
        if self.resultado.nodo_origen != self.origen:
            raise ValueError(
                f"El tramo declara origen {self.origen!r} pero su camino "
                f"empieza en {self.resultado.nodo_origen!r}."
            )
        if self.resultado.nodo_destino != self.destino:
            raise ValueError(
                f"El tramo declara destino {self.destino!r} pero su camino "
                f"termina en {self.resultado.nodo_destino!r}."
            )

    @property
    def distancia_metros(self) -> float:
        """Distancia real del tramo. Nunca es None: el tramo tiene camino."""
        assert self.resultado.distancia_metros is not None
        return self.resultado.distancia_metros

    @property
    def camino(self) -> list[NodeId]:
        """Nodos recorridos en el tramo, origen y destino incluidos."""
        return self.resultado.camino

    @property
    def aristas(self) -> list[EdgeRef]:
        """Aristas concretas recorridas en el tramo."""
        return self.resultado.aristas

    @property
    def nodos_expandidos(self) -> int:
        """Nodos expandidos por la búsqueda que resolvió este tramo."""
        return self.resultado.nodos_expandidos


@dataclass(frozen=True)
class RoutePlan:
    """Recorrido completo planificado desde un punto de partida.

    El punto de partida (``origen``) se distingue del depósito porque al
    replanificar el vehículo arranca desde su posición actual, no desde el
    depósito. En una planificación inicial ambos coinciden.

    Attributes:
        deposito: Nodo del depósito.
        origen: Nodo desde el que se planificó el recorrido.
        tramos: Tramos en el orden en que deben recorrerse.
        inalcanzables: Entregas para las que no se encontró ningún camino.
        vuelve_al_deposito: True si el último tramo es el regreso al depósito.
        evaluaciones_astar: Cantidad de búsquedas A* ejecutadas durante la
            planificación, incluyendo las descartadas al comparar candidatos.
        tiempo_planificacion_ms: Tiempo total de esas búsquedas.
    """

    deposito: NodeId
    origen: NodeId
    tramos: list[RouteLeg] = field(default_factory=list)
    inalcanzables: list[NodeId] = field(default_factory=list)
    vuelve_al_deposito: bool = False
    evaluaciones_astar: int = 0
    tiempo_planificacion_ms: float = 0.0

    def __post_init__(self) -> None:
        """Valida que los tramos formen una cadena continua desde el origen.

        Un recorrido con tramos desconectados no es un recorrido: sería un
        error de planificación que se propagaría silenciosamente al mapa y a
        la distancia total. Conviene detectarlo en el modelo.
        """
        if not self.tramos:
            return
        if self.tramos[0].origen != self.origen:
            raise ValueError(
                f"El primer tramo parte de {self.tramos[0].origen!r} en lugar "
                f"del origen declarado {self.origen!r}."
            )
        for anterior, siguiente in zip(self.tramos, self.tramos[1:]):
            if anterior.destino != siguiente.origen:
                raise ValueError(
                    f"Los tramos no son continuos: uno termina en "
                    f"{anterior.destino!r} y el siguiente empieza en "
                    f"{siguiente.origen!r}."
                )

    # ----------------------------------------------------------------- #
    # Lectura del recorrido
    # ----------------------------------------------------------------- #
    @property
    def orden_visita(self) -> list[NodeId]:
        """Paradas en el orden en que se visitan, sin el punto de partida.

        Incluye el regreso al depósito cuando corresponde, porque es una
        parada efectiva del recorrido.
        """
        return [tramo.destino for tramo in self.tramos]

    @property
    def entregas_realizadas(self) -> list[NodeId]:
        """Paradas de entrega, excluyendo el regreso final al depósito."""
        paradas = self.orden_visita
        if self.vuelve_al_deposito and paradas:
            return paradas[:-1]
        return paradas

    @property
    def camino_completo(self) -> list[NodeId]:
        """Nodos del recorrido completo, sin repetir los nodos de unión.

        El destino de un tramo es el origen del siguiente: se incluye una
        sola vez para que la secuencia sea un camino válido y pueda dibujarse
        de corrido.
        """
        if not self.tramos:
            return []
        completo = list(self.tramos[0].camino)
        for tramo in self.tramos[1:]:
            completo.extend(tramo.camino[1:])
        return completo

    @property
    def aristas(self) -> list[EdgeRef]:
        """Aristas de todo el recorrido, en orden."""
        return [arista for tramo in self.tramos for arista in tramo.aristas]

    # ----------------------------------------------------------------- #
    # Métricas
    # ----------------------------------------------------------------- #
    @property
    def distancia_total_metros(self) -> float:
        """Suma de las distancias de los tramos."""
        return sum(tramo.distancia_metros for tramo in self.tramos)

    @property
    def nodos_expandidos(self) -> int:
        """Nodos expandidos por las búsquedas que forman el recorrido final.

        No incluye las búsquedas descartadas al elegir entre candidatos: para
        ese total está ``evaluaciones_astar``.
        """
        return sum(tramo.nodos_expandidos for tramo in self.tramos)

    @property
    def cantidad_tramos(self) -> int:
        """Cantidad de tramos del recorrido."""
        return len(self.tramos)

    @property
    def completo(self) -> bool:
        """True si se pudo llegar a todas las entregas solicitadas."""
        return not self.inalcanzables

    @property
    def vacio(self) -> bool:
        """True si no hay ningún tramo que recorrer."""
        return not self.tramos


def unique_nodes(nodos: Iterable[NodeId], excluir: Optional[NodeId] = None) -> list[NodeId]:
    """Quita repetidos conservando el orden y, opcionalmente, excluye un nodo.

    Dos clics cercanos en el mapa pueden caer en la misma intersección. Visitar
    dos veces el mismo nodo no agrega nada al recorrido, y una entrega ubicada
    en el propio depósito ya está cumplida al partir.
    """
    vistos: set[NodeId] = set()
    resultado: list[NodeId] = []
    for nodo in nodos:
        if nodo == excluir or nodo in vistos:
            continue
        vistos.add(nodo)
        resultado.append(nodo)
    return resultado
