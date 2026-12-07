"""Pruebas del agente de reparto (Módulo 1).

Lo que se verifica es el **estado interno** y el ciclo de decisión: que el
agente sepa dónde está, qué le falta entregar y cuándo su plan dejó de servir.
El agente no calcula caminos ni decide órdenes de visita: eso ya está probado
en ``test_planner.py`` y en ``test_algorithms.py``.
"""

from __future__ import annotations

import pytest

from algoritmos.heuristics import null_heuristic
from core.agent import DeliveryAgent
from models.delivery import DeliveryStatus


def agente(grafo, entregas=("A", "B", "C"), volver=True) -> DeliveryAgent:
    """Agente sobre el grafo de reparto, con heurística nula para simplificar."""
    return DeliveryAgent(
        grafo, "D", list(entregas), heuristic=null_heuristic,
        volver_al_deposito=volver,
    )


# --------------------------------------------------------------------------- #
# [1] Estado inicial
# --------------------------------------------------------------------------- #
def test_nace_en_el_deposito_sin_plan(grafo_reparto):
    ag = agente(grafo_reparto)
    assert ag.posicion == "D"
    assert ag.en_deposito
    assert ag.plan is None
    assert ag.distancia_recorrida_m == 0.0
    assert len(ag.pendientes) == 3
    assert not ag.completadas
    assert not ag.terminado


def test_un_deposito_inexistente_es_un_error(grafo_reparto):
    with pytest.raises(ValueError, match="depósito"):
        DeliveryAgent(grafo_reparto, "FANTASMA", heuristic=null_heuristic)


# --------------------------------------------------------------------------- #
# [2] Gestión de las entregas
# --------------------------------------------------------------------------- #
def test_no_acepta_una_entrega_en_el_deposito(grafo_reparto):
    ag = agente(grafo_reparto, entregas=())
    assert ag.agregar_entrega("D") is None
    assert not ag.entregas


def test_no_acepta_entregas_repetidas(grafo_reparto):
    ag = agente(grafo_reparto, entregas=())
    assert ag.agregar_entrega("A") is not None
    assert ag.agregar_entrega("A") is None
    assert len(ag.entregas) == 1


def test_no_acepta_un_nodo_ajeno_al_grafo(grafo_reparto):
    ag = agente(grafo_reparto, entregas=())
    assert ag.agregar_entrega("FANTASMA") is None


def test_agregar_una_entrega_invalida_el_plan(grafo_reparto):
    """El plan vigente ya no contempla el destino nuevo: hay que replanificar."""
    ag = agente(grafo_reparto, entregas=("A",))
    ag.planificar()
    assert ag.plan is not None
    ag.agregar_entrega("B")
    assert ag.plan is None


def test_quitar_una_entrega_invalida_el_plan(grafo_reparto):
    ag = agente(grafo_reparto, entregas=("A", "B"))
    ag.planificar()
    assert ag.quitar_entrega("B") is True
    assert ag.plan is None
    assert ag.quitar_entrega("B") is False


# --------------------------------------------------------------------------- #
# [3] Percepción
# --------------------------------------------------------------------------- #
def test_la_percepcion_refleja_el_estado(grafo_reparto):
    ag = agente(grafo_reparto)
    percepcion = ag.percibir()
    assert percepcion.posicion == "D"
    assert sorted(percepcion.pendientes) == ["A", "B", "C"]
    assert percepcion.bloqueos == frozenset()
    assert percepcion.objetivo_actual is None
    assert not percepcion.plan_vigente


def test_tras_planificar_la_percepcion_tiene_objetivo(grafo_reparto):
    ag = agente(grafo_reparto)
    ag.planificar()
    percepcion = ag.percibir()
    assert percepcion.plan_vigente
    assert percepcion.objetivo_actual == "A"


# --------------------------------------------------------------------------- #
# [4] Planificación
# --------------------------------------------------------------------------- #
def test_planifica_solo_con_las_entregas_pendientes(grafo_reparto):
    ag = agente(grafo_reparto)
    ag.ejecutar_tramo()  # entrega A
    plan = ag.replanificar()
    assert plan.origen == "A"
    assert sorted(plan.entregas_realizadas) == ["B", "C"]


def test_planificar_marca_las_entregas_inalcanzables(grafo_reparto_con_isla):
    ag = DeliveryAgent(
        grafo_reparto_con_isla, "D", ["A", "ISLA"], heuristic=null_heuristic
    )
    ag.planificar()
    assert [e.nodo for e in ag.inalcanzables] == ["ISLA"]
    assert [e.nodo for e in ag.pendientes] == ["A"]


# --------------------------------------------------------------------------- #
# [5] Acción y actualización del estado
# --------------------------------------------------------------------------- #
def test_ejecutar_un_tramo_actualiza_posicion_y_distancia(grafo_reparto):
    ag = agente(grafo_reparto)
    tramo = ag.ejecutar_tramo()
    assert tramo is not None
    assert ag.posicion == "A"
    assert ag.distancia_recorrida_m == pytest.approx(100.0)
    assert ag.tramos_recorridos == [tramo]


def test_ejecutar_un_tramo_marca_la_entrega(grafo_reparto):
    ag = agente(grafo_reparto)
    ag.ejecutar_tramo()
    entregada = next(e for e in ag.entregas if e.nodo == "A")
    assert entregada.estado is DeliveryStatus.ENTREGADA
    assert [e.nodo for e in ag.pendientes] == ["B", "C"]


def test_el_reparto_completo_vuelve_al_deposito(grafo_reparto):
    ag = agente(grafo_reparto)
    tramos = ag.ejecutar_reparto()
    assert len(tramos) == 4  # tres entregas más el regreso
    assert ag.terminado
    assert ag.en_deposito
    assert len(ag.completadas) == 3


def test_la_distancia_recorrida_coincide_con_la_planificada(grafo_reparto):
    """El agente no debe perder ni inventar metros al ejecutar el plan."""
    ag = agente(grafo_reparto)
    plan = ag.planificar()
    ag.ejecutar_reparto()
    assert ag.distancia_recorrida_m == pytest.approx(plan.distancia_total_metros)


def test_sin_regreso_termina_en_la_ultima_entrega(grafo_reparto):
    ag = agente(grafo_reparto, volver=False)
    ag.ejecutar_reparto()
    assert ag.terminado
    assert ag.posicion == "C"
    assert not ag.en_deposito


def test_el_reparto_terminado_no_genera_mas_tramos(grafo_reparto):
    ag = agente(grafo_reparto)
    ag.ejecutar_reparto()
    assert ag.ejecutar_tramo() is None


def test_un_agente_sin_entregas_no_hace_nada(grafo_reparto):
    ag = agente(grafo_reparto, entregas=())
    assert ag.ejecutar_reparto() == []
    assert ag.terminado
    assert ag.distancia_recorrida_m == 0.0


# --------------------------------------------------------------------------- #
# [6] El entorno: tramos bloqueados
# --------------------------------------------------------------------------- #
def test_un_bloqueo_sobre_el_plan_obliga_a_replanificar(grafo_reparto):
    ag = agente(grafo_reparto)
    ag.planificar()
    assert ag.bloquear(("D", "A", 0)) is True
    assert ag.plan_afectado()


def test_un_bloqueo_fuera_del_plan_no_afecta(grafo_reparto):
    ag = agente(grafo_reparto, entregas=("A",), volver=False)
    ag.planificar()
    assert ag.bloquear(("F3", "F4", 0)) is False
    assert not ag.plan_afectado()


def test_desbloquear_devuelve_si_estaba_bloqueado(grafo_reparto):
    ag = agente(grafo_reparto)
    ag.bloquear(("D", "A", 0))
    assert ag.desbloquear(("D", "A", 0)) is True
    assert ag.desbloquear(("D", "A", 0)) is False
    assert not ag.bloqueos


def test_un_bloqueo_a_mitad_de_camino_replanifica_sobre_la_marcha(
    grafo_reparto_una_via,
):
    """El ciclo del agente: percibe el corte, replanifica y sigue entregando."""
    ag = DeliveryAgent(
        grafo_reparto_una_via, "D", ["P2"], heuristic=null_heuristic,
        volver_al_deposito=True,
    )
    ag.planificar()
    ag.bloquear(("P2", "P3", 0))  # corta el regreso previsto
    ag.ejecutar_reparto()
    assert len(ag.completadas) == 1
    assert not ag.en_deposito  # el ciclo de mano única no deja volver
    assert any(linea.accion == "bloquear" for linea in ag.bitacora)


def test_un_bloqueo_que_aisla_una_entrega_la_marca_inalcanzable(grafo_reparto):
    ag = agente(grafo_reparto, entregas=("A", "B"), volver=False)
    ag.bloquear(("D", "A", 0))
    ag.ejecutar_reparto()
    assert [e.nodo for e in ag.completadas] == ["B"]
    assert [e.nodo for e in ag.inalcanzables] == ["A"]
    assert ag.terminado


# --------------------------------------------------------------------------- #
# [7] Bitácora y reinicio
# --------------------------------------------------------------------------- #
def test_la_bitacora_registra_el_ciclo(grafo_reparto):
    ag = agente(grafo_reparto)
    ag.ejecutar_reparto()
    acciones = [linea.accion for linea in ag.bitacora]
    assert acciones.count("planificar") == 1
    assert acciones.count("entregar") == 3
    assert acciones.count("regresar") == 1


def test_reiniciar_conserva_las_entregas_y_los_bloqueos(grafo_reparto):
    ag = agente(grafo_reparto)
    ag.bloquear(("F3", "F4", 0))
    ag.ejecutar_reparto()
    ag.reiniciar()
    assert ag.posicion == "D"
    assert ag.distancia_recorrida_m == 0.0
    assert len(ag.pendientes) == 3
    assert not ag.completadas
    assert not ag.tramos_recorridos
    assert ag.bloqueos == {("F3", "F4", 0)}
    assert ag.plan is None


def test_limpiar_entregas_borra_todo(grafo_reparto):
    ag = agente(grafo_reparto)
    ag.planificar()
    ag.limpiar_entregas()
    assert not ag.entregas
    assert ag.plan is None


# --------------------------------------------------------------------------- #
# [8] Avance calle por calle
# --------------------------------------------------------------------------- #
def test_avanzar_una_arista_mueve_una_sola_calle(grafo_reparto):
    ag = agente(grafo_reparto)
    arista = ag.avanzar_arista()
    assert arista == ("D", "A", 0)
    assert ag.posicion == "A"
    assert ag.distancia_recorrida_m == pytest.approx(100.0)
    assert ag.aristas_recorridas == [("D", "A", 0)]


def test_el_tramo_se_completa_al_recorrer_su_ultima_calle(grafo_reparto):
    """De A a B hay tres calles: la entrega se marca recién en la tercera."""
    ag = agente(grafo_reparto, entregas=("B",), volver=False)
    ag.avanzar_arista()  # D -> F1
    assert not ag.completadas
    ag.avanzar_arista()  # F1 -> B
    assert [e.nodo for e in ag.completadas] == ["B"]


def test_la_suma_de_las_calles_es_la_distancia_del_plan(grafo_reparto):
    """Avanzar calle por calle no pierde ni inventa metros."""
    ag = agente(grafo_reparto)
    plan = ag.planificar()
    while ag.avanzar_arista() is not None:
        pass
    assert ag.distancia_recorrida_m == pytest.approx(plan.distancia_total_metros)
    assert len(ag.aristas_recorridas) == sum(
        len(tramo.aristas) for tramo in plan.tramos
    )


def test_ejecutar_tramo_y_avanzar_arista_dan_el_mismo_resultado(grafo_reparto):
    por_tramos = agente(grafo_reparto)
    por_tramos.ejecutar_reparto()

    por_calles = agente(grafo_reparto)
    while por_calles.avanzar_arista() is not None:
        pass

    assert por_calles.distancia_recorrida_m == pytest.approx(
        por_tramos.distancia_recorrida_m
    )
    assert por_calles.posicion == por_tramos.posicion
    assert len(por_calles.completadas) == len(por_tramos.completadas)


def test_lo_pendiente_mas_lo_recorrido_es_el_plan_completo(grafo_reparto):
    ag = agente(grafo_reparto)
    plan = ag.planificar()
    for _ in range(3):
        ag.avanzar_arista()
    total = ag.distancia_recorrida_m + ag.distancia_pendiente_m
    assert total == pytest.approx(plan.distancia_total_metros)


def test_las_calles_pendientes_excluyen_las_ya_recorridas(grafo_reparto):
    ag = agente(grafo_reparto)
    plan = ag.planificar()
    todas = [arista for tramo in plan.tramos for arista in tramo.aristas]
    ag.avanzar_arista()
    ag.avanzar_arista()
    assert ag.aristas_pendientes == todas[2:]


def test_cortar_una_calle_ya_recorrida_no_afecta_al_plan(grafo_reparto):
    """El vehículo ya pasó por ahí: el corte no lo obliga a nada."""
    ag = agente(grafo_reparto, entregas=("C",), volver=False)
    ag.avanzar_arista()  # D -> A
    assert ag.bloquear(("D", "A", 0)) is False


def test_cortar_la_calle_que_sigue_si_afecta(grafo_reparto):
    ag = agente(grafo_reparto, entregas=("C",), volver=False)
    ag.avanzar_arista()  # D -> A
    assert ag.bloquear(("A", "F2", 0)) is True


def test_al_terminar_no_quedan_calles_pendientes(grafo_reparto):
    ag = agente(grafo_reparto)
    ag.ejecutar_reparto()
    assert ag.aristas_pendientes == []
    assert ag.distancia_pendiente_m == pytest.approx(0.0)


def test_reiniciar_borra_las_calles_recorridas(grafo_reparto):
    ag = agente(grafo_reparto)
    ag.ejecutar_reparto()
    ag.reiniciar()
    assert ag.aristas_recorridas == []


# --------------------------------------------------------------------------- #
# Plan recibido del planificador
# --------------------------------------------------------------------------- #
def test_adoptar_un_plan_no_vuelve_a_planificar(grafo_reparto, monkeypatch):
    from core import planner

    plan = planner.plan_route(grafo_reparto, "D", ["A", "B", "C"], heuristic=null_heuristic)
    ag = agente(grafo_reparto)

    def prohibido(*args, **kwargs):
        raise AssertionError("adoptar_plan no debe planificar")

    monkeypatch.setattr(planner, "plan_route", prohibido)
    assert ag.adoptar_plan(plan) is plan
    assert ag.plan is plan
    assert ag.objetivo_actual == plan.tramos[0].destino


def test_adoptar_marca_las_entregas_inalcanzables_del_plan(grafo_reparto_con_isla):
    from core import planner

    plan = planner.plan_route(
        grafo_reparto_con_isla, "D", ["A", "ISLA"], heuristic=null_heuristic
    )
    ag = DeliveryAgent(
        grafo_reparto_con_isla, "D", ["A", "ISLA"], heuristic=null_heuristic
    )
    ag.adoptar_plan(plan)
    assert [e.nodo for e in ag.inalcanzables] == ["ISLA"]


@pytest.mark.parametrize(
    "entregas_plan, deposito",
    [(["A", "B"], "D"), (["A", "B", "C"], "A")],
    ids=["otras-entregas", "otro-deposito"],
)
def test_adoptar_un_plan_ajeno_es_un_error(grafo_reparto, entregas_plan, deposito):
    from core import planner

    plan = planner.plan_route(grafo_reparto, deposito, entregas_plan, heuristic=null_heuristic)
    with pytest.raises(ValueError):
        agente(grafo_reparto).adoptar_plan(plan)


def test_los_nombres_aparecen_en_la_bitacora(grafo_reparto):
    ag = DeliveryAgent(
        grafo_reparto, "D", ["A"], heuristic=null_heuristic,
        nombres={"A": "Entrega A"},
    )
    ag.ejecutar_reparto()
    assert any("Entrega A alcanzada" in linea.detalle for linea in ag.bitacora)
