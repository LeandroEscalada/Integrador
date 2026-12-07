"""Pruebas de los modelos de la planificación de entregas.

Los modelos validan su propia coherencia: un tramo debe describir el mismo
recorrido que su resultado de búsqueda, y un recorrido debe ser una cadena
continua de tramos. Estas pruebas fijan ese contrato, porque es lo que impide
que un error de planificación llegue silenciosamente al mapa.
"""

from __future__ import annotations

import pytest

from models.delivery import (
    Delivery,
    DeliveryStatus,
    RouteLeg,
    RoutePlan,
    unique_nodes,
)
from models.search_result import SearchResult


def resultado(camino: list[str], distancia: float) -> SearchResult:
    """Construye un resultado con solución a partir de un camino."""
    aristas = [(a, b, 0) for a, b in zip(camino, camino[1:])]
    return SearchResult(
        algoritmo="A*",
        encontrado=True,
        camino=list(camino),
        aristas=aristas,
        distancia_metros=distancia,
        nodos_expandidos=len(camino),
        orden_expansion=list(camino),
    )


# --------------------------------------------------------------------------- #
# Delivery
# --------------------------------------------------------------------------- #
def test_entrega_nace_pendiente():
    entrega = Delivery(nodo="A")
    assert entrega.estado is DeliveryStatus.PENDIENTE
    assert entrega.pendiente


def test_etiqueta_usa_el_nodo_si_no_hay_nombre():
    assert Delivery(nodo=42).etiqueta == "Nodo 42"
    assert Delivery(nodo=42, nombre="Farmacia").etiqueta == "Farmacia"


def test_estado_es_comparable_como_texto():
    """DeliveryStatus hereda de str para poder mostrarse y serializarse."""
    assert DeliveryStatus.ENTREGADA == "entregada"


# --------------------------------------------------------------------------- #
# RouteLeg
# --------------------------------------------------------------------------- #
def test_tramo_expone_las_metricas_de_su_resultado():
    tramo = RouteLeg("A", "C", resultado(["A", "B", "C"], 250.0))
    assert tramo.distancia_metros == 250.0
    assert tramo.camino == ["A", "B", "C"]
    assert tramo.aristas == [("A", "B", 0), ("B", "C", 0)]
    assert tramo.nodos_expandidos == 3


def test_tramo_rechaza_un_resultado_sin_camino():
    """Un destino sin camino no es un tramo: es una entrega inalcanzable."""
    sin_camino = SearchResult(algoritmo="A*", encontrado=False)
    with pytest.raises(ValueError, match="resultado con camino"):
        RouteLeg("A", "C", sin_camino)


def test_tramo_rechaza_un_origen_que_no_coincide():
    with pytest.raises(ValueError, match="empieza en"):
        RouteLeg("X", "C", resultado(["A", "B", "C"], 250.0))


def test_tramo_rechaza_un_destino_que_no_coincide():
    with pytest.raises(ValueError, match="termina en"):
        RouteLeg("A", "X", resultado(["A", "B", "C"], 250.0))


# --------------------------------------------------------------------------- #
# RoutePlan
# --------------------------------------------------------------------------- #
def plan_de_ejemplo(vuelve: bool = True) -> RoutePlan:
    """D -> A -> B -> D, con un nodo intermedio en el primer tramo."""
    tramos = [
        RouteLeg("D", "A", resultado(["D", "X", "A"], 200.0)),
        RouteLeg("A", "B", resultado(["A", "B"], 100.0)),
    ]
    if vuelve:
        tramos.append(RouteLeg("B", "D", resultado(["B", "D"], 300.0)))
    return RoutePlan(
        deposito="D", origen="D", tramos=tramos, vuelve_al_deposito=vuelve
    )


def test_orden_de_visita_incluye_el_regreso():
    assert plan_de_ejemplo().orden_visita == ["A", "B", "D"]


def test_entregas_realizadas_excluye_el_regreso():
    assert plan_de_ejemplo().entregas_realizadas == ["A", "B"]
    assert plan_de_ejemplo(vuelve=False).entregas_realizadas == ["A", "B"]


def test_camino_completo_no_repite_los_nodos_de_union():
    """El destino de un tramo es el origen del siguiente: va una sola vez."""
    assert plan_de_ejemplo().camino_completo == ["D", "X", "A", "B", "D"]


def test_distancia_total_suma_los_tramos():
    assert plan_de_ejemplo().distancia_total_metros == 600.0
    assert plan_de_ejemplo(vuelve=False).distancia_total_metros == 300.0


def test_aristas_concatena_todos_los_tramos():
    assert plan_de_ejemplo(vuelve=False).aristas == [
        ("D", "X", 0),
        ("X", "A", 0),
        ("A", "B", 0),
    ]


def test_plan_rechaza_tramos_desconectados():
    """Un recorrido con saltos no es un recorrido: se detecta en el modelo."""
    with pytest.raises(ValueError, match="no son continuos"):
        RoutePlan(
            deposito="D",
            origen="D",
            tramos=[
                RouteLeg("D", "A", resultado(["D", "A"], 100.0)),
                RouteLeg("B", "C", resultado(["B", "C"], 100.0)),
            ],
        )


def test_plan_rechaza_un_primer_tramo_que_no_parte_del_origen():
    with pytest.raises(ValueError, match="primer tramo parte"):
        RoutePlan(
            deposito="D",
            origen="D",
            tramos=[RouteLeg("A", "B", resultado(["A", "B"], 100.0))],
        )


def test_plan_vacio_es_valido_y_no_tiene_distancia():
    plan = RoutePlan(deposito="D", origen="D")
    assert plan.vacio
    assert plan.completo
    assert plan.distancia_total_metros == 0.0
    assert plan.camino_completo == []


def test_plan_con_inalcanzables_no_esta_completo():
    plan = RoutePlan(deposito="D", origen="D", inalcanzables=["Z"])
    assert not plan.completo


# --------------------------------------------------------------------------- #
# unique_nodes
# --------------------------------------------------------------------------- #
def test_unique_nodes_conserva_el_orden_y_quita_repetidos():
    assert unique_nodes(["B", "A", "B", "C", "A"]) == ["B", "A", "C"]


def test_unique_nodes_excluye_el_nodo_indicado():
    assert unique_nodes(["A", "D", "B"], excluir="D") == ["A", "B"]


def test_unique_nodes_con_lista_vacia():
    assert unique_nodes([]) == []
