"""Agente inteligente basado en objetivos (Módulo 1).

El agente mantiene el **estado interno** del vehículo y ejecuta el ciclo
clásico de un agente basado en objetivos:

1. **Percepción**: lee del entorno su posición, las entregas que siguen
   pendientes y los tramos bloqueados (:meth:`DeliveryAgent.percibir`).
2. **Planificación**: decide el orden de las visitas y los caminos, delegando
   en ``core.planner`` (:meth:`DeliveryAgent.planificar`).
3. **Acción**: avanza al siguiente destino del plan
   (:meth:`DeliveryAgent.ejecutar_tramo`).
4. **Actualización del estado**: registra la nueva posición, la distancia
   acumulada y la entrega realizada.

La separación importa: el agente **no implementa búsquedas ni decide órdenes
de visita**. Sabe qué quiere lograr (entregar todo y volver al depósito), cómo
está ahora y cuándo su plan dejó de servir. El cómo llegar es del planificador,
y el camino concreto es de los algoritmos de búsqueda.

El agente ya contempla los tramos bloqueados y la replanificación desde la
posición actual, porque son parte de su estado. El avance paso a paso sobre el
mapa y la interfaz de bloqueo corresponden al Módulo 3.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Mapping, Optional

import networkx as nx

from algoritmos.common import Heuristic, edge_weight
from algoritmos.heuristics import haversine_distance
from core import planner
from models.delivery import Delivery, DeliveryStatus, RouteLeg, RoutePlan
from models.search_result import EdgeRef, NodeId


def _saltos(cantidad: int) -> str:
    """Formatea una cantidad de saltos cuidando el singular."""
    return f"{cantidad} salto" + ("s" if cantidad != 1 else "")


@dataclass(frozen=True)
class Perception:
    """Lo que el agente percibe del entorno en un instante dado.

    Es una fotografía inmutable: permite registrar en la bitácora qué veía el
    agente cuando tomó cada decisión, que es justamente lo que hace auditable
    el comportamiento de un agente.

    Attributes:
        posicion: Nodo donde se encuentra el vehículo.
        pendientes: Entregas que todavía no se realizaron.
        bloqueos: Tramos intransitables conocidos.
        objetivo_actual: Próximo destino según el plan vigente, si hay plan.
        plan_vigente: True si el agente tiene un plan por ejecutar.
    """

    posicion: NodeId
    pendientes: tuple[NodeId, ...]
    bloqueos: frozenset[EdgeRef]
    objetivo_actual: Optional[NodeId]
    plan_vigente: bool


@dataclass(frozen=True)
class LogEntry:
    """Una línea de la bitácora del agente."""

    ciclo: int
    accion: str
    detalle: str


class DeliveryAgent:
    """Vehículo de reparto con estado interno y ciclo de decisión.

    Attributes:
        graph: Red vial sobre la que opera.
        deposito: Nodo de partida y de regreso.
        posicion: Nodo donde está el vehículo.
        entregas: Puntos de entrega con su estado.
        bloqueos: Tramos de calle intransitables.
        plan: Último recorrido planificado, o None si no hay plan vigente.
        distancia_recorrida_m: Distancia efectivamente recorrida hasta ahora.
        bitacora: Registro de las decisiones y acciones del agente.
    """

    def __init__(
        self,
        graph: nx.Graph,
        deposito: NodeId,
        entregas: Iterable[NodeId] = (),
        *,
        heuristic: Heuristic = haversine_distance,
        volver_al_deposito: bool = True,
        nombres: Optional[Mapping[NodeId, str]] = None,
    ) -> None:
        if deposito not in graph:
            raise ValueError(f"El depósito {deposito!r} no existe en el grafo.")
        self.graph = graph
        self.deposito = deposito
        self.heuristic = heuristic
        self.volver_al_deposito = volver_al_deposito

        self.posicion: NodeId = deposito
        self.entregas: list[Delivery] = []
        self.bloqueos: set[EdgeRef] = set()
        self.plan: Optional[RoutePlan] = None
        self.distancia_recorrida_m: float = 0.0
        self.tramos_recorridos: list[RouteLeg] = []
        self.aristas_recorridas: list[EdgeRef] = []
        self.bitacora: list[LogEntry] = []

        self._tramos_ejecutados = 0
        self._aristas_del_tramo = 0
        self._ciclo = 0

        # Los nombres son solo presentación: la identidad de cada entrega
        # sigue siendo su nodo.
        nombres = nombres or {}
        for nodo in entregas:
            self.agregar_entrega(nodo, nombres.get(nodo, ""))

    # ------------------------------------------------------------------ #
    # Gestión de las entregas
    # ------------------------------------------------------------------ #
    def agregar_entrega(self, nodo: NodeId, nombre: str = "") -> Optional[Delivery]:
        """Agrega un punto de entrega e invalida el plan vigente.

        Devuelve None si el nodo no está en el grafo, si es el depósito o si
        ya figura como entrega: ninguno de los tres casos agrega trabajo.
        """
        if nodo not in self.graph or nodo == self.deposito:
            return None
        if any(entrega.nodo == nodo for entrega in self.entregas):
            return None
        entrega = Delivery(nodo=nodo, nombre=nombre)
        self.entregas.append(entrega)
        self._invalidar_plan()
        return entrega

    def quitar_entrega(self, nodo: NodeId) -> bool:
        """Quita un punto de entrega. Devuelve True si existía."""
        originales = len(self.entregas)
        self.entregas = [e for e in self.entregas if e.nodo != nodo]
        if len(self.entregas) != originales:
            self._invalidar_plan()
            return True
        return False

    def limpiar_entregas(self) -> None:
        """Borra todas las entregas y el plan."""
        self.entregas.clear()
        self._invalidar_plan()

    # ------------------------------------------------------------------ #
    # Estado
    # ------------------------------------------------------------------ #
    @property
    def pendientes(self) -> list[Delivery]:
        """Entregas que todavía no se realizaron ni se descartaron."""
        return [e for e in self.entregas if e.estado is DeliveryStatus.PENDIENTE]

    @property
    def completadas(self) -> list[Delivery]:
        """Entregas ya realizadas."""
        return [e for e in self.entregas if e.estado is DeliveryStatus.ENTREGADA]

    @property
    def inalcanzables(self) -> list[Delivery]:
        """Entregas descartadas por no existir camino hasta ellas."""
        return [e for e in self.entregas if e.estado is DeliveryStatus.INALCANZABLE]

    @property
    def tramos_pendientes(self) -> list[RouteLeg]:
        """Tramos del plan que todavía no se recorrieron."""
        if self.plan is None:
            return []
        return self.plan.tramos[self._tramos_ejecutados :]

    @property
    def objetivo_actual(self) -> Optional[NodeId]:
        """Próximo destino según el plan vigente."""
        restantes = self.tramos_pendientes
        return restantes[0].destino if restantes else None

    @property
    def terminado(self) -> bool:
        """True si no queda ninguna entrega pendiente por repartir."""
        return not self.pendientes

    @property
    def en_deposito(self) -> bool:
        """True si el vehículo está en el depósito."""
        return self.posicion == self.deposito

    def percibir(self) -> Perception:
        """Primera etapa del ciclo: observa el entorno y su propio estado."""
        return Perception(
            posicion=self.posicion,
            pendientes=tuple(entrega.nodo for entrega in self.pendientes),
            bloqueos=frozenset(self.bloqueos),
            objetivo_actual=self.objetivo_actual,
            plan_vigente=bool(self.tramos_pendientes),
        )

    # ------------------------------------------------------------------ #
    # Planificación
    # ------------------------------------------------------------------ #
    def planificar(self) -> RoutePlan:
        """Segunda etapa del ciclo: planifica desde la posición actual.

        Planifica **solo con las entregas pendientes**: las ya realizadas no
        vuelven a visitarse y las inalcanzables no se reintentan dentro del
        mismo plan. Las que el planificador no logre alcanzar quedan marcadas
        como inalcanzables en el estado del agente, de modo que el reparto
        pueda continuar con el resto.
        """
        self._ciclo += 1
        percepcion = self.percibir()
        plan = planner.plan_route(
            self.graph,
            self.deposito,
            [entrega.nodo for entrega in self.pendientes],
            origen=self.posicion,
            heuristic=self.heuristic,
            volver_al_deposito=self.volver_al_deposito,
            bloqueos=self.bloqueos,
        )

        for entrega in self.entregas:
            if entrega.nodo in plan.inalcanzables:
                entrega.estado = DeliveryStatus.INALCANZABLE

        self.plan = plan
        self._tramos_ejecutados = 0
        self._aristas_del_tramo = 0
        self._registrar(
            "planificar",
            f"desde {percepcion.posicion!r}: {plan.cantidad_tramos} tramos, "
            f"{plan.distancia_total_metros:.0f} m, "
            f"{len(plan.inalcanzables)} inalcanzables "
            f"({plan.evaluaciones_astar} búsquedas A*)",
        )
        return plan

    def adoptar_plan(self, plan: RoutePlan) -> RoutePlan:
        """Toma como plan vigente un recorrido ya calculado por el planificador.

        Evita **planificar dos veces lo mismo**: la interfaz calcula el
        recorrido para mostrarlo y, al iniciar la simulación, el agente debe
        ejecutar exactamente ese recorrido, no uno nuevo. Además garantiza que
        el plan original que se usa como referencia experimental sea el mismo
        objeto que se mostró al usuario.

        Raises:
            ValueError: Si el plan no parte de la posición actual, no
                corresponde al depósito del agente o no cubre exactamente las
                entregas pendientes.
        """
        if plan.deposito != self.deposito:
            raise ValueError(
                f"El plan corresponde al depósito {plan.deposito!r}, no a "
                f"{self.deposito!r}."
            )
        if plan.origen != self.posicion:
            raise ValueError(
                f"El plan parte de {plan.origen!r} pero el vehículo está en "
                f"{self.posicion!r}."
            )
        cubiertas = set(plan.entregas_realizadas) | set(plan.inalcanzables)
        pendientes = {entrega.nodo for entrega in self.pendientes}
        if cubiertas != pendientes:
            raise ValueError(
                "El plan no cubre exactamente las entregas pendientes del agente."
            )

        self._ciclo += 1
        for entrega in self.entregas:
            if entrega.nodo in plan.inalcanzables:
                entrega.estado = DeliveryStatus.INALCANZABLE
        self.plan = plan
        self._tramos_ejecutados = 0
        self._aristas_del_tramo = 0
        self._registrar(
            "planificar",
            f"plan inicial recibido desde {plan.origen!r}: {plan.cantidad_tramos} "
            f"tramos, {plan.distancia_total_metros:.0f} m, "
            f"{len(plan.inalcanzables)} inalcanzables "
            f"({plan.evaluaciones_astar} búsquedas A*)",
        )
        return plan

    def replanificar(self) -> RoutePlan:
        """Descarta el plan vigente y vuelve a planificar desde la posición.

        Se usa cuando el entorno cambió: un tramo bloqueado, una entrega nueva
        o una entrega quitada. Es el mismo cálculo que :meth:`planificar`; el
        nombre distinto deja explícito en la bitácora que hubo un cambio.
        """
        self._invalidar_plan()
        return self.planificar()

    # ------------------------------------------------------------------ #
    # Acción y actualización del estado
    # ------------------------------------------------------------------ #
    def avanzar_arista(self) -> Optional[EdgeRef]:
        """Acción elemental: recorre **una sola calle** del tramo en curso.

        Es la unidad de avance que necesita la simulación: permite ver al
        vehículo moverse por el mapa y, sobre todo, permite cortar una calle
        **mientras el vehículo está en camino** y que replanifique desde donde
        está, que es exactamente lo que pide el Módulo 3.

        Si la próxima calle está cortada, replanifica y vuelve a intentarlo
        una sola vez: si tampoco así hay camino, devuelve None en lugar de
        entrar en un bucle de replanificaciones.

        Returns:
            La arista recorrida, o None si no quedaba nada por hacer.
        """
        replanificado = False
        # Como máximo: un tramo degenerado salteado y una replanificación.
        for _ in range(3):
            if not self._asegurar_plan():
                return None
            tramo = self.tramos_pendientes[0]

            # Tramo sin aristas (origen y destino coinciden): ya estamos ahí.
            if not tramo.aristas:
                self._completar_tramo(tramo)
                continue

            siguiente = tramo.aristas[self._aristas_del_tramo]
            if siguiente in self.bloqueos:
                if replanificado:
                    return None
                self._registrar(
                    "replanificar",
                    f"la calle {siguiente!r} está cortada: se recalcula desde "
                    f"{self.posicion!r}",
                )
                self.replanificar()
                replanificado = True
                continue

            return self._recorrer(tramo, siguiente)
        return None

    def ejecutar_tramo(self) -> Optional[RouteLeg]:
        """Tercera y cuarta etapas: avanza hasta la próxima parada.

        Recorre calle por calle hasta completar un tramo del plan. Si en el
        camino aparece un corte, el agente replanifica y la parada alcanzada
        puede no ser la que estaba prevista al empezar.

        Returns:
            El tramo completado, o None si no quedaba nada por hacer.
        """
        completados = len(self.tramos_recorridos)
        # Cota de seguridad: ningún tramo de una red vial acotada tiene tantas
        # calles. Evita un bucle infinito ante una condición inesperada.
        for _ in range(10_000):
            if self.avanzar_arista() is None:
                return None
            if len(self.tramos_recorridos) > completados:
                return self.tramos_recorridos[-1]
        return None

    def _asegurar_plan(self) -> bool:
        """Garantiza que haya un plan por ejecutar. Returns False si terminó."""
        if self.tramos_pendientes:
            return True
        # Un plan ya calculado y sin tramos por recorrer significa que el
        # reparto terminó: replanificar devolvería el mismo plan vacío.
        if self.plan is not None:
            return False
        self.planificar()
        return bool(self.tramos_pendientes)

    def _recorrer(self, tramo: RouteLeg, arista: EdgeRef) -> EdgeRef:
        """Aplica el efecto de recorrer una calle sobre el estado interno."""
        peso = edge_weight(self.graph, *arista)
        self._aristas_del_tramo += 1
        self.posicion = arista[1]
        self.distancia_recorrida_m += peso
        self.aristas_recorridas.append(arista)
        if self._aristas_del_tramo >= len(tramo.aristas):
            self._completar_tramo(tramo)
        return arista

    def _completar_tramo(self, tramo: RouteLeg) -> None:
        """Cierra un tramo: registra la llegada y marca la entrega."""
        self._tramos_ejecutados += 1
        self._aristas_del_tramo = 0
        self.posicion = tramo.destino
        self.tramos_recorridos.append(tramo)

        entregada = self._marcar_entregada(tramo.destino)
        if entregada is not None:
            self._registrar(
                "entregar",
                f"{entregada.etiqueta} alcanzada tras {tramo.distancia_metros:.0f} m "
                f"({_saltos(len(tramo.camino) - 1)})",
            )
        elif tramo.destino == self.deposito:
            self._registrar(
                "regresar",
                f"vuelta al depósito tras {tramo.distancia_metros:.0f} m",
            )

    def _marcar_entregada(self, nodo: NodeId) -> Optional[Delivery]:
        """Marca como entregada la parada del nodo indicado, si existe."""
        for entrega in self.entregas:
            if entrega.nodo == nodo and entrega.estado is DeliveryStatus.PENDIENTE:
                entrega.estado = DeliveryStatus.ENTREGADA
                return entrega
        return None

    def ejecutar_reparto(self, max_tramos: int = 1000) -> list[RouteLeg]:
        """Ejecuta el ciclo completo hasta terminar el reparto.

        ``max_tramos`` es una salvaguarda: evita un bucle infinito si una
        condición inesperada impidiera avanzar. No debería alcanzarse nunca.
        """
        recorridos: list[RouteLeg] = []
        for _ in range(max_tramos):
            tramo = self.ejecutar_tramo()
            if tramo is None:
                break
            recorridos.append(tramo)
        return recorridos

    # ------------------------------------------------------------------ #
    # El entorno: tramos bloqueados
    # ------------------------------------------------------------------ #
    def bloquear(self, arista: EdgeRef) -> bool:
        """Marca un tramo de calle como intransitable.

        Returns:
            True si el bloqueo afecta al plan vigente, es decir si obliga a
            replanificar. Es la percepción que dispara el replanteo en el
            Módulo 3.
        """
        self.bloqueos.add(arista)
        afecta = self.plan_afectado()
        self._registrar(
            "bloquear",
            f"tramo {arista!r} bloqueado; "
            + ("afecta al recorrido planificado" if afecta else "no afecta al plan"),
        )
        return afecta

    def desbloquear(self, arista: EdgeRef) -> bool:
        """Libera un tramo bloqueado. Devuelve True si estaba bloqueado."""
        if arista not in self.bloqueos:
            return False
        self.bloqueos.discard(arista)
        self._registrar("desbloquear", f"tramo {arista!r} liberado")
        return True

    def plan_afectado(self) -> bool:
        """True si al recorrido que falta le queda alguna calle cortada.

        Del tramo en curso solo cuentan las calles **que faltan recorrer**:
        cortar una calle que el vehículo ya dejó atrás no lo obliga a nada.
        """
        return any(
            arista in self.bloqueos
            for indice, tramo in enumerate(self.tramos_pendientes)
            for arista in self.aristas_por_recorrer(tramo, en_curso=indice == 0)
        )

    def aristas_por_recorrer(
        self, tramo: RouteLeg, en_curso: bool = False
    ) -> list[EdgeRef]:
        """Calles del tramo que todavía no se recorrieron."""
        if en_curso:
            return tramo.aristas[self._aristas_del_tramo :]
        return tramo.aristas

    @property
    def aristas_pendientes(self) -> list[EdgeRef]:
        """Todas las calles que faltan recorrer, en orden.

        Del tramo en curso incluye solo las que quedan por delante. Es lo que
        el usuario puede cortar para que el corte tenga efecto.
        """
        return [
            arista
            for indice, tramo in enumerate(self.tramos_pendientes)
            for arista in self.aristas_por_recorrer(tramo, en_curso=indice == 0)
        ]

    @property
    def distancia_pendiente_m(self) -> float:
        """Distancia que falta recorrer según el plan vigente."""
        return sum(
            edge_weight(self.graph, *arista) for arista in self.aristas_pendientes
        )

    # ------------------------------------------------------------------ #
    # Utilidades internas
    # ------------------------------------------------------------------ #
    def _invalidar_plan(self) -> None:
        """Descarta el plan vigente sin tocar la posición ni lo ya recorrido."""
        self.plan = None
        self._tramos_ejecutados = 0
        self._aristas_del_tramo = 0

    def _registrar(self, accion: str, detalle: str) -> None:
        """Agrega una línea a la bitácora del agente."""
        self.bitacora.append(LogEntry(ciclo=self._ciclo, accion=accion, detalle=detalle))

    def reiniciar(self) -> None:
        """Devuelve el vehículo al depósito y deja todas las entregas pendientes.

        Conserva los puntos de entrega y los bloqueos: sirve para repetir el
        reparto sobre el mismo escenario, por ejemplo para comparar el
        recorrido con y sin un tramo cortado.
        """
        self.posicion = self.deposito
        self.distancia_recorrida_m = 0.0
        self.tramos_recorridos.clear()
        self.aristas_recorridas.clear()
        self.bitacora.clear()
        self._ciclo = 0
        for entrega in self.entregas:
            entrega.estado = DeliveryStatus.PENDIENTE
        self._invalidar_plan()
