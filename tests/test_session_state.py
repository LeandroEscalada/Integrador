"""Pruebas del estado de la sesión: zona, fases, plan, simulación y mapas.

Verifican las reglas de coherencia de la interfaz sin levantar Streamlit:

* cambiar la zona descarta lo que pertenecía al grafo anterior;
* el plan solo se muestra si corresponde al escenario actual (huella);
* la simulación usa **el mismo objeto** que el plan original;
* una fase posterior retrocede si su estado no la sostiene;
* el encuadre impuesto al generar un recorrido no se pierde en la ejecución
  siguiente por el valor viejo que informa el mapa.
"""

from __future__ import annotations

import pytest

from algoritmos.heuristics import null_heuristic
from core import planner
from core.agent import DeliveryAgent
from core.graph_manager import Zone
from core.simulator import Simulation
from views import selection
from views import session_state as ss


@pytest.fixture
def zona() -> Zone:
    return Zone("Buenos Aires - Obelisco", -34.6037, -58.3816, 1500)


@pytest.fixture
def otra_zona() -> Zone:
    return Zone("Córdoba - Centro", -31.4201, -64.1888, 1500)


def escenario(zona: Zone) -> dict:
    """Estado con la zona cargada y un escenario D + A, B, C."""
    estado: dict = {}
    ss.aplicar_zona(estado, zona)
    selection.definir_deposito(estado, "D")
    for nodo in ("A", "B", "C"):
        selection.agregar_entrega(estado, nodo)
    return estado


def planificar(estado: dict, grafo):
    plan = planner.plan_route(
        grafo,
        selection.deposito(estado),
        selection.entregas(estado),
        heuristic=null_heuristic,
        volver_al_deposito=selection.volver_al_deposito(estado),
    )
    ss.guardar_plan(estado, plan)
    return plan


def simular(estado: dict, grafo, plan) -> Simulation:
    agente = DeliveryAgent(
        grafo,
        plan.deposito,
        selection.entregas(estado),
        heuristic=null_heuristic,
        volver_al_deposito=selection.volver_al_deposito(estado),
    )
    simulacion = Simulation(agente)
    simulacion.iniciar(plan)
    ss.guardar_simulacion(estado, simulacion)
    return simulacion


# --------------------------------------------------------------------------- #
# Zona cargada
# --------------------------------------------------------------------------- #
def test_la_primera_zona_no_cuenta_como_cambio(zona):
    estado: dict = {}
    assert ss.aplicar_zona(estado, zona) is False
    assert ss.zona_cargada(estado) == zona
    assert estado[selection.CLAVE_ZONA] == zona.slug


def test_cambiar_de_zona_descarta_escenario_plan_comparacion_y_vistas(
    grafo_reparto, zona, otra_zona
):
    estado = escenario(zona)
    planificar(estado, grafo_reparto)
    estado[ss.CMP_ORIGEN] = "A"
    estado[ss.CMP_RESULTADO] = ["x"]
    ss.fijar_vista(estado, "operacion", (1.0, 2.0), 16)
    estado[ss.PREFIJO_CLICK + "operacion"] = (1.0, 2.0)

    assert ss.aplicar_zona(estado, otra_zona) is True

    assert selection.deposito(estado) is None
    assert selection.entregas(estado) == []
    assert ss.PLAN not in estado
    assert ss.CMP_ORIGEN not in estado and ss.CMP_RESULTADO not in estado
    assert ss.PREFIJO_VISTA + "operacion" not in estado
    assert ss.PREFIJO_CLICK + "operacion" not in estado
    assert estado[ss.FASE] == ss.ESCENARIO
    assert ss.zona_cargada(estado) == otra_zona


def test_volver_a_aplicar_la_misma_zona_no_descarta_nada(grafo_reparto, zona):
    estado = escenario(zona)
    plan = planificar(estado, grafo_reparto)
    assert ss.aplicar_zona(estado, zona) is False
    assert ss.plan_vigente(estado) is plan


def test_hay_trabajo_detecta_escenario_y_comparacion(zona):
    estado: dict = {}
    ss.aplicar_zona(estado, zona)
    assert ss.hay_trabajo(estado) is False
    estado[ss.CMP_ORIGEN] = 5
    assert ss.hay_trabajo(estado) is True
    estado = escenario(zona)
    assert ss.hay_trabajo(estado) is True


# --------------------------------------------------------------------------- #
# Plan original
# --------------------------------------------------------------------------- #
def test_guardar_el_plan_pasa_a_planificacion(grafo_reparto, zona):
    estado = escenario(zona)
    plan = planificar(estado, grafo_reparto)
    assert ss.fase_actual(estado) == ss.PLANIFICACION
    assert ss.plan_vigente(estado) is plan


@pytest.mark.parametrize(
    "cambio",
    [
        lambda e: selection.agregar_entrega(e, "F1"),
        lambda e: selection.quitar_entrega(e, "A"),
        lambda e: selection.definir_deposito(e, "F2"),
        lambda e: selection.definir_volver(e, False),
    ],
    ids=["agregar", "quitar", "deposito", "regreso"],
)
def test_cambiar_el_escenario_invalida_plan_y_simulacion(grafo_reparto, zona, cambio):
    estado = escenario(zona)
    plan = planificar(estado, grafo_reparto)
    simular(estado, grafo_reparto, plan)
    estado[ss.FASE] = ss.SIMULACION_EN_CURSO

    cambio(estado)

    assert ss.plan_vigente(estado) is None
    assert ss.simulacion_vigente(estado) is None
    assert ss.fase_actual(estado) == ss.ESCENARIO


def test_un_plan_con_huella_vieja_no_se_muestra(grafo_reparto, zona):
    """Aunque alguna invalidación se omitiera, la huella lo impide."""
    estado = escenario(zona)
    planificar(estado, grafo_reparto)
    # Cambio que esquiva invalidar_derivados a propósito.
    estado[selection.CLAVE_VOLVER] = False
    assert ss.plan_vigente(estado) is None
    assert ss.PLAN not in estado


def test_guardar_un_plan_nuevo_descarta_optimo_y_simulacion(grafo_reparto, zona):
    estado = escenario(zona)
    plan = planificar(estado, grafo_reparto)
    simular(estado, grafo_reparto, plan)
    estado[ss.OPTIMO] = "optimo"
    planificar(estado, grafo_reparto)
    assert ss.OPTIMO not in estado
    assert ss.SIMULACION not in estado


# --------------------------------------------------------------------------- #
# Simulación sobre el plan original
# --------------------------------------------------------------------------- #
def test_la_simulacion_usa_exactamente_el_plan_original(grafo_reparto, zona):
    estado = escenario(zona)
    plan = planificar(estado, grafo_reparto)
    simulacion = simular(estado, grafo_reparto, plan)
    assert simulacion.plan_original is plan
    assert simulacion.agent.plan is plan
    assert ss.simulacion_vigente(estado) is simulacion
    assert ss.fase_actual(estado) == ss.SIMULACION_EN_CURSO


def test_iniciar_la_simulacion_no_vuelve_a_planificar(grafo_reparto, zona, monkeypatch):
    estado = escenario(zona)
    plan = planificar(estado, grafo_reparto)

    def prohibido(*args, **kwargs):
        raise AssertionError("No debe planificarse de nuevo al iniciar.")

    monkeypatch.setattr(planner, "plan_route", prohibido)
    simulacion = simular(estado, grafo_reparto, plan)
    assert simulacion.plan_original is plan


def test_bloquear_una_calle_no_toca_el_plan_original(grafo_reparto, zona):
    """El corte cambia solo el estado de la simulación."""
    estado = escenario(zona)
    plan = planificar(estado, grafo_reparto)
    aristas_originales = list(plan.aristas)
    distancia_original = plan.distancia_total_metros
    simulacion = simular(estado, grafo_reparto, plan)

    simulacion.bloquear_tramos([("D", "A", 0), ("A", "D", 0)])

    assert ss.plan_vigente(estado) is plan
    assert plan.aristas == aristas_originales
    assert plan.distancia_total_metros == distancia_original
    assert simulacion.plan_original is plan
    # El escenario no cambió: el plan sigue siendo el vigente.
    assert estado[ss.PLAN_FIRMA] == selection.firma(estado)


def test_reiniciar_recupera_el_plan_original(grafo_reparto, zona):
    estado = escenario(zona)
    plan = planificar(estado, grafo_reparto)
    simulacion = simular(estado, grafo_reparto, plan)
    simulacion.bloquear(("F3", "F4", 0))
    simulacion.completar()

    simulacion.reiniciar()

    assert simulacion.plan_original is plan
    assert simulacion.agent.plan is plan
    assert simulacion.agent.bloqueos == set()
    assert ss.simulacion_vigente(estado) is simulacion


def test_descartar_la_simulacion_conserva_el_plan(grafo_reparto, zona):
    estado = escenario(zona)
    plan = planificar(estado, grafo_reparto)
    simular(estado, grafo_reparto, plan)
    ss.descartar_simulacion(estado)
    assert ss.simulacion_vigente(estado) is None
    assert ss.plan_vigente(estado) is plan
    assert ss.fase_actual(estado) == ss.PLANIFICACION


def test_editar_el_escenario_descarta_plan_y_simulacion(grafo_reparto, zona):
    estado = escenario(zona)
    plan = planificar(estado, grafo_reparto)
    simular(estado, grafo_reparto, plan)
    ss.pedir_confirmacion(estado, "editar")
    ss.editar_escenario(estado)
    assert ss.fase_actual(estado) == ss.ESCENARIO
    assert ss.PLAN not in estado and ss.SIMULACION not in estado
    assert ss.confirmacion_pendiente(estado) is None
    # El escenario en sí se conserva para poder editarlo.
    assert selection.entregas(estado) == ["A", "B", "C"]


# --------------------------------------------------------------------------- #
# Fases
# --------------------------------------------------------------------------- #
def test_resultados_sin_simulacion_retrocede_a_planificacion(grafo_reparto, zona):
    estado = escenario(zona)
    planificar(estado, grafo_reparto)
    ss.ir_a(estado, ss.RESULTADOS)
    assert ss.fase_actual(estado) == ss.PLANIFICACION


def test_planificacion_sin_plan_retrocede_al_escenario(zona):
    estado = escenario(zona)
    ss.ir_a(estado, ss.PLANIFICACION)
    assert ss.fase_actual(estado) == ss.ESCENARIO


def test_una_fase_desconocida_se_rechaza():
    with pytest.raises(ValueError):
        ss.ir_a({}, "otra")


def test_una_fase_corrupta_vuelve_al_escenario():
    estado = {ss.FASE: "otra"}
    assert ss.fase_actual(estado) == ss.ESCENARIO


def test_la_simulacion_de_otro_plan_se_descarta(grafo_reparto, zona):
    estado = escenario(zona)
    plan = planificar(estado, grafo_reparto)
    simular(estado, grafo_reparto, plan)
    # Se planifica de nuevo con el mismo escenario: la simulación vieja
    # corresponde a otro objeto plan y no debe seguir mostrándose.
    estado[ss.PLAN] = planner.plan_route(
        grafo_reparto, "D", ["A", "B", "C"], heuristic=null_heuristic
    )
    assert ss.simulacion_vigente(estado) is None


# --------------------------------------------------------------------------- #
# Confirmaciones y avisos
# --------------------------------------------------------------------------- #
def test_confirmacion_pendiente_y_cancelada():
    estado: dict = {}
    assert ss.confirmacion_pendiente(estado) is None
    ss.pedir_confirmacion(estado, "editar")
    assert ss.confirmacion_pendiente(estado) == "editar"
    ss.cancelar_confirmacion(estado)
    assert ss.confirmacion_pendiente(estado) is None


def test_un_aviso_sobrevive_a_las_ejecuciones_extra_del_mapa():
    """Leer el aviso no lo borra: st_folium provoca reruns sin acción del usuario."""
    estado: dict = {}
    ss.avisar(estado, "info", "hola")
    assert ss.aviso_vigente(estado) == ("info", "hola")
    assert ss.aviso_vigente(estado) == ("info", "hola")
    ss.limpiar_aviso(estado)
    assert ss.aviso_vigente(estado) is None


def test_cambiar_de_fase_borra_el_aviso():
    estado: dict = {}
    ss.avisar(estado, "info", "Calle liberada")
    ss.ir_a(estado, ss.RESULTADOS)
    assert ss.aviso_vigente(estado) is None


def test_cada_modulo_tiene_sus_propios_avisos():
    estado: dict = {}
    ss.avisar(estado, "warning", "clic lejano", modulo=ss.MODULO_COMPARADOR)
    assert ss.aviso_vigente(estado) is None
    assert ss.aviso_vigente(estado, ss.MODULO_COMPARADOR) == ("warning", "clic lejano")
    # Cambiar de fase en la operación no toca el aviso del comparador.
    ss.ir_a(estado, ss.ESCENARIO)
    assert ss.aviso_vigente(estado, ss.MODULO_COMPARADOR) is not None


# --------------------------------------------------------------------------- #
# Comparación
# --------------------------------------------------------------------------- #
def test_la_comparacion_solo_vale_con_sus_parametros():
    estado: dict = {}
    ss.guardar_comparacion(estado, ["resultado"], ("zona", "libre", 1, 2, 5))
    assert ss.comparacion_vigente(estado, ("zona", "libre", 1, 2, 5)) == ["resultado"]
    # Cambiar las repeticiones invalida la tabla anterior.
    assert ss.comparacion_vigente(estado, ("zona", "libre", 1, 2, 7)) is None


def test_sincronizar_comparacion_descarta_nodos_ajenos(grafo_reparto):
    estado = {ss.CMP_ORIGEN: "A", ss.CMP_DESTINO: 999, ss.CMP_RESULTADO: ["x"]}
    assert ss.sincronizar_comparacion(estado, grafo_reparto) is True
    assert estado[ss.CMP_ORIGEN] == "A"
    assert ss.CMP_DESTINO not in estado
    assert ss.CMP_RESULTADO not in estado
    assert ss.sincronizar_comparacion(estado, grafo_reparto) is False


# --------------------------------------------------------------------------- #
# Encuadre y clics
# --------------------------------------------------------------------------- #
def test_sin_vista_guardada_se_usa_el_centro_de_la_zona(zona):
    centro, zoom = ss.vista_guardada({}, "operacion", zona)
    assert centro == (zona.lat, zona.lon)
    assert zoom == ss.ZOOM_INICIAL


def test_cada_mapa_tiene_su_propio_encuadre(zona):
    estado: dict = {}
    ss.fijar_vista(estado, "operacion", (1.0, 2.0), 16)
    assert ss.vista_guardada(estado, "operacion", zona) == ((1.0, 2.0), 16)
    assert ss.vista_guardada(estado, "comparador", zona)[0] == (zona.lat, zona.lon)


def test_recordar_el_encuadre_que_movio_el_usuario(zona):
    estado: dict = {}
    datos = {"center": {"lat": -34.6, "lng": -58.4}, "zoom": 17}
    assert ss.recordar_vista(estado, "m", datos) is True
    assert ss.vista_guardada(estado, "m", zona) == ((-34.6, -58.4), 17)


def test_una_lectura_repetida_no_pisa_un_encuadre_impuesto(zona):
    """El mapa sigue informando su último encuadre aunque nadie lo toque."""
    estado: dict = {}
    viejo = {"center": {"lat": -34.6, "lng": -58.4}, "zoom": 15}
    ss.recordar_vista(estado, "m", viejo)
    ss.fijar_vista(estado, "m", (-34.0, -58.0), 17)  # se generó un recorrido
    assert ss.recordar_vista(estado, "m", viejo) is False
    assert ss.vista_guardada(estado, "m", zona) == ((-34.0, -58.0), 17)


def test_datos_incompletos_no_cambian_el_encuadre():
    assert ss.recordar_vista({}, "m", None) is False
    assert ss.recordar_vista({}, "m", {}) is False
    assert ss.recordar_vista({}, "m", {"zoom": 17}) is False


def test_un_clic_se_procesa_una_sola_vez_por_mapa():
    estado: dict = {}
    datos = {"last_clicked": {"lat": -34.6, "lng": -58.4}}
    assert ss.leer_click(estado, "a", datos) == (-34.6, -58.4)
    assert ss.leer_click(estado, "a", datos) is None
    # El mismo clic en otro mapa es un clic distinto.
    assert ss.leer_click(estado, "b", datos) == (-34.6, -58.4)


def test_sin_clic_no_hay_nada_que_procesar():
    assert ss.leer_click({}, "a", None) is None
    assert ss.leer_click({}, "a", {"last_clicked": None}) is None


def test_la_vista_inicial_no_sigue_al_zoom_del_usuario():
    """Mismo contenido: la vista inicial queda fija y el mapa no se remonta."""
    estado: dict = {}
    inicial = ((-34.6, -58.38), 15)
    assert ss.vista_base(estado, "m", "h1", inicial) == inicial
    # El usuario hizo zoom: su encuadre se guarda, pero la vista inicial no cambia.
    assert ss.vista_base(estado, "m", "h1", ((-34.61, -58.39), 17)) == inicial


def test_la_vista_inicial_se_actualiza_al_cambiar_el_contenido():
    estado: dict = {}
    ss.vista_base(estado, "m", "h1", ((-34.6, -58.38), 15))
    del_usuario = ((-34.61, -58.39), 17)
    assert ss.vista_base(estado, "m", "h2", del_usuario) == del_usuario


def test_un_encuadre_impuesto_reemplaza_la_vista_inicial():
    estado: dict = {}
    ss.vista_base(estado, "m", "h1", ((-34.6, -58.38), 15))
    ss.fijar_vista(estado, "m", (-34.5, -58.3), 16)
    impuesto = ((-34.5, -58.3), 16)
    assert ss.vista_base(estado, "m", "h1", impuesto) == impuesto
