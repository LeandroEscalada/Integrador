"""Pruebas de las funciones puras de presentación del módulo principal.

No levantan Streamlit: verifican el encuadre automático, la selección de una
calle con tolerancia, los mensajes que explican un corte, el veredicto final
del reparto y el orden de visita que se muestra al usuario.
"""

from __future__ import annotations

import math

import networkx as nx
import pytest

from algoritmos.heuristics import haversine_meters, null_heuristic
from core import planner
from core.agent import DeliveryAgent
from core.simulator import BlockOutcome, Simulation, SimulationSummary
from views import map_components as mc
from views import planning, results
from views import session_state as ss
from views import simulation as sim_view


# --------------------------------------------------------------------------- #
# Encuadre automático
# --------------------------------------------------------------------------- #
def test_sin_puntos_no_hay_encuadre():
    assert mc.vista_para_limites([]) is None


def test_el_encuadre_se_centra_en_los_puntos():
    centro, zoom = mc.vista_para_limites([(-34.60, -58.40), (-34.62, -58.36)])
    assert centro == pytest.approx((-34.61, -58.38))
    assert mc.ZOOM_MINIMO <= zoom <= mc.ZOOM_MAXIMO


def test_una_zona_mas_grande_requiere_menos_zoom():
    _, cerca = mc.vista_para_limites([(-34.600, -58.400), (-34.605, -58.395)])
    _, lejos = mc.vista_para_limites([(-34.50, -58.50), (-34.70, -58.30)])
    assert lejos < cerca


def test_un_solo_punto_usa_el_zoom_maximo():
    _, zoom = mc.vista_para_limites([(-34.6, -58.4)])
    assert zoom == mc.ZOOM_MAXIMO


def test_el_encuadre_contiene_los_puntos():
    """A ese zoom, el ancho del recorrido cabe en el mapa."""
    puntos = [(-34.600, -58.420), (-34.610, -58.380)]
    _, zoom = mc.vista_para_limites(puntos)
    grados_visibles = 360.0 * mc.ANCHO_ENCUADRE_PX / (256.0 * 2**zoom)
    assert grados_visibles >= 0.04


# --------------------------------------------------------------------------- #
# Selección de la calle a cortar
# --------------------------------------------------------------------------- #
@pytest.fixture
def calle_doble_mano() -> nx.MultiDiGraph:
    """Una cuadra de 100 m en sentido este-oeste, de doble mano."""
    grafo = nx.MultiDiGraph()
    grafo.add_node(1, x=-58.0000, y=-34.0)
    grafo.add_node(2, x=-58.0011, y=-34.0)
    largo = haversine_meters(-34.0, -58.0, -34.0, -58.0011)
    grafo.add_edge(1, 2, key=0, length=largo, name="Florida")
    grafo.add_edge(2, 1, key=0, length=largo, name="Florida")
    return grafo


def test_un_clic_sobre_la_calle_la_selecciona_con_su_contrario(calle_doble_mano):
    candidato = sim_view.seleccionar_calle(calle_doble_mano, -34.00005, -58.0005)
    assert candidato is not None
    assert candidato["arista"] in {(1, 2, 0), (2, 1, 0)}
    assert len(candidato["contrarias"]) == 1
    assert candidato["distancia_m"] < 10


def test_un_clic_lejos_de_toda_calle_no_selecciona_nada(calle_doble_mano):
    # ~110 m al norte de la cuadra: más que la tolerancia.
    assert sim_view.seleccionar_calle(calle_doble_mano, -33.999, -58.0005) is None


def test_la_tolerancia_es_configurable(calle_doble_mano):
    assert sim_view.seleccionar_calle(
        calle_doble_mano, -33.999, -58.0005, tolerancia_m=200
    ) is not None


def test_los_bloqueos_se_agrupan_por_calle():
    grupos = sim_view.agrupar_bloqueos({(1, 2, 0), (2, 1, 0), (3, 4, 0)})
    assert sorted(len(g) for g in grupos) == [1, 2]


# --------------------------------------------------------------------------- #
# Mensajes de un corte
# --------------------------------------------------------------------------- #
def corte(**cambios) -> BlockOutcome:
    datos = dict(
        aristas=((1, 2, 0),),
        ya_estaba=False,
        afectaba=True,
        replanifico=True,
        distancia_prevista_antes_m=1000.0,
        distancia_prevista_despues_m=1200.0,
    )
    datos.update(cambios)
    return BlockOutcome(**datos)


def test_un_corte_ajeno_al_recorrido_no_replanifica():
    tipo, texto = sim_view.describir_corte(
        corte(afectaba=False, replanifico=False, distancia_prevista_despues_m=1000.0), {}
    )
    assert tipo == "info"
    assert "no hizo falta replanificar" in texto


def test_un_corte_que_afecta_informa_el_cambio_de_distancia():
    tipo, texto = sim_view.describir_corte(corte(), {})
    assert tipo == "warning"
    assert "aumentó 200 m (+20,0 %)" in texto
    assert "total prevista" in texto


def test_un_corte_con_inalcanzables_no_se_lee_como_mejora():
    """Corrección: antes decía «es más corto» aunque la distancia aumentara."""
    tipo, texto = sim_view.describir_corte(
        corte(nuevas_inalcanzables=["X"]), {"X": "C"}
    )
    assert tipo == "error"
    assert "(C)" in texto
    assert "no es comparable" in texto
    assert "más corto" not in texto


def test_un_corte_repetido_se_informa():
    tipo, texto = sim_view.describir_corte(corte(ya_estaba=True), {})
    assert tipo == "info" and "ya estaba cortada" in texto


# --------------------------------------------------------------------------- #
# Veredicto final
# --------------------------------------------------------------------------- #
def resumen(**cambios) -> SimulationSummary:
    datos = dict(
        distancia_plan_original_m=1000.0,
        distancia_recorrida_m=1000.0,
        distancia_pendiente_m=0.0,
        entregas_totales=3,
        entregas_completadas=3,
        entregas_inalcanzables=0,
        cortes_aplicados=0,
        replanificaciones=0,
        terminada=True,
        vuelve_al_deposito=True,
        en_deposito=True,
    )
    datos.update(cambios)
    return SimulationSummary(**datos)


def test_un_reparto_completo_se_informa_como_exito():
    tipo, texto = results.veredicto(resumen())
    assert tipo == "success"
    assert "Reparto completo" in texto and "regresó al depósito" in texto


def test_un_reparto_con_inalcanzables_no_es_completo():
    tipo, texto = results.veredicto(
        resumen(entregas_completadas=2, entregas_inalcanzables=1)
    )
    assert tipo == "warning"
    assert "2 de 3" in texto and "1 inalcanzable" in texto


def test_un_reparto_sin_ninguna_entrega_es_un_error():
    tipo, _ = results.veredicto(resumen(entregas_completadas=0, entregas_inalcanzables=3))
    assert tipo == "error"


def test_sin_regreso_al_deposito_no_es_completo():
    tipo, texto = results.veredicto(resumen(en_deposito=False))
    assert tipo == "warning" and "sin regreso" in texto


# --------------------------------------------------------------------------- #
# Orden de visita y secuencias
# --------------------------------------------------------------------------- #
LETRAS = {"A": "A", "B": "B", "C": "C"}


def test_orden_de_visita_del_plan(grafo_reparto):
    plan = planner.plan_route(grafo_reparto, "D", ["A", "B", "C"], heuristic=null_heuristic)
    assert planning.orden_de_visita(plan) == {"A": 1, "B": 2, "C": 3}


def test_la_tabla_de_tramos_marca_el_regreso_al_deposito(grafo_reparto):
    estado = {"sel_identidades": LETRAS}
    plan = planner.plan_route(grafo_reparto, "D", ["A", "B", "C"], heuristic=null_heuristic)
    tabla = planning.tabla_de_tramos(plan, estado)
    assert list(tabla["Destino"]) == ["Entrega A", "Entrega B", "Entrega C", "Depósito"]
    assert list(tabla["Parada"]) == [1, 2, 3, 4]
    assert tabla["Distancia (m)"].sum() == pytest.approx(plan.distancia_total_metros)


def test_el_orden_pendiente_se_actualiza_al_avanzar(grafo_reparto):
    agente = DeliveryAgent(grafo_reparto, "D", ["A", "B", "C"], heuristic=null_heuristic)
    sim = Simulation(agente)
    sim.iniciar()
    assert sim_view.orden_pendiente(agente) == {"A": 1, "B": 2, "C": 3}
    sim.avanzar_hasta_parada()
    assert sim_view.orden_pendiente(agente) == {"B": 1, "C": 2}


def test_las_secuencias_original_y_realizada(grafo_reparto):
    agente = DeliveryAgent(grafo_reparto, "D", ["A", "B", "C"], heuristic=null_heuristic)
    sim = Simulation(agente)
    sim.iniciar()
    sim.completar()
    assert results.secuencias(sim) == (["A", "B", "C", "D"], ["A", "B", "C", "D"])


def test_la_bitacora_se_convierte_en_tabla(grafo_reparto):
    agente = DeliveryAgent(grafo_reparto, "D", ["A"], heuristic=null_heuristic)
    agente.ejecutar_reparto()
    tabla = sim_view.tabla_bitacora(agente)
    assert list(tabla.columns) == ["Ciclo", "Acción", "Detalle"]
    assert len(tabla) == len(agente.bitacora)


# --------------------------------------------------------------------------- #
# Huella del contenido del mapa (evita remontar el mapa al hacer zoom)
# --------------------------------------------------------------------------- #
def _mapa_con(puntos, centro=(-34.6, -58.38), zoom=15):
    import folium

    mapa = folium.Map(location=list(centro), zoom_start=zoom, tiles=mc.TESELAS)
    folium.PolyLine(puntos, color=mc.COLOR_PENDIENTE, tooltip="Recorrido").add_to(mapa)
    folium.Marker(puntos[0], icon=folium.DivIcon(html="<b>A</b>")).add_to(mapa)
    return mapa


def test_la_huella_es_estable_entre_reconstrucciones():
    """Cada ejecución reconstruye el mapa; si no cambió nada, la huella tampoco."""
    puntos = [(-34.60, -58.38), (-34.61, -58.39)]
    assert mc.huella_contenido(_mapa_con(puntos)) == mc.huella_contenido(_mapa_con(puntos))


def test_la_huella_no_depende_del_centro_ni_del_zoom():
    puntos = [(-34.60, -58.38), (-34.61, -58.39)]
    assert mc.huella_contenido(_mapa_con(puntos)) == mc.huella_contenido(
        _mapa_con(puntos, centro=(-34.5, -58.2), zoom=17)
    )


def test_la_huella_cambia_si_cambia_lo_dibujado():
    antes = mc.huella_contenido(_mapa_con([(-34.60, -58.38), (-34.61, -58.39)]))
    despues = mc.huella_contenido(_mapa_con([(-34.60, -58.38), (-34.62, -58.39)]))
    assert antes != despues


def _datos_de_mapa(ancho_px, alto_px, zoom=15, lat=-34.6, lon=-58.38):
    """Lo que informa el navegador para un mapa de ese tamaño."""
    mundo = 256.0 * 2**zoom
    d_lon = ancho_px / mundo * 360.0 / 2
    centro_y = mc._mercator_y(lat)
    d_y = alto_px / mundo * 2 * math.pi / 2

    def latitud(y):
        return math.degrees(2 * math.atan(math.exp(y)) - math.pi / 2)

    return {
        "zoom": zoom,
        "bounds": {
            "_southWest": {"lat": latitud(centro_y - d_y), "lng": lon - d_lon},
            "_northEast": {"lat": latitud(centro_y + d_y), "lng": lon + d_lon},
        },
    }


def test_el_ancho_del_mapa_se_deduce_de_lo_que_se_ve():
    assert mc.ancho_visible(_datos_de_mapa(660, mc.ALTURA_MAPA)) == 660


def test_se_ignoran_los_limites_que_no_son_los_de_la_pantalla():
    assert mc.ancho_visible(_datos_de_mapa(660, 90)) is None
    assert mc.ancho_visible(None) is None
    assert mc.ancho_visible({"zoom": 15, "bounds": {"_southWest": {}}}) is None


def test_un_mapa_angosto_encuadra_con_menos_zoom():
    puntos = [(-34.601, -58.3875), (-34.608, -58.374)]
    estado = {mc.CLAVE_ANCHO + "a": 1100, mc.CLAVE_ANCHO + "b": 420}
    mc.encuadrar(estado, "a", puntos)
    mc.encuadrar(estado, "b", puntos)

    assert estado[ss.PREFIJO_VISTA + "b"][1] < estado[ss.PREFIJO_VISTA + "a"][1]
