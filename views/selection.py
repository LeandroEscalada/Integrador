"""Estado del escenario de reparto: depósito, entregas y regreso al depósito.

Es el **Estado 1** del módulo principal. Todas las funciones son puras sobre
un diccionario de estado (``st.session_state`` en la aplicación, un ``dict``
en las pruebas), de modo que se prueban sin levantar Streamlit. El dibujo y
los controles viven en ``views.operation``.

**Identidad de las entregas.** Cada entrega recibe una letra al marcarla (A,
B, C...) que no cambia aunque se quiten otras ni dependa del orden en que el
planificador decida visitarlas. Así la interfaz distingue la *identidad*
(«entrega C») del *orden de visita* («2.ª parada»), que es justamente lo que
decide la heurística del vecino más cercano.

**Estado derivado.** Todo lo que se calcula a partir del escenario (el
recorrido planificado, el óptimo exacto, la simulación) se guarda bajo el
prefijo ``derivado_``. Cuando el escenario cambia, basta con borrar esas
claves: ningún componente tiene que conocer las claves de los demás.
"""

from __future__ import annotations

from typing import Any, MutableMapping, Optional

import networkx as nx

from core import graph_manager as gm
from models.search_result import NodeId

CLAVE_DEPOSITO = "sel_deposito"
CLAVE_ENTREGAS = "sel_entregas"
CLAVE_IDENTIDADES = "sel_identidades"
CLAVE_CONTADOR = "sel_contador"
CLAVE_VOLVER = "sel_volver"
CLAVE_ZONA = "sel_zona_activa"
# Interruptor «el próximo clic reubica el depósito» y su pedido de apagado.
CLAVE_REUBICAR = "op_reubicar"
CLAVE_REUBICAR_RESET = "op_reubicar_reset"

# Prefijo de todo lo calculado a partir del escenario.
PREFIJO_DERIVADO = "derivado_"

# Distancia máxima entre el clic y la intersección más cercana para aceptar
# el punto. Las manzanas urbanas miden unos 100 m: dentro de la red, todo
# clic queda bastante más cerca de alguna esquina. Más lejos, el clic cayó
# fuera de la zona descargada o sobre un espacio sin calles.
TOLERANCIA_CLIC_M = 120.0


# --------------------------------------------------------------------------- #
# Estado derivado
# --------------------------------------------------------------------------- #
def invalidar_derivados(estado: MutableMapping[str, Any]) -> None:
    """Borra todo lo calculado a partir del escenario, que ya no corresponde."""
    for clave in [c for c in list(estado) if c.startswith(PREFIJO_DERIVADO)]:
        estado.pop(clave, None)


def limpiar_seleccion(estado: MutableMapping[str, Any]) -> None:
    """Borra el depósito, las entregas, sus identidades y todo lo derivado.

    Conserva la preferencia de regreso al depósito: es una configuración del
    reparto, no una marca sobre el mapa.
    """
    for clave in (CLAVE_DEPOSITO, CLAVE_ENTREGAS, CLAVE_IDENTIDADES, CLAVE_CONTADOR):
        estado.pop(clave, None)
    reiniciar_reubicacion(estado)
    invalidar_derivados(estado)


def reiniciar_reubicacion(estado: MutableMapping[str, Any]) -> None:
    """Apaga el modo de reubicar el depósito (pertenece a un escenario)."""
    estado.pop(CLAVE_REUBICAR, None)
    estado.pop(CLAVE_REUBICAR_RESET, None)


def accion_proximo_clic(estado: MutableMapping[str, Any]) -> str:
    """Qué hará el próximo clic sobre el mapa del escenario."""
    if deposito(estado) is None:
        return "seleccionar el depósito"
    if estado.get(CLAVE_REUBICAR):
        return "reubicar el depósito"
    return "agregar una entrega"


def faltantes(estado: MutableMapping[str, Any]) -> list[str]:
    """Datos obligatorios que todavía no se cargaron."""
    falta = []
    if deposito(estado) is None:
        falta.append("el depósito")
    if not entregas(estado):
        falta.append("al menos una entrega")
    return falta


# --------------------------------------------------------------------------- #
# Lectura
# --------------------------------------------------------------------------- #
def deposito(estado: MutableMapping[str, Any]) -> Optional[NodeId]:
    """Nodo del depósito, o None si todavía no se marcó."""
    return estado.get(CLAVE_DEPOSITO)


def entregas(estado: MutableMapping[str, Any]) -> list[NodeId]:
    """Nodos de las entregas marcadas, en el orden en que se cargaron."""
    return list(estado.get(CLAVE_ENTREGAS) or [])


def volver_al_deposito(estado: MutableMapping[str, Any]) -> bool:
    """True si el vehículo debe regresar al depósito (activo por omisión)."""
    return bool(estado.get(CLAVE_VOLVER, True))


def hay_escenario(estado: MutableMapping[str, Any]) -> bool:
    """True si hay un depósito y al menos una entrega: se puede planificar."""
    return deposito(estado) is not None and bool(entregas(estado))


def hay_marcas(estado: MutableMapping[str, Any]) -> bool:
    """True si se marcó algo en el mapa (depósito o alguna entrega)."""
    return deposito(estado) is not None or bool(entregas(estado))


def letra(indice: int) -> str:
    """Letra de identidad para el índice dado: 0 → A, 25 → Z, 26 → AA."""
    texto = ""
    indice += 1
    while indice > 0:
        indice, resto = divmod(indice - 1, 26)
        texto = chr(ord("A") + resto) + texto
    return texto


def identidad(estado: MutableMapping[str, Any], nodo: NodeId) -> str:
    """Letra permanente de una entrega (o «?» si el nodo no es una entrega)."""
    return (estado.get(CLAVE_IDENTIDADES) or {}).get(nodo, "?")


def identidades(estado: MutableMapping[str, Any]) -> dict[NodeId, str]:
    """Copia del mapa nodo → letra de las entregas actuales."""
    return dict(estado.get(CLAVE_IDENTIDADES) or {})


def firma(estado: MutableMapping[str, Any]) -> tuple:
    """Huella del escenario: todo lo que, si cambia, invalida el recorrido.

    Se guarda junto al recorrido planificado. Antes de mostrar un resultado se
    compara contra la huella actual, de modo que nunca se exhibe un recorrido
    calculado para otro escenario (aunque alguna invalidación se omitiera).
    """
    return (
        estado.get(CLAVE_ZONA),
        deposito(estado),
        tuple(entregas(estado)),
        volver_al_deposito(estado),
    )


# --------------------------------------------------------------------------- #
# Alta y baja
# --------------------------------------------------------------------------- #
def motivo_rechazo(estado: MutableMapping[str, Any], nodo: NodeId) -> Optional[str]:
    """Explica por qué el nodo no puede agregarse como entrega, o None si puede."""
    if nodo == deposito(estado):
        return "Ese punto es el depósito."
    if nodo in entregas(estado):
        return f"Ese punto ya es la entrega {identidad(estado, nodo)}."
    return None


def agregar_entrega(estado: MutableMapping[str, Any], nodo: NodeId) -> bool:
    """Agrega una entrega si no es el depósito ni está repetida.

    Returns:
        True si se agregó. Dos clics cercanos en el mapa pueden caer en la
        misma intersección, y visitarla dos veces no agrega nada al recorrido.
    """
    if motivo_rechazo(estado, nodo) is not None:
        return False
    actuales = entregas(estado)
    actuales.append(nodo)
    estado[CLAVE_ENTREGAS] = actuales

    contador = int(estado.get(CLAVE_CONTADOR, 0))
    nombres = identidades(estado)
    nombres[nodo] = letra(contador)
    estado[CLAVE_IDENTIDADES] = nombres
    estado[CLAVE_CONTADOR] = contador + 1

    invalidar_derivados(estado)
    return True


def quitar_entrega(estado: MutableMapping[str, Any], nodo: NodeId) -> bool:
    """Quita una entrega. Su letra no se reutiliza. Returns True si existía."""
    actuales = entregas(estado)
    if nodo not in actuales:
        return False
    actuales.remove(nodo)
    estado[CLAVE_ENTREGAS] = actuales
    nombres = identidades(estado)
    nombres.pop(nodo, None)
    estado[CLAVE_IDENTIDADES] = nombres
    invalidar_derivados(estado)
    return True


def definir_deposito(estado: MutableMapping[str, Any], nodo: NodeId) -> bool:
    """Fija el depósito y lo quita de las entregas si estaba marcado allí.

    Returns:
        True si el depósito cambió.
    """
    if deposito(estado) == nodo:
        return False
    if nodo in entregas(estado):
        quitar_entrega(estado, nodo)
    estado[CLAVE_DEPOSITO] = nodo
    invalidar_derivados(estado)
    return True


def definir_volver(estado: MutableMapping[str, Any], valor: bool) -> bool:
    """Cambia el regreso al depósito. Returns True si cambió (e invalida)."""
    if volver_al_deposito(estado) == bool(valor):
        return False
    estado[CLAVE_VOLVER] = bool(valor)
    invalidar_derivados(estado)
    return True


def procesar_clic(
    estado: MutableMapping[str, Any],
    nodo: NodeId,
    distancia_m: float,
    reubicar_deposito: bool = False,
) -> tuple[bool, str]:
    """Aplica un clic del mapa al escenario.

    Reglas del Estado 1: el primer clic válido fija el depósito; los
    siguientes agregan entregas; con ``reubicar_deposito`` el clic mueve el
    depósito. Se rechazan los clics lejos de la red y los puntos repetidos.

    Returns:
        Tupla (se modificó el escenario, mensaje para el usuario).
    """
    if distancia_m > TOLERANCIA_CLIC_M:
        return False, (
            f"El clic quedó a {distancia_m:.0f} m de la intersección más cercana "
            f"(máximo {TOLERANCIA_CLIC_M:.0f} m). Marcá un punto sobre la red vial."
        )
    if deposito(estado) is None or reubicar_deposito:
        if definir_deposito(estado, nodo):
            return True, "Depósito ubicado."
        return False, "El depósito ya está en ese punto."
    motivo = motivo_rechazo(estado, nodo)
    if motivo is not None:
        return False, motivo
    agregar_entrega(estado, nodo)
    return True, f"Entrega {identidad(estado, nodo)} agregada."


# --------------------------------------------------------------------------- #
# Sincronización con el grafo cargado
# --------------------------------------------------------------------------- #
def nodos_validos(
    estado: MutableMapping[str, Any], clave: str, grafo: nx.Graph
) -> tuple[list[NodeId], bool]:
    """Filtra de una lista guardada en el estado los nodos ajenos al grafo.

    Returns:
        Tupla (nodos que siguen siendo válidos, se descartó alguno).
    """
    guardados: list[NodeId] = list(estado.get(clave) or [])
    validos = [nodo for nodo in guardados if nodo in grafo]
    return validos, len(validos) != len(guardados)


def sincronizar_estado(
    estado: MutableMapping[str, Any], zona: gm.Zone, grafo: nx.Graph
) -> bool:
    """Descarta el escenario cuando deja de corresponder al grafo cargado.

    Los identificadores de nodo pertenecen a un grafo concreto: al cambiar de
    zona (o al volver a descargar la misma) dejan de ser válidos. Se verifica
    por el identificador de la zona y, además, nodo por nodo.

    Returns:
        True si se descartó algo, para poder avisarle al usuario.
    """
    descartado = False

    if estado.get(CLAVE_ZONA) != zona.slug:
        descartado = hay_marcas(estado)
        limpiar_seleccion(estado)
        estado[CLAVE_ZONA] = zona.slug

    actual = deposito(estado)
    if actual is not None and actual not in grafo:
        estado.pop(CLAVE_DEPOSITO, None)
        invalidar_derivados(estado)
        descartado = True

    validos, se_descarto = nodos_validos(estado, CLAVE_ENTREGAS, grafo)
    if se_descarto:
        estado[CLAVE_ENTREGAS] = validos
        nombres = {n: l for n, l in identidades(estado).items() if n in validos}
        estado[CLAVE_IDENTIDADES] = nombres
        invalidar_derivados(estado)
        descartado = True

    return descartado
