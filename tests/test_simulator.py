"""Pruebas de la simulación del reparto (Módulo 3).

Lo que se verifica acá es el **paso del tiempo**: que el vehículo avance calle
por calle sin perder ni inventar metros, que un corte en pleno reparto se
detecte y dispare la replanificación desde la posición actual, y que la
comparación contra la planificación original mida lo que dice medir.

La búsqueda de caminos y el orden de las visitas ya están probados en
``test_algorithms.py`` y ``test_planner.py``: no se repiten.
"""

from __future__ import annotations

import pytest

from algoritmos.heuristics import null_heuristic
from core.agent import DeliveryAgent
from core.simulator import Simulation, SimulationStatus
from tests.conftest import (
    REPARTO_DISTANCIA_VECINO_CON_REGRESO,
)

ENTREGAS = ["A", "B", "C"]


def simulacion(grafo, entregas=ENTREGAS, volver=True) -> Simulation:
    """Simulación sobre el grafo de reparto, con heurística nula."""
    agente = DeliveryAgent(
        grafo, "D", list(entregas), heuristic=null_heuristic,
        volver_al_deposito=volver,
    )
    return Simulation(agente)


# --------------------------------------------------------------------------- #
# [1] Estado inicial
# --------------------------------------------------------------------------- #
def test_nace_sin_iniciar(grafo_reparto):
    sim = simulacion(grafo_reparto)
    assert sim.estado is SimulationStatus.SIN_INICIAR
    assert sim.plan_original is None
    assert sim.historial == []
    assert sim.distancia_recorrida_m == 0.0


def test_iniciar_guarda_el_plan_original(grafo_reparto):
    sim = simulacion(grafo_reparto)
    plan = sim.iniciar()
    assert sim.plan_original is plan
    assert sim.estado is SimulationStatus.EN_RUTA
    assert plan.distancia_total_metros == pytest.approx(
        REPARTO_DISTANCIA_VECINO_CON_REGRESO
    )


def test_el_plan_original_no_cambia_al_replanificar(grafo_reparto):
    """Es la vara contra la que se mide el costo de los cortes."""
    sim = simulacion(grafo_reparto)
    original = sim.iniciar()
    distancia_original = original.distancia_total_metros
    sim.avanzar_paso()
    sim.bloquear(("A", "F2", 0))
    assert sim.plan_original is original
    assert sim.plan_original.distancia_total_metros == distancia_original


# --------------------------------------------------------------------------- #
# [2] Avance del vehículo
# --------------------------------------------------------------------------- #
def test_avanzar_planifica_solo_si_hace_falta(grafo_reparto):
    """El primer paso arranca la simulación sin pedirlo explícitamente."""
    sim = simulacion(grafo_reparto)
    paso = sim.avanzar_paso()
    assert paso is not None
    assert sim.plan_original is not None


def test_un_paso_recorre_una_sola_calle(grafo_reparto):
    sim = simulacion(grafo_reparto)
    sim.iniciar()
    paso = sim.avanzar_paso()
    assert paso.arista == ("D", "A", 0)
    assert paso.distancia_metros == pytest.approx(100.0)
    assert paso.posicion == "A"
    assert sim.distancia_recorrida_m == pytest.approx(100.0)


def test_el_paso_informa_la_entrega_realizada(grafo_reparto):
    sim = simulacion(grafo_reparto)
    paso = sim.avanzar_paso()  # D -> A es un tramo completo
    assert paso.entrega == "A"
    assert len(sim.agent.completadas) == 1


def test_un_paso_intermedio_no_informa_entrega(grafo_reparto):
    """De A a B hay que pasar por D y F1: solo la llegada es una entrega."""
    sim = simulacion(grafo_reparto)
    sim.avanzar_paso()  # D -> A, entrega
    paso = sim.avanzar_paso()  # A -> D, intermedio
    assert paso.entrega is None
    assert paso.posicion == "D"


def test_avanzar_hasta_parada_se_detiene_en_la_entrega(grafo_reparto):
    sim = simulacion(grafo_reparto)
    sim.avanzar_paso()  # entrega A
    pasos = sim.avanzar_hasta_parada()
    assert pasos[-1].entrega == "B"
    assert all(paso.entrega is None for paso in pasos[:-1])
    assert sim.posicion == "B"


def test_completar_recorre_todo_el_reparto(grafo_reparto):
    sim = simulacion(grafo_reparto)
    sim.iniciar()
    pasos = sim.completar()
    assert sim.estado is SimulationStatus.TERMINADA
    assert sim.agent.en_deposito
    assert len(sim.agent.completadas) == 3
    assert len(pasos) == len(sim.historial)


def test_la_distancia_recorrida_coincide_con_la_planificada(grafo_reparto):
    """Sin cortes, el vehículo recorre exactamente lo planificado."""
    sim = simulacion(grafo_reparto)
    plan = sim.iniciar()
    sim.completar()
    assert sim.distancia_recorrida_m == pytest.approx(plan.distancia_total_metros)
    assert sim.distancia_pendiente_m == pytest.approx(0.0)


def test_la_suma_de_los_pasos_es_la_distancia_recorrida(grafo_reparto):
    sim = simulacion(grafo_reparto)
    sim.completar()
    assert sum(paso.distancia_metros for paso in sim.historial) == pytest.approx(
        sim.distancia_recorrida_m
    )


def test_al_terminar_no_hay_mas_pasos(grafo_reparto):
    sim = simulacion(grafo_reparto)
    sim.completar()
    assert sim.avanzar_paso() is None


# --------------------------------------------------------------------------- #
# [3] Progreso
# --------------------------------------------------------------------------- #
def test_el_progreso_va_de_cero_a_uno(grafo_reparto):
    sim = simulacion(grafo_reparto)
    sim.iniciar()
    assert sim.progreso == pytest.approx(0.0)
    sim.avanzar_paso()
    assert 0.0 < sim.progreso < 1.0
    sim.completar()
    assert sim.progreso == pytest.approx(1.0)


def test_el_progreso_de_un_reparto_vacio_es_total(grafo_reparto):
    sim = simulacion(grafo_reparto, entregas=[])
    sim.iniciar()
    assert sim.estado is SimulationStatus.TERMINADA
    assert sim.progreso == pytest.approx(1.0)


# --------------------------------------------------------------------------- #
# [4] Cortes de calle
# --------------------------------------------------------------------------- #
def test_cortar_una_calle_del_recorrido_replanifica(grafo_reparto_una_via):
    sim = Simulation(
        DeliveryAgent(
            grafo_reparto_una_via, "D", ["P2"], heuristic=null_heuristic,
            volver_al_deposito=True,
        )
    )
    sim.iniciar()
    resultado = sim.bloquear(("D", "P1", 0))
    assert resultado.afectaba
    assert resultado.replanifico
    assert not resultado.ya_estaba


def test_cortar_una_calle_fuera_del_recorrido_no_replanifica(grafo_reparto):
    sim = simulacion(grafo_reparto, entregas=["A"], volver=False)
    sim.iniciar()
    resultado = sim.bloquear(("F3", "F4", 0))
    assert not resultado.afectaba
    assert not resultado.replanifico
    assert resultado.sobrecosto_m == pytest.approx(0.0)


def test_cortar_dos_veces_la_misma_calle_no_hace_nada(grafo_reparto):
    sim = simulacion(grafo_reparto)
    sim.iniciar()
    sim.bloquear(("D", "A", 0))
    repetido = sim.bloquear(("D", "A", 0))
    assert repetido.ya_estaba
    assert not repetido.replanifico
    assert sim.cortes_aplicados == 1


def test_cortar_una_calle_ya_recorrida_no_afecta(grafo_reparto):
    """El vehículo ya pasó: cortar atrás suyo no lo obliga a nada."""
    sim = simulacion(grafo_reparto, entregas=["C"], volver=False)
    sim.iniciar()
    sim.avanzar_paso()  # D -> A
    resultado = sim.bloquear(("D", "A", 0))
    assert not resultado.afectaba


def test_un_corte_que_aisla_una_entrega_la_informa(grafo_reparto):
    """La cadena es lineal: cortar D -> A parte la red en dos."""
    sim = simulacion(grafo_reparto, entregas=["A", "B"], volver=False)
    sim.iniciar()
    resultado = sim.bloquear(("D", "A", 0))
    assert resultado.nuevas_inalcanzables == ["A"]
    assert [e.nodo for e in sim.agent.inalcanzables] == ["A"]


def test_el_corte_mide_su_propio_sobrecosto(grafo_reparto_una_via):
    """D -> P1 -> P2 es el camino corto; sin él hay que dar toda la vuelta."""
    sim = Simulation(
        DeliveryAgent(
            grafo_reparto_una_via, "D", ["P2"], heuristic=null_heuristic,
            volver_al_deposito=False,
        )
    )
    sim.iniciar()
    antes = sim.distancia_pendiente_m
    resultado = sim.bloquear(("P1", "P2", 0))
    assert resultado.distancia_prevista_antes_m == pytest.approx(antes)
    # Sin P1 -> P2 no queda ningún camino a P2 en el ciclo de mano única.
    assert resultado.nuevas_inalcanzables == ["P2"]


def test_liberar_una_calle_devuelve_la_entrega_a_pendiente(grafo_reparto):
    """Un corte que se levanta no debe perder la entrega para siempre."""
    sim = simulacion(grafo_reparto, entregas=["A"], volver=False)
    sim.iniciar()
    sim.bloquear(("D", "A", 0))
    assert len(sim.agent.inalcanzables) == 1

    assert sim.desbloquear(("D", "A", 0)) is True
    assert not sim.agent.inalcanzables
    assert len(sim.agent.pendientes) == 1
    assert sim.distancia_pendiente_m == pytest.approx(100.0)


def test_liberar_una_calle_que_no_estaba_cortada(grafo_reparto):
    sim = simulacion(grafo_reparto)
    sim.iniciar()
    assert sim.desbloquear(("D", "A", 0)) is False


def test_el_vehiculo_nunca_recorre_una_calle_cortada(grafo_reparto):
    sim = simulacion(grafo_reparto)
    sim.iniciar()
    sim.bloquear(("A", "F2", 0))
    sim.completar()
    assert ("A", "F2", 0) not in sim.agent.aristas_recorridas


# --------------------------------------------------------------------------- #
# [5] Comparación contra la planificación original
# --------------------------------------------------------------------------- #
def test_sin_cortes_no_hay_sobrecosto(grafo_reparto):
    sim = simulacion(grafo_reparto)
    sim.iniciar()
    sim.completar()
    resumen = sim.resumen()
    assert resumen.sobrecosto_m == pytest.approx(0.0)
    assert resumen.sobrecosto_pct == pytest.approx(0.0)
    assert resumen.cortes_aplicados == 0
    assert resumen.replanificaciones == 0


def test_el_resumen_cuenta_cortes_y_replanificaciones(grafo_reparto):
    sim = simulacion(grafo_reparto)
    sim.iniciar()
    sim.bloquear(("F3", "F4", 0))  # fuera del primer tramo, pero en el recorrido
    sim.bloquear(("F3", "F4", 0))  # repetido: no cuenta
    resumen = sim.resumen()
    assert resumen.cortes_aplicados == 1


def test_el_resumen_informa_el_estado_de_las_entregas(grafo_reparto):
    sim = simulacion(grafo_reparto, entregas=["A", "B"], volver=False)
    sim.iniciar()
    sim.bloquear(("D", "A", 0))
    sim.completar()
    resumen = sim.resumen()
    assert resumen.entregas_totales == 2
    assert resumen.entregas_completadas == 1
    assert resumen.entregas_inalcanzables == 1


def test_el_sobrecosto_es_none_sin_plan_original(grafo_reparto):
    """Sin haber iniciado no hay con qué comparar."""
    sim = simulacion(grafo_reparto)
    assert sim.resumen().sobrecosto_pct is None


# --------------------------------------------------------------------------- #
# [6] Reinicio
# --------------------------------------------------------------------------- #
def test_reiniciar_devuelve_todo_al_punto_de_partida(grafo_reparto):
    sim = simulacion(grafo_reparto)
    original = sim.iniciar()
    sim.bloquear(("F3", "F4", 0))
    sim.completar()
    sim.reiniciar()
    # Queda lista para repetir la corrida con el mismo plan original.
    assert sim.estado is SimulationStatus.EN_RUTA
    assert sim.plan_original is original
    assert sim.agent.plan is original
    assert sim.historial == []
    assert sim.cortes_aplicados == 0
    assert sim.replanificaciones == 0
    assert sim.distancia_recorrida_m == 0.0
    assert sim.agent.en_deposito
    # Los cortes se levantan: el plan original se calculó sin ellos, y
    # conservarlos dejaría a la corrida inconsistente con su referencia.
    assert sim.agent.bloqueos == set()
    assert all(e.pendiente for e in sim.agent.entregas)


# --------------------------------------------------------------------------- #
# [7] Plan recibido, cortes de doble mano y resumen
# --------------------------------------------------------------------------- #
def test_iniciar_con_un_plan_lo_adopta_sin_replanificar(grafo_reparto):
    from core import planner

    plan = planner.plan_route(grafo_reparto, "D", ENTREGAS, heuristic=null_heuristic)
    sim = simulacion(grafo_reparto)
    assert sim.iniciar(plan) is plan
    assert sim.plan_original is plan
    assert sim.agent.plan is plan
    # Una sola línea de planificación: la del plan recibido.
    acciones = [linea.accion for linea in sim.agent.bitacora]
    assert acciones == ["planificar"]
    assert "plan inicial recibido" in sim.agent.bitacora[0].detalle


def test_la_simulacion_con_plan_recibido_recorre_lo_planificado(grafo_reparto):
    from core import planner

    plan = planner.plan_route(grafo_reparto, "D", ENTREGAS, heuristic=null_heuristic)
    sim = simulacion(grafo_reparto)
    sim.iniciar(plan)
    sim.completar()
    assert sim.agent.aristas_recorridas == plan.aristas
    assert sim.distancia_recorrida_m == pytest.approx(plan.distancia_total_metros)


def test_cortar_los_dos_sentidos_replanifica_una_sola_vez(grafo_reparto):
    sim = simulacion(grafo_reparto)
    sim.iniciar()
    resultado = sim.bloquear_tramos([("D", "A", 0), ("A", "D", 0)])
    assert resultado.afectaba and resultado.replanifico
    assert resultado.aristas == (("D", "A", 0), ("A", "D", 0))
    assert sim.cortes_aplicados == 1
    assert sim.replanificaciones == 1
    assert sim.agent.bloqueos == {("D", "A", 0), ("A", "D", 0)}
    assert sim.registro_cortes == [resultado]


def test_cortar_sin_aristas_es_un_error(grafo_reparto):
    sim = simulacion(grafo_reparto)
    sim.iniciar()
    with pytest.raises(ValueError):
        sim.bloquear_tramos([])


def test_liberar_los_dos_sentidos_replanifica_una_sola_vez(grafo_reparto):
    sim = simulacion(grafo_reparto)
    sim.iniciar()
    sim.bloquear_tramos([("D", "A", 0), ("A", "D", 0)])
    assert sim.desbloquear_tramos([("D", "A", 0), ("A", "D", 0)]) is True
    assert sim.agent.bloqueos == set()
    assert sim.replanificaciones == 2


def test_el_registro_distingue_cortes_que_afectan_de_los_que_no(grafo_reparto):
    # Sin regreso el recorrido termina en C: la calle C -> F4 no se usa.
    sim = simulacion(grafo_reparto, volver=False)
    sim.iniciar()
    ajeno = sim.bloquear(("C", "F4", 0))
    propio = sim.bloquear(("F3", "F4", 0))
    assert [c.afectaba for c in sim.registro_cortes] == [False, True]
    assert ajeno.replanifico is False and propio.replanifico is True


def test_el_resumen_distingue_recorrido_de_total_previsto(grafo_reparto):
    sim = simulacion(grafo_reparto)
    plan = sim.iniciar()
    sim.avanzar_hasta_parada()
    resumen = sim.resumen()
    assert resumen.terminada is False
    assert resumen.distancia_recorrida_m < resumen.distancia_total_prevista_m
    assert resumen.distancia_total_prevista_m == pytest.approx(
        plan.distancia_total_metros
    )
    assert resumen.reparto_completo is False


def test_un_reparto_terminado_sin_cortes_es_completo(grafo_reparto):
    sim = simulacion(grafo_reparto)
    sim.iniciar()
    sim.completar()
    resumen = sim.resumen()
    assert resumen.terminada and resumen.reparto_completo
    assert resumen.comparable
    assert resumen.entregas_pendientes == 0


def test_una_entrega_aislada_por_un_corte_vuelve_no_comparable(grafo_reparto):
    """Menos entregas = menos metros, pero eso no es un ahorro."""
    sim = simulacion(grafo_reparto)
    sim.iniciar()
    sim.bloquear_tramos([("F4", "C", 0)])
    sim.completar()
    resumen = sim.resumen()
    assert resumen.entregas_inalcanzables == 1
    assert resumen.sobrecosto_m < 0
    assert resumen.comparable is False
    assert resumen.reparto_completo is False
