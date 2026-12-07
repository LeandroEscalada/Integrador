"""Estado 3 del módulo principal: simulación y replanificación.

Capa de presentación: no implementa algoritmos ni decide recorridos. Muestra
el avance del vehículo que dirige ``core.simulator`` sobre **el plan original**
del Estado 2 (no se vuelve a planificar al iniciar), y permite cortar y
liberar calles mientras el reparto está en curso.

**Corte de calles en dos pasos.** El modo de corte arranca desactivado. Con él
activo, un clic **selecciona** la calle más cercana (solo si está a menos de
:data:`TOLERANCIA_CORTE_M`) y la resalta; el corte se aplica recién al
confirmarlo, y la selección puede cancelarse. Antes de confirmar se informa si
la calle forma parte del recorrido pendiente (y por lo tanto obligará a
replanificar) o no.
"""

from __future__ import annotations

from typing import Any, Mapping, MutableMapping, Optional

import folium
import networkx as nx
import pandas as pd
import streamlit as st

from core import graph_manager as gm
from core.agent import DeliveryAgent
from core.simulator import BlockOutcome, Simulation, SimulationStatus
from models.search_result import EdgeRef, NodeId
from views import map_components as mc
from views import selection
from views import session_state as ss
from views.shared import (
    RedCargada,
    boton_confirmado,
    kilometros,
    mensaje,
    metros,
    numero,
    seccion,
)

# Distancia máxima entre el clic y la calle para seleccionarla. Un clic más
# lejos no corta nada: elegir «la calle más cercana» a un punto cualquiera
# terminaría cortando una calle que el usuario no señaló.
TOLERANCIA_CORTE_M = 30.0


# --------------------------------------------------------------------------- #
# Funciones puras
# --------------------------------------------------------------------------- #
def seleccionar_calle(
    grafo: nx.Graph, lat: float, lon: float, tolerancia_m: float = TOLERANCIA_CORTE_M
) -> Optional[dict]:
    """Calle candidata a cortar para un clic, o None si no hay ninguna cerca.

    Se busca en **toda** la red, no solo en el recorrido pendiente: así el
    usuario puede cortar también calles que no afectan al reparto, y la
    interfaz distingue un caso del otro.

    Returns:
        Diccionario con la arista elegida, su distancia al clic y las aristas
        del sentido contrario (si la calle es de doble mano).
    """
    arista, distancia = gm.nearest_edge_with_distance(
        grafo, gm.all_edges(grafo), lat, lon, max_distancia_m=tolerancia_m
    )
    if arista is None:
        return None
    return {
        "arista": arista,
        "distancia_m": distancia,
        "contrarias": gm.reverse_edges(grafo, arista),
    }


def agrupar_bloqueos(bloqueos) -> list[list[EdgeRef]]:
    """Agrupa las aristas cortadas por calle (los dos sentidos juntos)."""
    grupos: dict[frozenset, list[EdgeRef]] = {}
    for arista in sorted(bloqueos, key=str):
        grupos.setdefault(frozenset((arista[0], arista[1])), []).append(arista)
    return list(grupos.values())


def cambio_de_distancia(antes_m: float, despues_m: float) -> str:
    """«La distancia total prevista aumentó 420 m (+6,5 %)»."""
    delta = despues_m - antes_m
    if abs(delta) < 0.5:
        return "La distancia total prevista no cambió"
    verbo = "aumentó" if delta > 0 else "disminuyó"
    texto = f"La distancia total prevista {verbo} {metros(abs(delta))}"
    if antes_m > 0:
        texto += f" ({numero(100.0 * delta / antes_m, 1, signo=True)} %)"
    return texto


def describir_corte(
    resultado: BlockOutcome, letras: Mapping[NodeId, str]
) -> tuple[str, str]:
    """Qué pasó con un corte, qué consecuencia tuvo y qué decidió el agente.

    Returns:
        Tupla (tipo de aviso: info, warning o error; texto).
    """
    if resultado.ya_estaba:
        return "info", "Esa calle ya estaba cortada: no cambió nada."
    if not resultado.afectaba:
        return "info", (
            "**Calle cortada.** No forma parte del recorrido pendiente: el agente "
            "mantiene su recorrido y **no hizo falta replanificar**. La distancia "
            "total prevista no cambió."
        )

    cambio = cambio_de_distancia(
        resultado.distancia_prevista_antes_m, resultado.distancia_prevista_despues_m
    )
    if resultado.nuevas_inalcanzables:
        nombres = ", ".join(letras.get(n, "?") for n in resultado.nuevas_inalcanzables)
        return "error", (
            "**Calle cortada.** El agente recalculó el recorrido desde su posición "
            f"actual y **{len(resultado.nuevas_inalcanzables)} entrega(s) quedaron "
            f"sin camino posible** ({nombres}); seguirá con las restantes. {cambio}, "
            "pero **no es comparable** con la anterior: el nuevo recorrido visita "
            "menos entregas."
        )
    return "warning", (
        "**Calle cortada.** El agente recalculó el recorrido desde su posición "
        f"actual. {cambio}."
    )


def describir_liberacion(
    antes_m: float, despues_m: float, recuperadas: list[str]
) -> str:
    """Mensaje tras liberar una calle, con los valores obtenidos."""
    texto = (
        "**Calle liberada.** El agente recalculó el recorrido desde su posición "
        f"actual. {cambio_de_distancia(antes_m, despues_m)}."
    )
    if recuperadas:
        texto += f" Vuelven a estar pendientes: {', '.join(recuperadas)}."
    return texto


def describir_avance(
    calles: int, distancia_m: float, entregadas: list[str], pendientes: int
) -> str:
    """Mensaje tras mover el vehículo."""
    plural = "calle" if calles == 1 else "calles"
    texto = f"El vehículo avanzó {calles} {plural} ({metros(distancia_m)})."
    if entregadas:
        texto += f" **Entrega {', '.join(entregadas)} completada.**"
    texto += f" Entregas pendientes: {pendientes}."
    return texto


def aristas_a_cortar(candidato: Mapping[str, Any], ambos: bool) -> list[EdgeRef]:
    """Aristas que se cortarán al confirmar (y que deben resaltarse)."""
    if ambos:
        return [candidato["arista"], *candidato["contrarias"]]
    return [candidato["arista"]]


def clave_ambos(candidato: Mapping[str, Any]) -> str:
    """Clave del control «los dos sentidos», propia de cada calle elegida."""
    return f"sim_ambos_{candidato['arista']}"


def hay_cambios_que_perder(simulacion: Simulation) -> bool:
    """True si reiniciar descartaría avances o cortes."""
    return bool(
        simulacion.historial
        or simulacion.agent.bloqueos
        or simulacion.registro_cortes
    )

def tabla_bitacora(agente: DeliveryAgent) -> pd.DataFrame:
    """Bitácora del agente como tabla."""
    return pd.DataFrame(
        [
            {"Ciclo": linea.ciclo, "Acción": linea.accion, "Detalle": linea.detalle}
            for linea in agente.bitacora
        ],
        columns=["Ciclo", "Acción", "Detalle"],
    )


def orden_pendiente(agente: DeliveryAgent) -> dict[NodeId, int]:
    """Posición de cada entrega pendiente en el plan vigente (base 1)."""
    pendientes = {e.nodo for e in agente.pendientes}
    destinos = [t.destino for t in agente.tramos_pendientes if t.destino in pendientes]
    return {nodo: numero for numero, nodo in enumerate(destinos, start=1)}


def _letras(estado: MutableMapping[str, Any]) -> dict[NodeId, str]:
    return selection.identidades(estado)


# --------------------------------------------------------------------------- #
# Mapa
# --------------------------------------------------------------------------- #
def dibujar_entregas(
    mapa: folium.Map,
    grafo: nx.Graph,
    agente: DeliveryAgent,
    letras: Mapping[NodeId, str],
    con_orden: bool = True,
) -> None:
    """Entregas coloreadas según su estado y, si se pide, con su orden."""
    orden = orden_pendiente(agente) if con_orden else {}
    for entrega in agente.entregas:
        mc.marcador_entrega(
            mapa,
            grafo,
            entrega.nodo,
            letras.get(entrega.nodo, "?"),
            mc.COLOR_ENTREGA[entrega.estado],
            orden=orden.get(entrega.nodo),
            estado_texto=entrega.estado.value,
        )


def dibujar_original(mapa: folium.Map, grafo: nx.Graph, simulacion: Simulation) -> None:
    """Plan original como una franja gris discontinua.

    Se dibuja primero y más ancha que los demás recorridos: así asoma a los
    costados aun donde el recorrido actual pasa por las mismas calles.
    """
    plan = simulacion.plan_original
    if plan is None:
        return
    mc.dibujar_recorrido(
        mapa,
        grafo,
        plan.aristas,
        mc.COLOR_ORIGINAL,
        peso=12,
        opacidad=0.85,
        guiones="10 8",
        tooltip=f"Recorrido original · {metros(plan.distancia_total_metros)}",
    )


def dibujar_bloqueos(mapa: folium.Map, grafo: nx.Graph, bloqueos) -> None:
    """Calles cortadas en rojo, con la señal de prohibido pasar."""
    mc.dibujar_calles(mapa, grafo, sorted(bloqueos, key=str), mc.COLOR_BLOQUEO, peso=8)
    for grupo in agrupar_bloqueos(bloqueos):
        mc.simbolo_bloqueo(mapa, grafo, grupo[0])


def dibujar_mapa(
    mapa: folium.Map,
    red: RedCargada,
    simulacion: Simulation,
    ver_original: bool = True,
) -> None:
    """Plan original, recorrido hecho y pendiente, cortes, entregas y vehículo."""
    estado = st.session_state
    grafo = red.grafo
    agente = simulacion.agent

    if ver_original:
        dibujar_original(mapa, grafo, simulacion)
    mc.dibujar_recorrido(
        mapa,
        grafo,
        agente.aristas_recorridas,
        mc.COLOR_RECORRIDO_REALIZADO,
        peso=7,
        tooltip=f"Recorrido realizado · {metros(simulacion.distancia_recorrida_m)}",
    )
    mc.dibujar_recorrido(
        mapa,
        grafo,
        agente.aristas_pendientes,
        mc.COLOR_RECORRIDO_PENDIENTE,
        peso=5,
        tooltip=f"Recorrido pendiente · {metros(simulacion.distancia_pendiente_m)}",
    )
    # Las flechas distinguen lo que falta (con sentido) de lo ya hecho.
    mc.dibujar_sentido(
        mapa, grafo, agente.aristas_pendientes, mc.COLOR_RECORRIDO_PENDIENTE
    )
    dibujar_bloqueos(mapa, grafo, agente.bloqueos)

    candidato = estado.get(ss.CORTE_CANDIDATO)
    if candidato is not None:
        # Se resaltan exactamente las aristas que se cortarían, con su sentido.
        elegidas = aristas_a_cortar(
            candidato, bool(estado.get(clave_ambos(candidato), True))
        )
        mc.dibujar_recorrido(
            mapa,
            grafo,
            [candidato["arista"]],
            mc.COLOR_CANDIDATO,
            peso=11,
            opacidad=0.8,
            guiones="6 4",
            tooltip=f"Calle seleccionada · {gm.edge_label(grafo, candidato['arista'])}",
        )
        for arista in elegidas:
            mc.flecha_en_calle(mapa, grafo, arista, mc.COLOR_CANDIDATO)

    dibujar_entregas(mapa, grafo, agente, _letras(estado))
    mc.marcador_deposito(mapa, grafo, agente.deposito)
    mc.marcador_vehiculo(mapa, grafo, agente.posicion)


def elementos_leyenda(
    ver_original: bool, hay_bloqueos: bool, hay_candidato: bool
) -> list[tuple[str, str, str]]:
    """Leyenda con solo lo que el mapa está mostrando."""
    elementos = [
        mc.LEYENDA_DEPOSITO,
        mc.LEYENDA_PENDIENTE,
        mc.LEYENDA_COMPLETADA,
        mc.LEYENDA_INALCANZABLE,
        mc.LEYENDA_VEHICULO,
        mc.LEYENDA_RECORRIDO_PENDIENTE,
        mc.LEYENDA_SENTIDO,
        mc.LEYENDA_RECORRIDO_REALIZADO,
    ]
    if ver_original:
        elementos.append(mc.LEYENDA_ORIGINAL)
    if hay_bloqueos:
        elementos.append(mc.LEYENDA_BLOQUEO)
    if hay_candidato:
        elementos.append(mc.LEYENDA_CANDIDATO)
    return elementos

def procesar_clic(red: RedCargada, punto: Optional[tuple[float, float]]) -> None:
    """Con el modo de corte activo, un clic selecciona (no corta) una calle."""
    estado = st.session_state
    if punto is None or not estado.get("op_modo_corte", False):
        return
    candidato = seleccionar_calle(red.grafo, punto[0], punto[1])
    if candidato is None:
        estado.pop(ss.CORTE_CANDIDATO, None)
        ss.avisar(
            estado,
            "warning",
            f"No hay ninguna calle a menos de {TOLERANCIA_CORTE_M:.0f} m del clic: "
            "no se seleccionó nada.",
        )
    else:
        estado[ss.CORTE_CANDIDATO] = candidato
        ss.limpiar_aviso(estado)
    st.rerun()


# --------------------------------------------------------------------------- #
# Panel lateral
# --------------------------------------------------------------------------- #
def _terminada(simulacion: Simulation) -> bool:
    """True si el reparto terminó.

    Se compara por valor (``==``) y no por identidad: la simulación vive en
    ``session_state`` y, si Streamlit recarga ``core.simulator`` durante la
    sesión, su enumerado ya no es el mismo objeto que el importado aquí.
    """
    return simulacion.estado == SimulationStatus.TERMINADA


def _mover(simulacion: Simulation, avanzar) -> None:
    """Ejecuta un avance, informa qué ocurrió y pasa a resultados al terminar."""
    estado = st.session_state
    antes_m = simulacion.distancia_recorrida_m
    calles_antes = len(simulacion.historial)
    hechas_antes = {e.nodo for e in simulacion.agent.completadas}
    avanzar()
    estado.pop(ss.CORTE_CANDIDATO, None)
    estado.pop(ss.ULTIMO_CORTE, None)
    ss.limpiar_aviso(estado)
    if _terminada(simulacion):
        ss.ir_a(estado, ss.RESULTADOS)
    else:
        letras = _letras(estado)
        ss.avisar(
            estado,
            "info",
            describir_avance(
                len(simulacion.historial) - calles_antes,
                simulacion.distancia_recorrida_m - antes_m,
                [
                    letras.get(e.nodo, "?")
                    for e in simulacion.agent.completadas
                    if e.nodo not in hechas_antes
                ],
                len(simulacion.agent.pendientes),
            ),
        )
    st.rerun()


def _panel_desplazamiento(simulacion: Simulation) -> None:
    """Controles que mueven el vehículo."""
    seccion("Desplazamiento")
    terminada = _terminada(simulacion)
    if st.button(
        "Avanzar hasta la próxima parada",
        type="primary",
        disabled=terminada,
        width="stretch",
        icon=":material/skip_next:",
        key="sim_parada",
    ):
        _mover(simulacion, simulacion.avanzar_hasta_parada)
    if st.button(
        "Avanzar una calle",
        disabled=terminada,
        width="stretch",
        icon=":material/arrow_forward:",
        key="sim_paso",
    ):
        _mover(simulacion, simulacion.avanzar_paso)
    if st.button(
        "Completar reparto",
        disabled=terminada,
        width="stretch",
        icon=":material/fast_forward:",
        key="sim_completar",
    ):
        _mover(simulacion, simulacion.completar)


def _panel_candidato(red: RedCargada, simulacion: Simulation) -> None:
    """Calle seleccionada, a la espera de confirmar o cancelar el corte."""
    estado = st.session_state
    candidato = estado.get(ss.CORTE_CANDIDATO)
    if candidato is None:
        st.caption(
            f"Hacé clic sobre una calle (a menos de {TOLERANCIA_CORTE_M:.0f} m) "
            "para seleccionarla."
        )
        return

    pendientes = set(simulacion.agent.aristas_pendientes)
    st.markdown(
        f"**Calle seleccionada:** {gm.edge_label(red.grafo, candidato['arista'])} "
        f"(a {candidato['distancia_m']:.0f} m del clic)"
    )
    ambos = False
    if candidato["contrarias"]:
        ambos = st.checkbox(
            "Cortar los dos sentidos de circulación",
            value=True,
            key=clave_ambos(candidato),
        )
    aristas = aristas_a_cortar(candidato, ambos)

    if all(a in simulacion.agent.bloqueos for a in aristas):
        mensaje("info", "Esa calle ya está cortada.")
    elif any(a in pendientes for a in aristas):
        mensaje(
            "warning",
            "Forma parte del **recorrido pendiente**: cortarla obliga a replanificar.",
        )
    else:
        mensaje(
            "info", "No forma parte del recorrido pendiente: no requiere replanificar."
        )

    col1, col2 = st.columns(2)
    if col1.button("Confirmar corte", type="primary", width="stretch", key="sim_cortar"):
        estado[ss.ULTIMO_CORTE] = simulacion.bloquear_tramos(aristas)
        estado.pop(ss.CORTE_CANDIDATO, None)
        ss.limpiar_aviso(estado)
        st.rerun()
    if col2.button("Cancelar", width="stretch", key="sim_cancelar_corte"):
        estado.pop(ss.CORTE_CANDIDATO, None)
        ss.limpiar_aviso(estado)
        st.rerun()


def _liberar(simulacion: Simulation, grupo: list[EdgeRef]) -> None:
    """Libera una calle e informa el efecto con los valores obtenidos."""
    estado = st.session_state
    antes_m = simulacion.distancia_recorrida_m + simulacion.distancia_pendiente_m
    sin_camino = {e.nodo for e in simulacion.agent.inalcanzables}
    simulacion.desbloquear_tramos(grupo)
    ahora = {e.nodo for e in simulacion.agent.inalcanzables}
    letras = _letras(estado)
    estado.pop(ss.ULTIMO_CORTE, None)
    ss.avisar(
        estado,
        "info",
        describir_liberacion(
            antes_m,
            simulacion.distancia_recorrida_m + simulacion.distancia_pendiente_m,
            sorted(letras.get(n, "?") for n in sin_camino - ahora),
        ),
    )


def _panel_bloqueos(red: RedCargada, simulacion: Simulation) -> None:
    """Calles cortadas, con la opción de liberarlas."""
    bloqueos = simulacion.agent.bloqueos
    if not bloqueos:
        return
    for grupo in agrupar_bloqueos(bloqueos):
        afecto = any(
            any(a in registro.aristas for a in grupo) and registro.afectaba
            for registro in simulacion.registro_cortes
        )
        sentidos = "ambos sentidos" if len(grupo) > 1 else "un sentido"
        efecto = "↻ obligó a replanificar" if afecto else "○ no afectaba al recorrido"
        col_texto, col_boton = st.columns([3, 2])
        col_texto.markdown(
            f":material/block: **{gm.edge_label(red.grafo, grupo[0])}** · {sentidos}  \n"
            f"{efecto}"
        )
        if col_boton.button("Liberar", key=f"sim_liberar_{grupo[0]}"):
            _liberar(simulacion, grupo)
            st.rerun()


def _panel_estado(simulacion: Simulation) -> None:
    """Indicadores: entregas (principal) y distancias."""
    estado = st.session_state
    agente = simulacion.agent
    hechas, total = len(agente.completadas), len(agente.entregas)

    st.metric("Entregas completadas", f"{hechas} / {total}")
    st.progress(hechas / total if total else 0.0)
    if agente.inalcanzables:
        letras = ", ".join(_letras(estado).get(e.nodo, "?") for e in agente.inalcanzables)
        mensaje("error", f"Entregas inalcanzables: **{letras}**.")

    recorrida = simulacion.distancia_recorrida_m
    pendiente = simulacion.distancia_pendiente_m
    st.markdown(
        "| Distancia | Valor |\n|:---|---:|\n"
        f"| Recorrida | {kilometros(recorrida)} |\n"
        f"| Pendiente | {kilometros(pendiente)} |\n"
        f"| **Total prevista** | **{kilometros(recorrida + pendiente)}** |"
    )
    fraccion = min(1.0, max(0.0, simulacion.progreso))
    st.progress(
        fraccion,
        text=f"Distancia recorrida: {numero(fraccion * 100)} % del total previsto",
    )
    st.caption("Este porcentaje puede cambiar si se modifica el recorrido pendiente.")


def panel(red: RedCargada, simulacion: Simulation) -> None:
    """Novedad, estado del reparto y controles agrupados por finalidad."""
    estado = st.session_state
    agente = simulacion.agent

    ultimo = estado.get(ss.ULTIMO_CORTE)
    if ultimo is not None:
        mensaje(*describir_corte(ultimo, _letras(estado)))

    _panel_estado(simulacion)
    _panel_desplazamiento(simulacion)

    seccion("Modificación del entorno")
    st.markdown(
        f"Calles cortadas: **{len(agrupar_bloqueos(agente.bloqueos))}** · "
        f"Replanificaciones: **{simulacion.replanificaciones}** · "
        f"Entregas inalcanzables: **{len(agente.inalcanzables)}**"
    )
    st.toggle(
        "Seleccionar calle para cortar",
        value=False,
        key="op_modo_corte",
        help="Desactivado, el mapa se puede mover y hacer zoom sin cortar nada.",
    )
    if estado.get("op_modo_corte"):
        _panel_candidato(red, simulacion)
    elif estado.get(ss.CORTE_CANDIDATO) is not None:
        estado.pop(ss.CORTE_CANDIDATO, None)
    _panel_bloqueos(red, simulacion)

    seccion("Gestión del reparto")
    if _terminada(simulacion):
        if st.button("Ver resultados", type="primary", width="stretch", key="sim_ver"):
            ss.ir_a(estado, ss.RESULTADOS)
            st.rerun()

    def reiniciar() -> None:
        simulacion.reiniciar()
        st.session_state.pop(ss.ULTIMO_CORTE, None)
        st.session_state.pop(ss.CORTE_CANDIDATO, None)
        ss.limpiar_aviso(st.session_state)

    boton_confirmado(
        "Reiniciar simulación",
        "reiniciar_simulacion",
        "Se descartarán los avances y los cortes: el vehículo volverá al depósito "
        "con el plan original.",
        reiniciar,
        requiere_confirmacion=hay_cambios_que_perder(simulacion),
        peligroso=True,
    )
    boton_confirmado(
        "Editar escenario",
        "editar_desde_simulacion",
        "Hay una simulación activa. Editar el escenario descarta la simulación "
        "y el recorrido planificado.",
        lambda: ss.editar_escenario(st.session_state),
    )

def bitacora(simulacion: Simulation) -> None:
    """Bitácora del agente, plegada."""
    with st.expander("Bitácora del agente (percepción → planificación → acción)"):
        st.caption(
            "El agente percibe su posición, las entregas pendientes y las calles "
            "cortadas; planifica; avanza; y actualiza su estado. Cada línea es "
            "una decisión o una acción."
        )
        st.dataframe(tabla_bitacora(simulacion.agent), width="stretch", hide_index=True)
