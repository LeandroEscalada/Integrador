"""Pruebas de las reglas de diseño de la interfaz (entradas y salidas).

Cubren prevención de errores (qué hará el próximo clic, confirmaciones,
reinicio del modo de reubicación), retroalimentación (mensajes con los valores
reales), interpretación de resultados (reparto incompleto o sin regreso) y las
ayudas visuales que no dependen del color (flechas, símbolos y leyendas).
No levantan Streamlit.
"""

from __future__ import annotations

import folium
import pytest

from algoritmos.heuristics import null_heuristic
from core import graph_manager as gm
from core import planner
from core.agent import DeliveryAgent
from core.metrics import AlgorithmBenchmark
from core.simulator import Simulation, SimulationSummary
from views import comparison, operation, planning, results, selection, shared
from views import map_components as mc
from views import session_state as ss
from views import simulation as sim_view
from views import zone_preview


# --------------------------------------------------------------------------- #
# Formato de números
# --------------------------------------------------------------------------- #
def test_los_numeros_usan_coma_decimal_y_punto_de_miles():
    assert shared.numero(1234.5, 1) == "1.234,5"
    assert shared.numero(20, 1, signo=True) == "+20,0"
    assert shared.metros(25369.2) == "25.369 m"
    assert shared.kilometros(6470) == "6,47 km"


# --------------------------------------------------------------------------- #
# Escenario: prevención de errores
# --------------------------------------------------------------------------- #
def test_se_sabe_que_hara_el_proximo_clic():
    estado: dict = {}
    assert selection.accion_proximo_clic(estado) == "seleccionar el depósito"
    selection.definir_deposito(estado, 1)
    assert selection.accion_proximo_clic(estado) == "agregar una entrega"
    estado[selection.CLAVE_REUBICAR] = True
    assert selection.accion_proximo_clic(estado) == "reubicar el depósito"


def test_se_enumeran_los_datos_obligatorios_que_faltan():
    estado: dict = {}
    assert selection.faltantes(estado) == ["el depósito", "al menos una entrega"]
    selection.definir_deposito(estado, 1)
    assert selection.faltantes(estado) == ["al menos una entrega"]
    selection.agregar_entrega(estado, 2)
    assert selection.faltantes(estado) == []


@pytest.mark.parametrize("accion", [selection.limpiar_seleccion, ss.editar_escenario])
def test_el_modo_reubicar_no_sobrevive_a_un_cambio_de_escenario(accion):
    estado = {selection.CLAVE_REUBICAR: True, selection.CLAVE_REUBICAR_RESET: True}
    accion(estado)
    assert selection.CLAVE_REUBICAR not in estado
    assert selection.CLAVE_REUBICAR_RESET not in estado


def test_planificar_apaga_el_modo_reubicar():
    estado = {selection.CLAVE_REUBICAR: True}
    ss.guardar_plan(estado, object())
    assert selection.CLAVE_REUBICAR not in estado


def test_cambiar_de_fase_descarta_la_confirmacion_pendiente():
    estado: dict = {}
    ss.pedir_confirmacion(estado, "reiniciar_simulacion")
    ss.ir_a(estado, ss.RESULTADOS)
    assert ss.confirmacion_pendiente(estado) is None


def test_las_etapas_distinguen_completada_actual_y_pendiente_con_simbolos():
    etapas = operation.etapas(ss.SIMULACION_EN_CURSO)
    assert [situacion for _, situacion in etapas] == [
        "completada", "completada", "actual", "pendiente",
    ]
    assert [texto[0] for texto, _ in etapas] == ["✓", "✓", "●", "○"]


# --------------------------------------------------------------------------- #
# Planificación
# --------------------------------------------------------------------------- #
@pytest.fixture
def plan(grafo_reparto):
    return planner.plan_route(
        grafo_reparto, "D", ["A", "B", "C"], heuristic=null_heuristic,
        volver_al_deposito=True,
    )


def test_el_estado_de_la_planificacion_y_del_regreso(plan):
    tipo, texto = planning.estado_planificacion(plan, True)
    assert tipo == "success" and "completa" in texto
    assert planning.estado_regreso(plan, True).startswith("incluido")
    assert planning.estado_regreso(plan, False) == "no solicitado"


def test_cada_tramo_se_puede_identificar_por_separado(plan):
    estado = {"sel_identidades": {"A": "A", "B": "B", "C": "C"}}
    assert planning.etiqueta_tramo(estado, plan, 1).startswith("1. Depósito → Entrega A")
    ultimo = planning.etiqueta_tramo(estado, plan, plan.cantidad_tramos)
    assert "Entrega C → Depósito" in ultimo


# --------------------------------------------------------------------------- #
# Simulación: retroalimentación y controles
# --------------------------------------------------------------------------- #
def test_el_cambio_de_distancia_dice_en_que_sentido():
    assert sim_view.cambio_de_distancia(1000, 1420).endswith("aumentó 420 m (+42,0 %)")
    assert "disminuyó 100 m" in sim_view.cambio_de_distancia(1000, 900)
    assert sim_view.cambio_de_distancia(1000, 1000).endswith("no cambió")


def test_la_liberacion_informa_la_consecuencia_y_las_entregas_recuperadas():
    texto = sim_view.describir_liberacion(1500, 1000, ["C"])
    assert "recalculó" in texto and "disminuyó 500 m" in texto
    assert "pendientes: C" in texto


def test_el_avance_informa_calles_entregas_y_pendientes():
    texto = sim_view.describir_avance(3, 250.0, ["A"], 2)
    assert "3 calles (250 m)" in texto
    assert "Entrega A completada" in texto and "pendientes: 2" in texto
    assert "1 calle (" in sim_view.describir_avance(1, 80.0, [], 3)


def test_se_resaltan_solo_las_aristas_que_se_van_a_cortar():
    candidato = {"arista": (1, 2, 0), "contrarias": [(2, 1, 0)]}
    assert sim_view.aristas_a_cortar(candidato, True) == [(1, 2, 0), (2, 1, 0)]
    assert sim_view.aristas_a_cortar(candidato, False) == [(1, 2, 0)]


def test_reiniciar_pide_confirmacion_solo_si_hay_algo_que_perder(grafo_reparto):
    agente = DeliveryAgent(grafo_reparto, "D", ["A", "B"], heuristic=null_heuristic)
    simulacion = Simulation(agente)
    simulacion.iniciar()
    assert not sim_view.hay_cambios_que_perder(simulacion)
    simulacion.avanzar_paso()
    assert sim_view.hay_cambios_que_perder(simulacion)
    simulacion.reiniciar()
    simulacion.bloquear(agente.aristas_pendientes[-1])
    assert sim_view.hay_cambios_que_perder(simulacion)


def test_la_leyenda_de_la_simulacion_sigue_a_lo_visible():
    textos = [t for _, _, t in sim_view.elementos_leyenda(False, False, False)]
    assert "Recorrido original" not in textos and "Calle cortada" not in textos
    textos = [t for _, _, t in sim_view.elementos_leyenda(True, True, True)]
    assert "Recorrido original" in textos and "Calle cortada" in textos


# --------------------------------------------------------------------------- #
# Resultados
# --------------------------------------------------------------------------- #
def resumen(**cambios) -> SimulationSummary:
    datos = dict(
        distancia_plan_original_m=1000.0,
        distancia_recorrida_m=800.0,
        distancia_pendiente_m=0.0,
        entregas_totales=3,
        entregas_completadas=3,
        entregas_inalcanzables=0,
        cortes_aplicados=1,
        replanificaciones=1,
        terminada=True,
        vuelve_al_deposito=True,
        en_deposito=True,
    )
    datos.update(cambios)
    return SimulationSummary(**datos)


def test_entregas_completas_sin_regreso_no_se_informa_como_entregas_faltantes():
    tipo, texto = results.veredicto(resumen(en_deposito=False))
    assert tipo == "warning"
    assert "Entregas completas, sin regreso" in texto
    assert "incompleto" not in texto and "sin realizar" not in texto


def test_sin_regreso_la_distancia_menor_no_se_compara():
    assert results.es_comparable(resumen())
    assert not results.es_comparable(resumen(en_deposito=False))
    assert not results.es_comparable(
        resumen(entregas_completadas=2, entregas_inalcanzables=1)
    )


def test_el_grafico_compara_planificada_y_recorrida():
    barras = results.grafico_distancias(resumen()).data[0]
    assert list(barras.x) == [1.0, 0.8]
    assert list(barras.text) == ["1,00 km", "0,80 km"]


# --------------------------------------------------------------------------- #
# Comparador
# --------------------------------------------------------------------------- #
def fila(nombre: str, encontrado: bool = True) -> AlgorithmBenchmark:
    return AlgorithmBenchmark(
        algoritmo=nombre,
        encontrado=encontrado,
        distancia_metros=100.0 if encontrado else None,
        saltos=3,
        nodos_expandidos=5,
        tiempo_ms_mediana=1.0,
        tiempo_ms_min=1.0,
        tiempo_ms_max=1.0,
        repeticiones=1,
        exceso_sobre_optimo_pct=0.0 if encontrado else None,
        distancia_optima_metros=100.0,
    )


def test_la_leyenda_del_comparador_muestra_solo_los_recorridos_visibles():
    filas = [fila("BFS"), fila("DFS", encontrado=False), fila("A*")]
    solo = [t for _, _, t in comparison.elementos_leyenda(filas, "A*")]
    assert any(t.startswith("A* (elegido") for t in solo)
    assert "BFS" not in solo and "DFS" not in solo
    todos = [t for _, _, t in comparison.elementos_leyenda(filas, "A*", superponer=True)]
    assert "BFS" in todos
    assert "DFS" not in todos  # no halló camino: no hay línea que mostrar


def test_cada_algoritmo_tiene_un_patron_distinto():
    assert set(comparison.PATRONES) == set(comparison.COLORES)
    assert len(set(comparison.PATRONES.values())) == len(comparison.PATRONES)


# --------------------------------------------------------------------------- #
# Ayudas visuales que no dependen del color
# --------------------------------------------------------------------------- #
def test_el_rumbo_se_mide_desde_el_norte():
    assert mc.rumbo((-34.0, -58.0), (-33.999, -58.0)) == pytest.approx(0.0)
    assert mc.rumbo((-34.0, -58.0), (-34.0, -57.999)) == pytest.approx(90.0)
    assert mc.rumbo((-34.0, -58.0), (-34.001, -58.0)) == pytest.approx(180.0)


def test_las_flechas_se_ubican_en_el_sentido_de_la_linea():
    puntos = [(-34.0, -58.0), (-34.0, -57.999)]
    (lat, lon, grados), = mc.posiciones_de_flechas(puntos, [46.0, 10_000.0])
    assert lat == pytest.approx(-34.0)
    assert -58.0 < lon < -57.999
    assert grados == pytest.approx(90.0)


def _html_de_marcadores(mapa: folium.Map) -> list[str]:
    return [
        hijo.options["html"]
        for marcador in mapa._children.values()
        if isinstance(marcador, folium.Marker)
        for hijo in marcador._children.values()
        if isinstance(hijo, folium.DivIcon)
    ]


@pytest.mark.parametrize(
    "estado_texto, simbolo", [("entregada", "✓"), ("inalcanzable", "✕")]
)
def test_el_estado_de_una_entrega_lleva_un_simbolo(grafo_reparto, estado_texto, simbolo):
    mapa = folium.Map(location=[0, 0])
    mc.marcador_entrega(
        mapa, grafo_reparto, "A", "A", mc.COLOR_PENDIENTE, estado_texto=estado_texto
    )
    assert simbolo in _html_de_marcadores(mapa)[0]


def test_las_flechas_no_interceptan_los_clics(plan, grafo_reparto):
    """Si fueran interactivas taparían la selección de la calle a cortar."""
    mapa = folium.Map(location=[0, 0])
    mc.dibujar_sentido(mapa, grafo_reparto, plan.aristas, "#000000")
    marcadores = [m for m in mapa._children.values() if isinstance(m, folium.Marker)]
    assert marcadores
    assert all(m.options["interactive"] is False for m in marcadores)

LETRAS_ORDEN = {"a": "A", "b": "B", "c": "C", "x": "AA"}


def conclusiones(realizado, inalcanzables=(), pendientes=(), falta_regreso=False):
    return " ".join(
        results.interpretar(
            ["a", "b", "c", "d"], realizado, "d", list(inalcanzables),
            list(pendientes), falta_regreso, LETRAS_ORDEN,
        )
    )


def test_secuencias_identicas():
    texto = conclusiones(["a", "b", "c", "d"])
    assert texto == "El orden realizado coincide con el planificado."


def test_omitir_una_entrega_no_es_cambiar_el_orden():
    assert results.comparar_ordenes(["a", "b", "c"], ["a", "c"], "d") == ([], ["b"])
    texto = conclusiones(["a", "c", "d"], inalcanzables=["b"])
    assert "Entregas inalcanzables: B." in texto
    assert "conservaron su orden relativo" in texto
    assert "alteró" not in texto and "coincide" not in texto


def test_un_orden_modificado_se_informa():
    movidas, omitidas = results.comparar_ordenes(["a", "b", "c"], ["b", "c", "a"], "d")
    assert movidas == ["a"] and omitidas == []
    assert "alteró la secuencia de visita" in conclusiones(["b", "c", "a", "d"])


def test_sin_regreso_al_deposito_se_informa_junto_con_lo_demas():
    texto = conclusiones(["b", "a"], inalcanzables=["c"], falta_regreso=True)
    assert "regreso obligatorio" in texto
    assert "alteró" in texto and "inalcanzables: C" in texto


def test_los_bloques_muestran_estados_e_identificadores_largos():
    salida = results.html_comparacion(
        ["a", "x", "c", "d"], ["x", "a"], "d", total=3, completadas=2,
        inalcanzables=["c"], pendientes=[], falta_regreso=True,
        letras=LETRAS_ORDEN, lugares={},
    )
    assert ">AA" in salida and "<s>C</s>" in salida
    assert "✕" in salida and "⇄" in salida
    assert "flex-wrap:wrap" in salida and "overflow-x" not in salida
    assert "\n" not in salida


# --------------------------------------------------------------------------- #
# Zona de trabajo
# --------------------------------------------------------------------------- #
def test_las_zonas_de_misiones_estan_predefinidas():
    for nombre in ("Apóstoles - Misiones", "Posadas - Misiones"):
        zona = gm.ZONAS_PREDEFINIDAS[nombre]
        assert -29 < zona.lat < -25 and -57 < zona.lon < -53


def test_el_clic_en_el_mapa_completa_latitud_y_longitud():
    estado = {}
    shared.elegir_punto(estado, -27.91401234, -55.75489876)
    shared.aplicar_punto(estado)
    assert estado[shared.CLAVE_UBICACION] == shared.PERSONALIZADA
    assert estado[shared.CLAVE_LAT] == -27.914012
    assert estado[shared.CLAVE_LON] == -55.754899
    assert shared.CLAVE_PUNTO not in estado


def test_una_longitud_fuera_de_rango_se_normaliza():
    estado = {}
    shared.elegir_punto(estado, 0.0, 304.0)
    assert estado[shared.CLAVE_PUNTO] == (0.0, -56.0)


def test_solo_se_carga_sin_preguntar_cuando_no_hay_nada_que_perder():
    assert shared.carga_automatica(True, False, True, False)
    assert shared.carga_automatica(True, True, False, False)  # primera de la sesión
    assert not shared.carga_automatica(False, False, False, False)  # sin descargar
    assert not shared.carga_automatica(True, False, True, True)  # hay trabajo
    assert not shared.carga_automatica(True, True, True, False)  # eligiendo punto


def test_el_recuadro_de_la_vista_previa_rodea_el_centro():
    zona = gm.Zone("z", -27.9, -55.75, radio_m=1500)
    (sur, oeste), (norte, este) = zone_preview.limites_zona(zona)
    assert sur < zona.lat < norte and oeste < zona.lon < este
    assert (norte - sur) * 111_320 == pytest.approx(3000)



def test_dentro_y_fuera_del_limite_de_la_zona():
    zona = gm.Zone("Prueba", -34.6, -58.38, radio_m=1000)
    (sur, oeste), (norte, este) = mc.limites_zona(zona)

    assert mc.dentro_de_zona(zona, zona.lat, zona.lon)
    assert mc.dentro_de_zona(zona, sur, oeste)
    assert not mc.dentro_de_zona(zona, norte + 0.001, zona.lon)
    assert not mc.dentro_de_zona(zona, zona.lat, este + 0.001)


def test_el_limite_de_la_zona_no_intercepta_los_clics():
    mapa = folium.Map()
    mc.dibujar_limite_zona(mapa, gm.Zone("Prueba", -34.6, -58.38))
    capas = [c for c in mapa._children.values() if isinstance(c, (folium.Polygon, folium.Rectangle))]

    assert len(capas) == 2
    assert all(capa.options["interactive"] is False for capa in capas)
