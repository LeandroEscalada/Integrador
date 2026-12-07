"""Simulación del desplazamiento, bloqueos y replanificación (Módulo 3).

Dirige el avance del vehículo sobre el recorrido que planificó el Módulo 1 y
permite cortar calles **mientras el reparto está en curso**.

El simulador no planifica ni busca caminos: pide al agente que avance y que
replanifique. Lo suyo es el **tiempo** (paso a paso, parada a parada, de
corrido), el **registro** de lo que efectivamente ocurrió y la **comparación**
contra la planificación original, que es lo que permite responder la pregunta
del enunciado: ¿cuánto costó el corte?

La decisión de diseño central: cuando un corte afecta al recorrido pendiente,
el simulador **replanifica de inmediato** en lugar de dejar que el vehículo
avance hasta chocarse con la calle cortada. Es lo que haría un sistema de
navegación real, que conoce el corte apenas se informa.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, Sequence

from core.agent import DeliveryAgent
from models.delivery import DeliveryStatus, RoutePlan
from models.search_result import EdgeRef, NodeId


class SimulationStatus(str, Enum):
    """Situación de la simulación."""

    SIN_INICIAR = "sin iniciar"
    EN_RUTA = "en ruta"
    TERMINADA = "terminada"


@dataclass(frozen=True)
class SimulationStep:
    """Una calle recorrida por el vehículo.

    Attributes:
        arista: Calle recorrida, como ``(origen, destino, clave)``.
        distancia_metros: Longitud de esa calle.
        posicion: Dónde quedó el vehículo al terminar el paso.
        entrega: Nodo de la entrega realizada en este paso, si hubo alguna.
        parada: True si el paso completó un tramo del plan, es decir si el
            vehículo **llegó** a una parada. No alcanza con estar parado sobre
            el depósito: el recorrido puede atravesarlo de paso camino a otra
            entrega, y eso no es una llegada.
        en_deposito: True si el paso terminó sobre el depósito, de paso o no.
    """

    arista: EdgeRef
    distancia_metros: float
    posicion: NodeId
    entrega: Optional[NodeId] = None
    parada: bool = False
    en_deposito: bool = False


@dataclass(frozen=True)
class BlockOutcome:
    """Consecuencia de cortar una calle.

    Una calle de doble mano son dos aristas (una por sentido): por eso un
    corte puede abarcar varias aristas, que se aplican juntas y provocan **una
    sola** replanificación.

    Attributes:
        aristas: Aristas cortadas en esta operación.
        ya_estaba: True si todas esas aristas ya estaban cortadas.
        afectaba: True si alguna formaba parte del recorrido pendiente.
        replanifico: True si el agente recalculó el recorrido.
        distancia_prevista_antes_m: Distancia total prevista antes del corte.
        distancia_prevista_despues_m: Distancia total prevista después.
        nuevas_inalcanzables: Entregas que el corte dejó sin camino posible.
    """

    aristas: tuple[EdgeRef, ...]
    ya_estaba: bool
    afectaba: bool
    replanifico: bool
    distancia_prevista_antes_m: float
    distancia_prevista_despues_m: float
    nuevas_inalcanzables: list[NodeId] = field(default_factory=list)

    @property
    def arista(self) -> EdgeRef:
        """Primera arista cortada (la que eligió el usuario)."""
        return self.aristas[0]

    @property
    def sobrecosto_m(self) -> float:
        """Cambio de la distancia total prevista que provocó el corte."""
        return self.distancia_prevista_despues_m - self.distancia_prevista_antes_m

    @property
    def sobrecosto_pct(self) -> Optional[float]:
        """Porcentaje de cambio, o None si no había distancia con que comparar."""
        if self.distancia_prevista_antes_m <= 0:
            return None
        return 100.0 * self.sobrecosto_m / self.distancia_prevista_antes_m


@dataclass(frozen=True)
class SimulationSummary:
    """Comparación entre lo planificado al inicio y lo que realmente pasó.

    Distingue tres distancias que es fácil confundir:

    * ``distancia_plan_original_m``: lo que se planificó antes de arrancar.
    * ``distancia_recorrida_m``: lo que el vehículo **ya** recorrió.
    * ``distancia_total_prevista_m``: lo recorrido más lo que falta según el
      plan vigente. Solo al terminar coincide con lo efectivamente recorrido;
      mientras haya tramos pendientes es una **previsión**, no un hecho.
    """

    distancia_plan_original_m: float
    distancia_recorrida_m: float
    distancia_pendiente_m: float
    entregas_totales: int
    entregas_completadas: int
    entregas_inalcanzables: int
    cortes_aplicados: int
    replanificaciones: int
    inalcanzables_plan_original: int = 0
    terminada: bool = False
    vuelve_al_deposito: bool = False
    en_deposito: bool = False

    @property
    def distancia_total_prevista_m(self) -> float:
        """Lo recorrido más lo que falta según el plan vigente."""
        return self.distancia_recorrida_m + self.distancia_pendiente_m

    @property
    def sobrecosto_m(self) -> float:
        """Diferencia contra la planificación original."""
        return self.distancia_total_prevista_m - self.distancia_plan_original_m

    @property
    def sobrecosto_pct(self) -> Optional[float]:
        """Porcentaje de aumento sobre el plan original."""
        if self.distancia_plan_original_m <= 0:
            return None
        return 100.0 * self.sobrecosto_m / self.distancia_plan_original_m

    @property
    def comparable(self) -> bool:
        """True si la distancia puede compararse contra el plan original.

        Solo es comparable si se visitan las mismas entregas que preveía el
        plan original. Si un corte dejó entregas inalcanzables, el recorrido
        puede salir **más corto** simplemente porque hay menos entregas que
        hacer: leer esa diferencia como un ahorro sería un error.
        """
        return self.entregas_inalcanzables == self.inalcanzables_plan_original

    @property
    def entregas_pendientes(self) -> int:
        """Entregas que todavía no se realizaron ni se descartaron."""
        return (
            self.entregas_totales
            - self.entregas_completadas
            - self.entregas_inalcanzables
        )

    @property
    def reparto_completo(self) -> bool:
        """True si el reparto terminó con **todas** las entregas realizadas."""
        return (
            self.terminada
            and self.entregas_completadas == self.entregas_totales
            and (self.en_deposito or not self.vuelve_al_deposito)
        )


class Simulation:
    """Avance del vehículo sobre el recorrido, con cortes de calle en vivo."""

    def __init__(self, agent: DeliveryAgent) -> None:
        self.agent = agent
        self.plan_original: Optional[RoutePlan] = None
        self.historial: list[SimulationStep] = []
        self.cortes_aplicados = 0
        self.replanificaciones = 0
        # Cada corte efectivo con su consecuencia: permite mostrar cuáles
        # obligaron a replanificar y cuáles no afectaban al recorrido.
        self.registro_cortes: list[BlockOutcome] = []

    # ------------------------------------------------------------------ #
    # Estado
    # ------------------------------------------------------------------ #
    @property
    def estado(self) -> SimulationStatus:
        """Situación actual de la simulación."""
        if self.plan_original is None:
            return SimulationStatus.SIN_INICIAR
        if self.agent.tramos_pendientes:
            return SimulationStatus.EN_RUTA
        return SimulationStatus.TERMINADA

    @property
    def posicion(self) -> NodeId:
        """Dónde está el vehículo."""
        return self.agent.posicion

    @property
    def distancia_recorrida_m(self) -> float:
        """Metros efectivamente recorridos."""
        return self.agent.distancia_recorrida_m

    @property
    def distancia_pendiente_m(self) -> float:
        """Metros que faltan según el plan vigente."""
        return self.agent.distancia_pendiente_m

    @property
    def progreso(self) -> float:
        """Fracción del recorrido ya cubierta, entre 0 y 1."""
        total = self.distancia_recorrida_m + self.distancia_pendiente_m
        if total <= 0:
            return 1.0 if self.estado is SimulationStatus.TERMINADA else 0.0
        return self.distancia_recorrida_m / total

    def resumen(self) -> SimulationSummary:
        """Compara la planificación original contra lo que realmente ocurrió."""
        original = self.plan_original
        return SimulationSummary(
            distancia_plan_original_m=(
                original.distancia_total_metros if original is not None else 0.0
            ),
            distancia_recorrida_m=self.distancia_recorrida_m,
            distancia_pendiente_m=self.distancia_pendiente_m,
            entregas_totales=len(self.agent.entregas),
            entregas_completadas=len(self.agent.completadas),
            entregas_inalcanzables=len(self.agent.inalcanzables),
            cortes_aplicados=self.cortes_aplicados,
            replanificaciones=self.replanificaciones,
            inalcanzables_plan_original=(
                len(original.inalcanzables) if original is not None else 0
            ),
            terminada=self.estado is SimulationStatus.TERMINADA,
            vuelve_al_deposito=self.agent.volver_al_deposito,
            en_deposito=self.agent.en_deposito,
        )

    # ------------------------------------------------------------------ #
    # Avance
    # ------------------------------------------------------------------ #
    def iniciar(self, plan: Optional[RoutePlan] = None) -> RoutePlan:
        """Fija el plan original y deja al vehículo listo para arrancar.

        Si se recibe ``plan`` (el recorrido que ya se calculó y se mostró al
        usuario), el agente lo **adopta sin volver a planificar**: la
        simulación ejecuta exactamente ese recorrido y no uno recalculado. Sin
        ``plan``, el agente planifica por su cuenta.

        El plan original no vuelve a tocarse: es la vara contra la que se mide
        el costo de los cortes que aparezcan después.
        """
        if plan is None:
            plan = self.agent.planificar()
        else:
            self.agent.adoptar_plan(plan)
        self.plan_original = plan
        return plan

    def avanzar_paso(self) -> Optional[SimulationStep]:
        """Recorre una calle. Devuelve None si el reparto terminó."""
        if self.plan_original is None:
            self.iniciar()

        completadas_antes = len(self.agent.completadas)
        tramos_antes = len(self.agent.tramos_recorridos)
        recorrido_antes = self.agent.distancia_recorrida_m
        arista = self.agent.avanzar_arista()
        if arista is None:
            return None

        entrega = None
        if len(self.agent.completadas) > completadas_antes:
            entrega = self.agent.completadas[-1].nodo

        paso = SimulationStep(
            arista=arista,
            distancia_metros=self.agent.distancia_recorrida_m - recorrido_antes,
            posicion=self.agent.posicion,
            entrega=entrega,
            parada=len(self.agent.tramos_recorridos) > tramos_antes,
            en_deposito=self.agent.posicion == self.agent.deposito,
        )
        self.historial.append(paso)
        return paso

    def avanzar_hasta_parada(self, max_pasos: int = 10_000) -> list[SimulationStep]:
        """Avanza hasta **llegar** a la próxima parada del recorrido.

        Atravesar el depósito camino a otra entrega no es llegar: la parada es
        haber completado un tramo del plan.
        """
        pasos: list[SimulationStep] = []
        for _ in range(max_pasos):
            paso = self.avanzar_paso()
            if paso is None:
                break
            pasos.append(paso)
            if paso.parada:
                break
        return pasos

    def completar(self, max_pasos: int = 10_000) -> list[SimulationStep]:
        """Ejecuta el reparto completo de corrido."""
        pasos: list[SimulationStep] = []
        for _ in range(max_pasos):
            paso = self.avanzar_paso()
            if paso is None:
                break
            pasos.append(paso)
        return pasos

    # ------------------------------------------------------------------ #
    # Cortes de calle
    # ------------------------------------------------------------------ #
    def bloquear(self, arista: EdgeRef) -> BlockOutcome:
        """Corta una sola arista. Ver :meth:`bloquear_tramos`."""
        return self.bloquear_tramos([arista])

    def bloquear_tramos(self, aristas: Sequence[EdgeRef]) -> BlockOutcome:
        """Corta una o varias aristas y, si hace falta, replanifica una vez.

        Se replanifica **en el momento** del corte, no cuando el vehículo
        llegue a la calle cortada: un sistema de navegación conoce el corte
        apenas se informa y no tiene por qué mandar al vehículo hacia allí.

        El corte modifica solo el estado de la simulación (los bloqueos del
        agente): el grafo y el plan original quedan intactos.

        Raises:
            ValueError: Si no se indica ninguna arista.
        """
        if not aristas:
            raise ValueError("Hay que indicar al menos una arista para cortar.")
        todas = tuple(aristas)
        nuevas_aristas = [a for a in todas if a not in self.agent.bloqueos]
        antes = self.distancia_recorrida_m + self.distancia_pendiente_m

        if not nuevas_aristas:
            return BlockOutcome(
                aristas=todas,
                ya_estaba=True,
                afectaba=False,
                replanifico=False,
                distancia_prevista_antes_m=antes,
                distancia_prevista_despues_m=antes,
            )

        inalcanzables_antes = {entrega.nodo for entrega in self.agent.inalcanzables}
        afectaba = False
        for arista in nuevas_aristas:
            afectaba = self.agent.bloquear(arista) or afectaba
        self.cortes_aplicados += 1

        if afectaba:
            self.agent.replanificar()
            self.replanificaciones += 1

        nuevas = [
            entrega.nodo
            for entrega in self.agent.inalcanzables
            if entrega.nodo not in inalcanzables_antes
        ]
        resultado = BlockOutcome(
            aristas=todas,
            ya_estaba=False,
            afectaba=afectaba,
            replanifico=afectaba,
            distancia_prevista_antes_m=antes,
            distancia_prevista_despues_m=(
                self.distancia_recorrida_m + self.distancia_pendiente_m
            ),
            nuevas_inalcanzables=nuevas,
        )
        self.registro_cortes.append(resultado)
        return resultado

    def desbloquear(self, arista: EdgeRef) -> bool:
        """Libera una arista cortada. Ver :meth:`desbloquear_tramos`."""
        return self.desbloquear_tramos([arista])

    def desbloquear_tramos(self, aristas: Sequence[EdgeRef]) -> bool:
        """Libera aristas cortadas y replanifica una vez.

        Se replanifica siempre: liberar una calle puede abrir un camino más
        corto, y puede volver alcanzable una entrega ya descartada.

        Returns:
            True si alguna de las aristas estaba cortada.
        """
        liberadas = [a for a in aristas if self.agent.desbloquear(a)]
        if not liberadas:
            return False
        # Una entrega descartada por un corte vuelve a estar pendiente cuando
        # la calle se libera: lo contrario la perdería para siempre.
        for entrega in self.agent.inalcanzables:
            entrega.estado = DeliveryStatus.PENDIENTE
        self.agent.replanificar()
        self.replanificaciones += 1
        return True

    def reiniciar(self) -> None:
        """Repite la simulación desde cero **con el mismo plan original**.

        El vehículo vuelve al depósito, todas las entregas quedan pendientes,
        se levantan los cortes y se borran los contadores. Se levantan los
        cortes porque el plan original se calculó sin ellos: conservarlos
        haría que la nueva corrida arrancara con un plan inconsistente con su
        propia referencia. El plan original no se recalcula: se vuelve a
        adoptar el mismo objeto, de modo que la referencia experimental es
        idéntica entre corridas.
        """
        original = self.plan_original
        self.agent.reiniciar()
        self.agent.bloqueos.clear()
        self.historial.clear()
        self.cortes_aplicados = 0
        self.replanificaciones = 0
        self.registro_cortes.clear()
        self.plan_original = None
        if original is not None:
            self.iniciar(original)
