"""Pruebas del estado del escenario (Estado 1 del módulo principal).

Las funciones probadas son puras sobre un diccionario de estado, de modo que
se verifican sin levantar Streamlit. Cubren las reglas del escenario: primer
clic = depósito, siguientes = entregas, sin duplicados ni puntos fuera de la
red, identidad permanente de cada entrega e invalidación de lo derivado.
"""

from __future__ import annotations

import networkx as nx
import pytest

from core.graph_manager import Zone
from views.selection import (
    CLAVE_CONTADOR,
    CLAVE_DEPOSITO,
    CLAVE_ENTREGAS,
    CLAVE_IDENTIDADES,
    CLAVE_VOLVER,
    CLAVE_ZONA,
    PREFIJO_DERIVADO,
    TOLERANCIA_CLIC_M,
    agregar_entrega,
    definir_deposito,
    definir_volver,
    deposito,
    entregas,
    firma,
    hay_escenario,
    identidad,
    invalidar_derivados,
    letra,
    limpiar_seleccion,
    nodos_validos,
    procesar_clic,
    quitar_entrega,
    sincronizar_estado,
    volver_al_deposito,
)

DERIVADA = f"{PREFIJO_DERIVADO}plan"
OTRA_DERIVADA = f"{PREFIJO_DERIVADO}simulacion"


@pytest.fixture
def grafo() -> nx.MultiDiGraph:
    """Grafo mínimo con los nodos 1, 2 y 3."""
    grafo = nx.MultiDiGraph()
    for nodo in (1, 2, 3):
        grafo.add_node(nodo, x=-58.0, y=-34.0)
    grafo.add_edge(1, 2, key=0, length=100.0)
    return grafo


@pytest.fixture
def zona() -> Zone:
    return Zone("Buenos Aires - Obelisco", -34.6037, -58.3816, 1500)


@pytest.fixture
def otra_zona() -> Zone:
    return Zone("Córdoba - Centro", -31.4201, -64.1888, 1500)


def estado_cargado(zona: Zone) -> dict:
    """Estado con depósito, entregas y resultados ya calculados."""
    estado: dict = {CLAVE_ZONA: zona.slug}
    definir_deposito(estado, 1)
    agregar_entrega(estado, 2)
    agregar_entrega(estado, 3)
    estado[DERIVADA] = "recorrido"
    estado[OTRA_DERIVADA] = "simulacion"
    return estado


# --------------------------------------------------------------------------- #
# Estado derivado
# --------------------------------------------------------------------------- #
def test_invalidar_derivados_borra_todas_las_claves_con_el_prefijo():
    """Ningún componente necesita conocer las claves derivadas de los demás."""
    estado = {DERIVADA: 1, OTRA_DERIVADA: 2, CLAVE_DEPOSITO: 1, "otra_cosa": 3}
    invalidar_derivados(estado)
    assert estado == {CLAVE_DEPOSITO: 1, "otra_cosa": 3}


def test_invalidar_derivados_sobre_un_estado_limpio_no_falla():
    estado: dict = {}
    invalidar_derivados(estado)
    assert estado == {}


# --------------------------------------------------------------------------- #
# Lectura
# --------------------------------------------------------------------------- #
def test_lectura_de_un_estado_vacio():
    assert deposito({}) is None
    assert entregas({}) == []
    assert hay_escenario({}) is False
    assert volver_al_deposito({}) is True


def test_hay_escenario_exige_deposito_y_al_menos_una_entrega():
    assert hay_escenario({CLAVE_DEPOSITO: 1}) is False
    assert hay_escenario({CLAVE_ENTREGAS: [2]}) is False
    assert hay_escenario({CLAVE_DEPOSITO: 1, CLAVE_ENTREGAS: [2]}) is True


def test_entregas_devuelve_una_copia():
    """Modificar la lista devuelta no debe alterar el estado por accidente."""
    estado = {CLAVE_ENTREGAS: [2, 3]}
    entregas(estado).append(99)
    assert estado[CLAVE_ENTREGAS] == [2, 3]


# --------------------------------------------------------------------------- #
# Identidad de las entregas
# --------------------------------------------------------------------------- #
def test_las_letras_siguen_el_orden_alfabetico():
    assert [letra(i) for i in (0, 1, 25, 26, 27, 51, 52)] == [
        "A", "B", "Z", "AA", "AB", "AZ", "BA",
    ]


def test_cada_entrega_recibe_una_letra_al_marcarla(zona):
    estado = estado_cargado(zona)
    assert identidad(estado, 2) == "A"
    assert identidad(estado, 3) == "B"


def test_la_letra_no_cambia_al_quitar_otra_entrega_ni_se_reutiliza(zona):
    """Identidad permanente: quitar A no convierte a B en A."""
    estado = estado_cargado(zona)
    quitar_entrega(estado, 2)
    assert identidad(estado, 3) == "B"
    agregar_entrega(estado, 2)
    assert identidad(estado, 2) == "C"


def test_un_nodo_que_no_es_entrega_no_tiene_letra():
    assert identidad({}, 99) == "?"


# --------------------------------------------------------------------------- #
# Clics: primer clic = depósito, siguientes = entregas
# --------------------------------------------------------------------------- #
def test_el_primer_clic_valido_fija_el_deposito():
    estado: dict = {}
    cambio, mensaje = procesar_clic(estado, 1, 10.0)
    assert cambio is True
    assert deposito(estado) == 1
    assert entregas(estado) == []
    assert "Depósito" in mensaje


def test_los_clics_siguientes_agregan_entregas():
    estado: dict = {}
    procesar_clic(estado, 1, 10.0)
    cambio, mensaje = procesar_clic(estado, 2, 10.0)
    assert cambio is True
    assert entregas(estado) == [2]
    assert "Entrega A" in mensaje


def test_un_clic_lejos_de_la_red_se_rechaza():
    estado: dict = {}
    cambio, mensaje = procesar_clic(estado, 1, TOLERANCIA_CLIC_M + 1)
    assert cambio is False
    assert deposito(estado) is None
    assert "m de la intersección" in mensaje


def test_un_clic_sobre_el_deposito_no_agrega_una_entrega():
    estado: dict = {}
    procesar_clic(estado, 1, 10.0)
    cambio, mensaje = procesar_clic(estado, 1, 10.0)
    assert cambio is False
    assert entregas(estado) == []
    assert "depósito" in mensaje


def test_un_clic_repetido_no_duplica_la_entrega():
    """Dos clics cercanos pueden caer en la misma intersección."""
    estado: dict = {}
    procesar_clic(estado, 1, 10.0)
    procesar_clic(estado, 2, 10.0)
    cambio, mensaje = procesar_clic(estado, 2, 10.0)
    assert cambio is False
    assert entregas(estado) == [2]
    assert "entrega A" in mensaje


def test_reubicar_el_deposito_con_un_clic():
    estado: dict = {}
    procesar_clic(estado, 1, 10.0)
    procesar_clic(estado, 2, 10.0)
    estado[DERIVADA] = "recorrido"
    cambio, _ = procesar_clic(estado, 3, 10.0, reubicar_deposito=True)
    assert cambio is True
    assert deposito(estado) == 3
    assert entregas(estado) == [2]
    assert DERIVADA not in estado


def test_reubicar_el_deposito_sobre_una_entrega_la_quita():
    estado: dict = {}
    procesar_clic(estado, 1, 10.0)
    procesar_clic(estado, 2, 10.0)
    procesar_clic(estado, 2, 10.0, reubicar_deposito=True)
    assert deposito(estado) == 2
    assert entregas(estado) == []
    assert 2 not in estado[CLAVE_IDENTIDADES]


# --------------------------------------------------------------------------- #
# Alta, baja e invalidación
# --------------------------------------------------------------------------- #
def test_agregar_una_entrega_invalida_lo_derivado():
    estado = {CLAVE_ENTREGAS: [2], DERIVADA: "recorrido"}
    assert agregar_entrega(estado, 3) is True
    assert estado[CLAVE_ENTREGAS] == [2, 3]
    assert DERIVADA not in estado


def test_quitar_una_entrega_existente_y_una_inexistente():
    estado = {CLAVE_ENTREGAS: [2, 3], DERIVADA: "recorrido"}
    assert quitar_entrega(estado, 2) is True
    assert estado[CLAVE_ENTREGAS] == [3]
    assert DERIVADA not in estado
    assert quitar_entrega(estado, 99) is False


def test_definir_el_mismo_deposito_no_invalida():
    estado = {CLAVE_DEPOSITO: 1, DERIVADA: "recorrido"}
    assert definir_deposito(estado, 1) is False
    assert estado[DERIVADA] == "recorrido"


def test_cambiar_el_regreso_invalida_lo_derivado():
    estado = {DERIVADA: "recorrido"}
    assert definir_volver(estado, False) is True
    assert estado[CLAVE_VOLVER] is False
    assert DERIVADA not in estado


def test_el_mismo_valor_de_regreso_no_invalida():
    estado = {DERIVADA: "recorrido"}
    assert definir_volver(estado, True) is False
    assert estado[DERIVADA] == "recorrido"


def test_la_firma_cambia_con_cada_dato_del_escenario(zona):
    estado = estado_cargado(zona)
    original = firma(estado)
    for cambio in (
        lambda e: definir_volver(e, False),
        lambda e: agregar_entrega(e, 99),
        lambda e: quitar_entrega(e, 2),
        lambda e: definir_deposito(e, 77),
    ):
        copia = dict(estado)
        cambio(copia)
        assert firma(copia) != original


def test_limpiar_seleccion_conserva_la_zona_y_el_regreso(zona):
    estado = estado_cargado(zona)
    estado[CLAVE_VOLVER] = False
    limpiar_seleccion(estado)
    assert estado == {CLAVE_ZONA: zona.slug, CLAVE_VOLVER: False}
    assert CLAVE_CONTADOR not in estado


# --------------------------------------------------------------------------- #
# Sincronización con el grafo cargado
# --------------------------------------------------------------------------- #
def test_la_misma_zona_no_descarta_nada(grafo, zona):
    estado = estado_cargado(zona)
    assert sincronizar_estado(estado, zona, grafo) is False
    assert estado[CLAVE_DEPOSITO] == 1
    assert estado[CLAVE_ENTREGAS] == [2, 3]
    assert estado[DERIVADA] == "recorrido"


def test_cambiar_de_zona_descarta_el_escenario(grafo, zona, otra_zona):
    estado = estado_cargado(zona)
    assert sincronizar_estado(estado, otra_zona, grafo) is True
    assert estado == {CLAVE_ZONA: otra_zona.slug}


def test_la_primera_carga_no_avisa_de_nada(grafo, zona):
    estado: dict = {}
    assert sincronizar_estado(estado, zona, grafo) is False
    assert estado[CLAVE_ZONA] == zona.slug


def test_un_deposito_ajeno_al_grafo_se_descarta(grafo, zona):
    estado = estado_cargado(zona)
    estado[CLAVE_DEPOSITO] = 999
    assert sincronizar_estado(estado, zona, grafo) is True
    assert CLAVE_DEPOSITO not in estado
    assert DERIVADA not in estado


def test_las_entregas_ajenas_se_descartan_y_las_validas_quedan(grafo, zona):
    """Caso de volver a descargar la zona: algunos nodos cambian de id."""
    estado = estado_cargado(zona)
    estado[CLAVE_ENTREGAS] = [2, 999, 3]
    estado[CLAVE_IDENTIDADES] = {2: "A", 999: "X", 3: "B"}
    assert sincronizar_estado(estado, zona, grafo) is True
    assert estado[CLAVE_ENTREGAS] == [2, 3]
    assert estado[CLAVE_IDENTIDADES] == {2: "A", 3: "B"}
    assert DERIVADA not in estado


def test_nodos_validos_informa_si_descarto_alguno(grafo):
    assert nodos_validos({"k": [1, 2]}, "k", grafo) == ([1, 2], False)
    assert nodos_validos({"k": [1, 999]}, "k", grafo) == ([1], True)
    assert nodos_validos({}, "k", grafo) == ([], False)
