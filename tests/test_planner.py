"""Pruebas del planificador de entregas (Módulo 1).

Dos cosas se verifican aquí que no se pueden verificar en los algoritmos de
búsqueda por separado:

* que el **orden de las visitas** sea el que dicta la heurística del vecino
  más cercano, y que ese orden no se confunda con la optimalidad;
* que cada **tramo** del recorrido sea óptimo, comprobándolo contra
  NetworkX como referencia independiente (uso permitido en las pruebas).

El grafo ``grafo_reparto`` está construido justamente para que la heurística
falle, de modo que la diferencia contra el óptimo quede medida y no supuesta.
"""

from __future__ import annotations

import itertools

import networkx as nx
import pytest

from algoritmos.common import path_distance
from algoritmos.heuristics import euclidean_distance, null_heuristic
from core.planner import (
    MAX_ENTREGAS_FUERZA_BRUTA,
    blocked_view,
    excess_over_optimal,
    optimal_route,
    plan_route,
)
from tests.conftest import (
    REPARTO_DISTANCIA_OPTIMA,
    REPARTO_DISTANCIA_OPTIMA_CON_REGRESO,
    REPARTO_DISTANCIA_VECINO,
    REPARTO_DISTANCIA_VECINO_CON_REGRESO,
    REPARTO_VECINO_CERCANO,
)

ENTREGAS = ["A", "B", "C"]


# --------------------------------------------------------------------------- #
# [1] Orden de las visitas
# --------------------------------------------------------------------------- #
def test_visita_todas_las_entregas(grafo_reparto):
    plan = plan_route(
        grafo_reparto, "D", ENTREGAS, heuristic=null_heuristic,
        volver_al_deposito=False,
    )
    assert sorted(plan.entregas_realizadas) == sorted(ENTREGAS)
    assert plan.completo


def test_orden_es_el_del_vecino_mas_cercano(grafo_reparto):
    """Desde el depósito elige A (100 m), aunque convenga arrancar por B."""
    plan = plan_route(
        grafo_reparto, "D", ENTREGAS, heuristic=null_heuristic,
        volver_al_deposito=False,
    )
    assert plan.entregas_realizadas == REPARTO_VECINO_CERCANO
    assert plan.distancia_total_metros == pytest.approx(REPARTO_DISTANCIA_VECINO)


def test_el_orden_no_depende_de_como_se_carguen_las_entregas(grafo_reparto):
    """La decisión es por distancia, no por el orden de los clics del usuario."""
    distancias = set()
    for permutacion in itertools.permutations(ENTREGAS):
        plan = plan_route(
            grafo_reparto, "D", list(permutacion), heuristic=null_heuristic,
            volver_al_deposito=False,
        )
        assert plan.entregas_realizadas == REPARTO_VECINO_CERCANO
        distancias.add(plan.distancia_total_metros)
    assert len(distancias) == 1


# --------------------------------------------------------------------------- #
# [2] Coherencia del recorrido
# --------------------------------------------------------------------------- #
def test_distancia_total_es_la_suma_de_los_tramos(grafo_reparto):
    plan = plan_route(grafo_reparto, "D", ENTREGAS, heuristic=null_heuristic)
    assert plan.distancia_total_metros == pytest.approx(
        sum(tramo.distancia_metros for tramo in plan.tramos)
    )


def test_camino_completo_es_un_camino_valido(grafo_reparto):
    """Verificación independiente: se recalcula la distancia sobre el grafo."""
    plan = plan_route(grafo_reparto, "D", ENTREGAS, heuristic=null_heuristic)
    recalculada = path_distance(grafo_reparto, plan.camino_completo)
    assert recalculada == pytest.approx(plan.distancia_total_metros)


def test_cada_tramo_es_optimo_segun_networkx(grafo_reparto):
    """Referencia independiente: NetworkX solo se usa en las pruebas."""
    plan = plan_route(grafo_reparto, "D", ENTREGAS, heuristic=euclidean_distance)
    for tramo in plan.tramos:
        referencia = nx.shortest_path_length(
            grafo_reparto, tramo.origen, tramo.destino, weight="length"
        )
        assert tramo.distancia_metros == pytest.approx(referencia)


def test_los_tramos_forman_una_cadena_desde_el_deposito(grafo_reparto):
    plan = plan_route(grafo_reparto, "D", ENTREGAS, heuristic=null_heuristic)
    assert plan.tramos[0].origen == "D"
    for anterior, siguiente in zip(plan.tramos, plan.tramos[1:]):
        assert anterior.destino == siguiente.origen


# --------------------------------------------------------------------------- #
# [3] Regreso al depósito
# --------------------------------------------------------------------------- #
def test_regreso_al_deposito_agrega_el_ultimo_tramo(grafo_reparto):
    plan = plan_route(
        grafo_reparto, "D", ENTREGAS, heuristic=null_heuristic,
        volver_al_deposito=True,
    )
    assert plan.vuelve_al_deposito
    assert plan.tramos[-1].destino == "D"
    assert plan.distancia_total_metros == pytest.approx(
        REPARTO_DISTANCIA_VECINO_CON_REGRESO
    )


def test_sin_regreso_termina_en_la_ultima_entrega(grafo_reparto):
    plan = plan_route(
        grafo_reparto, "D", ENTREGAS, heuristic=null_heuristic,
        volver_al_deposito=False,
    )
    assert not plan.vuelve_al_deposito
    assert plan.tramos[-1].destino == "C"


def test_sin_entregas_no_hay_recorrido(grafo_reparto):
    plan = plan_route(grafo_reparto, "D", [], heuristic=null_heuristic)
    assert plan.vacio
    assert plan.distancia_total_metros == 0.0


def test_replanificacion_desde_otra_posicion_vuelve_al_deposito(grafo_reparto):
    """El vehículo arranca fuera del depósito: igual tiene que volver."""
    plan = plan_route(
        grafo_reparto, "D", [], origen="C", heuristic=null_heuristic,
        volver_al_deposito=True,
    )
    assert plan.cantidad_tramos == 1
    assert plan.tramos[0].origen == "C"
    assert plan.tramos[0].destino == "D"


# --------------------------------------------------------------------------- #
# [4] Entregas repetidas, en el depósito o inexistentes
# --------------------------------------------------------------------------- #
def test_entregas_repetidas_se_visitan_una_sola_vez(grafo_reparto):
    plan = plan_route(
        grafo_reparto, "D", ["A", "B", "A", "C", "B"], heuristic=null_heuristic,
        volver_al_deposito=False,
    )
    assert plan.entregas_realizadas == REPARTO_VECINO_CERCANO


def test_una_entrega_en_el_deposito_se_descarta(grafo_reparto):
    """Ya está cumplida al partir: no agrega ningún tramo."""
    plan = plan_route(
        grafo_reparto, "D", ["D", "A"], heuristic=null_heuristic,
        volver_al_deposito=False,
    )
    assert plan.entregas_realizadas == ["A"]


def test_un_nodo_ajeno_al_grafo_se_informa_como_inalcanzable(grafo_reparto):
    plan = plan_route(
        grafo_reparto, "D", ["A", "FANTASMA"], heuristic=null_heuristic,
        volver_al_deposito=False,
    )
    assert plan.entregas_realizadas == ["A"]
    assert plan.inalcanzables == ["FANTASMA"]
    assert not plan.completo


def test_un_deposito_inexistente_es_un_error(grafo_reparto):
    with pytest.raises(ValueError, match="depósito"):
        plan_route(grafo_reparto, "FANTASMA", ENTREGAS, heuristic=null_heuristic)


def test_un_origen_inexistente_es_un_error(grafo_reparto):
    with pytest.raises(ValueError, match="punto de partida"):
        plan_route(
            grafo_reparto, "D", ENTREGAS, origen="FANTASMA", heuristic=null_heuristic
        )


# --------------------------------------------------------------------------- #
# [5] Destinos sin camino
# --------------------------------------------------------------------------- #
def test_una_isla_no_invalida_el_resto_del_reparto(grafo_reparto_con_isla):
    """Una dirección inaccesible no debe tirar abajo el reparto completo."""
    plan = plan_route(
        grafo_reparto_con_isla, "D", ["A", "ISLA"], heuristic=null_heuristic,
        volver_al_deposito=False,
    )
    assert plan.entregas_realizadas == ["A"]
    assert plan.inalcanzables == ["ISLA"]


def test_todas_las_entregas_inalcanzables_dan_un_plan_vacio(grafo_reparto_con_isla):
    plan = plan_route(
        grafo_reparto_con_isla, "D", ["ISLA"], heuristic=null_heuristic,
        volver_al_deposito=False,
    )
    assert plan.vacio
    assert plan.inalcanzables == ["ISLA"]


# --------------------------------------------------------------------------- #
# [6] Calles de mano única: la matriz de distancias es asimétrica
# --------------------------------------------------------------------------- #
def test_la_distancia_de_ida_no_es_la_de_vuelta(grafo_reparto_una_via):
    """d(D, P3) = 300 m dando toda la vuelta, pero d(P3, D) = 100 m."""
    ida = plan_route(
        grafo_reparto_una_via, "D", ["P3"], heuristic=null_heuristic,
        volver_al_deposito=False,
    )
    vuelta = plan_route(
        grafo_reparto_una_via, "P3", ["D"], heuristic=null_heuristic,
        volver_al_deposito=False,
    )
    assert ida.distancia_total_metros == pytest.approx(300.0)
    assert vuelta.distancia_total_metros == pytest.approx(100.0)


def test_reparto_sobre_un_ciclo_de_mano_unica(grafo_reparto_una_via):
    plan = plan_route(
        grafo_reparto_una_via, "D", ["P1", "P2", "P3"], heuristic=null_heuristic,
        volver_al_deposito=True,
    )
    assert plan.entregas_realizadas == ["P1", "P2", "P3"]
    assert plan.distancia_total_metros == pytest.approx(400.0)


# --------------------------------------------------------------------------- #
# [7] Esfuerzo de la planificación
# --------------------------------------------------------------------------- #
def test_cantidad_de_busquedas_es_la_esperada(grafo_reparto):
    """Con n entregas se comparan n + (n-1) + ... + 1 = n(n+1)/2 candidatos."""
    plan = plan_route(
        grafo_reparto, "D", ENTREGAS, heuristic=null_heuristic,
        volver_al_deposito=False,
    )
    n = len(ENTREGAS)
    assert plan.evaluaciones_astar == n * (n + 1) // 2


def test_el_regreso_suma_una_busqueda_mas(grafo_reparto):
    plan = plan_route(
        grafo_reparto, "D", ENTREGAS, heuristic=null_heuristic,
        volver_al_deposito=True,
    )
    n = len(ENTREGAS)
    assert plan.evaluaciones_astar == n * (n + 1) // 2 + 1


def test_los_nodos_expandidos_son_los_de_los_tramos_del_recorrido(grafo_reparto):
    plan = plan_route(grafo_reparto, "D", ENTREGAS, heuristic=null_heuristic)
    assert plan.nodos_expandidos == sum(
        tramo.nodos_expandidos for tramo in plan.tramos
    )


# --------------------------------------------------------------------------- #
# [8] El vecino más cercano no es óptimo
# --------------------------------------------------------------------------- #
def test_el_vecino_mas_cercano_no_alcanza_el_optimo(grafo_reparto):
    """El hallazgo central: la heurística es voraz y puede equivocarse.

    No es un defecto de la implementación: es la naturaleza de una heurística
    constructiva. Lo que importa es poder medir cuánto se aparta.
    """
    plan = plan_route(
        grafo_reparto, "D", ENTREGAS, heuristic=null_heuristic,
        volver_al_deposito=False,
    )
    optimo = optimal_route(
        grafo_reparto, "D", ENTREGAS, heuristic=null_heuristic,
        volver_al_deposito=False,
    )
    assert optimo.distancia_total_metros == pytest.approx(REPARTO_DISTANCIA_OPTIMA)
    assert plan.distancia_total_metros > optimo.distancia_total_metros
    assert optimo.entregas_realizadas == ["B", "A", "C"]
    assert excess_over_optimal(plan, optimo) == pytest.approx(200 / 900 * 100)


def test_el_optimo_con_regreso_tambien_mejora_al_vecino(grafo_reparto):
    plan = plan_route(grafo_reparto, "D", ENTREGAS, heuristic=null_heuristic)
    optimo = optimal_route(grafo_reparto, "D", ENTREGAS, heuristic=null_heuristic)
    assert plan.distancia_total_metros == pytest.approx(
        REPARTO_DISTANCIA_VECINO_CON_REGRESO
    )
    assert optimo.distancia_total_metros == pytest.approx(
        REPARTO_DISTANCIA_OPTIMA_CON_REGRESO
    )


def test_ninguna_permutacion_mejora_al_optimo(grafo_reparto):
    """Verificación por fuerza bruta independiente del propio optimal_route."""
    optimo = optimal_route(
        grafo_reparto, "D", ENTREGAS, heuristic=null_heuristic,
        volver_al_deposito=False,
    )
    for permutacion in itertools.permutations(ENTREGAS):
        secuencia = ["D", *permutacion]
        total = sum(
            nx.shortest_path_length(grafo_reparto, desde, hasta, weight="length")
            for desde, hasta in zip(secuencia, secuencia[1:])
        )
        assert total >= optimo.distancia_total_metros - 1e-9


def test_la_fuerza_bruta_tiene_un_tope(grafo_reparto):
    demasiadas = [f"N{indice}" for indice in range(MAX_ENTREGAS_FUERZA_BRUTA + 1)]
    with pytest.raises(ValueError, match="fuerza bruta admite"):
        optimal_route(grafo_reparto, "D", demasiadas, heuristic=null_heuristic)


def test_la_fuerza_bruta_falla_si_algun_destino_es_inalcanzable(grafo_reparto_con_isla):
    with pytest.raises(ValueError, match="inalcanzable"):
        optimal_route(
            grafo_reparto_con_isla, "D", ["A", "ISLA"], heuristic=null_heuristic
        )


def test_exceso_es_none_cuando_no_es_comparable(grafo_reparto, grafo_reparto_con_isla):
    """No se compara un recorrido incompleto contra el óptimo."""
    incompleto = plan_route(
        grafo_reparto_con_isla, "D", ["A", "ISLA"], heuristic=null_heuristic,
        volver_al_deposito=False,
    )
    optimo = optimal_route(
        grafo_reparto_con_isla, "D", ["A"], heuristic=null_heuristic,
        volver_al_deposito=False,
    )
    assert excess_over_optimal(incompleto, optimo) is None


def test_exceso_es_cero_cuando_el_vecino_acierta(grafo_reparto_una_via):
    plan = plan_route(
        grafo_reparto_una_via, "D", ["P1", "P2", "P3"], heuristic=null_heuristic
    )
    optimo = optimal_route(
        grafo_reparto_una_via, "D", ["P1", "P2", "P3"], heuristic=null_heuristic
    )
    assert excess_over_optimal(plan, optimo) == pytest.approx(0.0)


# --------------------------------------------------------------------------- #
# [9] Tramos bloqueados
# --------------------------------------------------------------------------- #
def test_sin_bloqueos_la_vista_es_el_mismo_grafo(grafo_reparto):
    assert blocked_view(grafo_reparto, None) is grafo_reparto
    assert blocked_view(grafo_reparto, []) is grafo_reparto


def test_la_vista_bloqueada_no_modifica_el_grafo_original(grafo_reparto):
    """``restricted_view`` filtra al consultar: no copia ni altera el grafo."""
    aristas_antes = grafo_reparto.number_of_edges()
    vista = blocked_view(grafo_reparto, [("D", "A", 0)])
    assert vista.number_of_edges() == aristas_antes - 1
    assert grafo_reparto.number_of_edges() == aristas_antes


def test_un_bloqueo_fuerza_un_recorrido_mas_largo(grafo_reparto):
    """Cortar D -> A obliga a llegar a A por el otro lado de la cadena."""
    sin_bloqueo = plan_route(
        grafo_reparto, "D", ["A"], heuristic=null_heuristic,
        volver_al_deposito=False,
    )
    con_bloqueo = plan_route(
        grafo_reparto, "D", ["A"], heuristic=null_heuristic,
        volver_al_deposito=False, bloqueos=[("D", "A", 0)],
    )
    assert sin_bloqueo.distancia_total_metros == pytest.approx(100.0)
    assert con_bloqueo.vacio
    assert con_bloqueo.inalcanzables == ["A"]


def test_un_bloqueo_que_aisla_un_destino_lo_vuelve_inalcanzable(grafo_reparto):
    """La cadena es lineal: cortar un tramo parte la red en dos."""
    plan = plan_route(
        grafo_reparto, "D", ["A", "B"], heuristic=null_heuristic,
        volver_al_deposito=False, bloqueos=[("D", "A", 0)],
    )
    assert plan.entregas_realizadas == ["B"]
    assert plan.inalcanzables == ["A"]


def test_un_bloqueo_fuera_del_recorrido_no_cambia_nada(grafo_reparto):
    plan = plan_route(
        grafo_reparto, "D", ["A"], heuristic=null_heuristic,
        volver_al_deposito=False, bloqueos=[("F3", "F4", 0)],
    )
    assert plan.distancia_total_metros == pytest.approx(100.0)


def test_bloqueo_sobre_un_grafo_no_multiple(grafo_ejemplo):
    """En un DiGraph la clave es None y se descarta al armar la vista."""
    vista = blocked_view(grafo_ejemplo, [("S", "A", None)])
    assert not vista.has_edge("S", "A")
    assert vista.has_edge("S", "B")
