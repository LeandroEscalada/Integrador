"""Módulo principal: planificación y simulación inteligente.

Integra en **una sola interfaz** lo que antes eran dos módulos separados que
compartían el escenario. Internamente las responsabilidades siguen separadas
(``core.planner`` planifica, ``core.agent`` y ``core.simulator`` simulan),
pero el usuario recorre un único flujo de cuatro estados:

1. **Escenario** (este archivo): depósito, entregas y regreso.
2. **Planificación** (``views.planning``): el recorrido calculado una vez.
3. **Simulación** (``views.simulation``): avance, cortes y replanificación
   sobre ese mismo plan.
4. **Resultados** (``views.results``): plan original contra recorrido final.

Hay **un único mapa** cuyo contenido depende del estado, a la izquierda (70 %),
y un panel de información y controles a la derecha. El detalle técnico va en
secciones desplegables debajo del mapa.

Capa de presentación: no implementa algoritmos.
"""

from __future__ import annotations

import streamlit as st

from core import graph_manager as gm
from views import map_components as mc
from views import planning, results, selection
from views import session_state as ss
from views import simulation as sim_view
from views.shared import (
    RedCargada,
    boton_confirmado,
    clave_widget,
    guardar_widget,
    mensaje,
    seccion,
)

TITULOS_FASE = {
    ss.ESCENARIO: "Escenario",
    ss.PLANIFICACION: "Planificación",
    ss.SIMULACION_EN_CURSO: "Simulación",
    ss.RESULTADOS: "Resultados",
}

CLAVE_W_VOLVER = "op_w_volver"
CLAVE_VER_ORIGINAL = "op_ver_original"


# --------------------------------------------------------------------------- #
# Encabezado
# --------------------------------------------------------------------------- #
def etapas(fase: str) -> list[tuple[str, str]]:
    """Cada paso del flujo como (texto con su símbolo, situación).

    La situación es «completada», «actual» o «pendiente»; el símbolo (✓, ●, ○)
    permite distinguirlas sin depender del color ni de la opacidad.
    """
    actual = ss.FASES.index(fase)
    resultado = []
    for indice, clave in enumerate(ss.FASES):
        if indice < actual:
            simbolo, situacion = "✓", "completada"
        elif indice == actual:
            simbolo, situacion = "●", "actual"
        else:
            simbolo, situacion = "○", "pendiente"
        resultado.append((f"{simbolo} {indice + 1}. {TITULOS_FASE[clave]}", situacion))
    return resultado


def _pasos(fase: str) -> None:
    """Indicador de los cuatro estados: completados, actual y pendientes."""
    # Sin colores de texto fijos: hereda el del tema (claro u oscuro).
    estilos = {
        "completada": "",
        "actual": f"font-weight:700;border-bottom:3px solid {mc.COLOR_PENDIENTE};",
        "pendiente": "opacity:0.75;",
    }
    partes = [
        f"<span style='{estilos[situacion]}' title='Etapa {situacion}'>{texto}</span>"
        for texto, situacion in etapas(fase)
    ]
    st.markdown(
        "<div style='font-size:1rem;line-height:2;margin:-0.4rem 0 0.6rem 0;'>"
        + "<span style='opacity:0.6'>&nbsp;&nbsp;›&nbsp;&nbsp;</span>".join(partes)
        + "</div>",
        unsafe_allow_html=True,
    )


def _mostrar_aviso() -> None:
    """Muestra el aviso de la última acción (hasta la siguiente)."""
    aviso = ss.aviso_vigente(st.session_state)
    if aviso is not None:
        mensaje(*aviso)


# --------------------------------------------------------------------------- #
# Estado 1: escenario
# --------------------------------------------------------------------------- #
def _al_cambiar_volver() -> None:
    """Copia el control al estado persistente (e invalida si cambió)."""
    selection.definir_volver(st.session_state, st.session_state[CLAVE_W_VOLVER])


def _panel_escenario(red: RedCargada) -> None:
    """Depósito, entregas, regreso y botón de planificar."""
    estado = st.session_state
    grafo = red.grafo
    base = selection.deposito(estado)
    marcadas = selection.entregas(estado)

    # El pedido de apagar la reubicación se atiende antes de dibujar el control.
    if estado.pop(selection.CLAVE_REUBICAR_RESET, False):
        estado[selection.CLAVE_REUBICAR] = False
    with st.container(border=True):
        st.markdown(
            ":material/ads_click: **Próximo clic en el mapa:** "
            f"{selection.accion_proximo_clic(estado)}."
        )

    seccion("Depósito · obligatorio")
    if base is None:
        st.markdown("Sin definir.")
    else:
        st.markdown(gm.node_label(grafo, base))
        st.toggle(
            "Reubicar el depósito",
            key=selection.CLAVE_REUBICAR,
            help="Activado, el próximo clic mueve el depósito. Desactivado, "
            "cada clic agrega una entrega.",
        )

    seccion(f"Entregas ({len(marcadas)}) · obligatorio: al menos una")
    if not marcadas:
        st.markdown("Sin definir.")
    for nodo in marcadas:
        col_texto, col_boton = st.columns([5, 1])
        col_texto.markdown(
            f"**{selection.identidad(estado, nodo)}** · {gm.node_label(grafo, nodo)}"
        )
        if col_boton.button("✕", key=f"op_quitar_{nodo}", help="Quitar esta entrega"):
            selection.quitar_entrega(estado, nodo)
            ss.limpiar_aviso(estado)
            st.rerun()

    estado[CLAVE_W_VOLVER] = selection.volver_al_deposito(estado)
    st.checkbox(
        "Volver al depósito al terminar",
        key=CLAVE_W_VOLVER,
        on_change=_al_cambiar_volver,
        help="Un reparto cierra el circuito: el vehículo regresa a su base.",
    )

    listo = selection.hay_escenario(estado)
    if st.button(
        "Planificar recorrido",
        type="primary",
        width="stretch",
        disabled=not listo,
        key="op_planificar",
    ):
        with st.spinner("Decidiendo el orden de visita y calculando los caminos..."):
            planning.planificar(red)
        st.rerun()
    if not listo:
        mensaje(
            "info",
            "Para planificar falta marcar "
            + " y ".join(selection.faltantes(estado))
            + ".",
        )

    if selection.hay_marcas(estado):

        def borrar() -> None:
            selection.limpiar_seleccion(st.session_state)
            ss.limpiar_aviso(st.session_state)

        boton_confirmado(
            "Borrar todo",
            "borrar_escenario",
            "Se borrarán el depósito y todas las entregas marcadas.",
            borrar,
            peligroso=True,
        )


def _mapa_escenario(mapa, red: RedCargada) -> None:
    """Depósito y entregas marcadas, sin orden (todavía no hay recorrido)."""
    estado = st.session_state
    for nodo in selection.entregas(estado):
        mc.marcador_entrega(
            mapa, red.grafo, nodo, selection.identidad(estado, nodo), mc.COLOR_PENDIENTE
        )
    base = selection.deposito(estado)
    if base is not None:
        mc.marcador_deposito(mapa, red.grafo, base)


def _clic_escenario(red: RedCargada, punto) -> None:
    """Primer clic: depósito; siguientes: entregas (o reubicar el depósito)."""
    if punto is None:
        return
    estado = st.session_state
    if not mc.dentro_de_zona(red.zona, punto[0], punto[1]):
        ss.avisar(estado, "warning", mc.AVISO_FUERA_DE_ZONA)
        st.rerun()
    nodo, distancia = gm.nearest_node_with_distance(red.grafo, punto[0], punto[1])
    reubicar = bool(estado.get(selection.CLAVE_REUBICAR, False))
    cambio, texto = selection.procesar_clic(estado, nodo, distancia, reubicar)
    if reubicar and cambio:
        estado[selection.CLAVE_REUBICAR_RESET] = True
    ss.avisar(estado, "success" if cambio else "warning", texto)
    st.rerun()


LEYENDA_ESCENARIO = [mc.LEYENDA_DEPOSITO, ("punto", mc.COLOR_PENDIENTE, "Entrega")]


# --------------------------------------------------------------------------- #
# Vista
# --------------------------------------------------------------------------- #
def render(red: RedCargada) -> None:
    """Dibuja el módulo principal según el estado del flujo."""
    estado = st.session_state
    st.title("Planificación y simulación inteligente")

    if selection.sincronizar_estado(estado, red.zona, red.grafo):
        ss.avisar(
            estado,
            "info",
            "Se descartaron puntos que no pertenecen a la red cargada.",
        )

    fase = ss.fase_actual(estado)
    _pasos(fase)

    plan = ss.plan_vigente(estado)
    simulacion = ss.simulacion_vigente(estado)

    col_mapa, col_panel = st.columns([7, 3], gap="medium")

    with col_panel:
        st.subheader(TITULOS_FASE[fase])
        _mostrar_aviso()
        if fase == ss.ESCENARIO:
            _panel_escenario(red)
        elif fase == ss.PLANIFICACION:
            planning.panel(red, plan)
        elif fase == ss.SIMULACION_EN_CURSO:
            sim_view.panel(red, simulacion)
        else:
            results.panel(red, simulacion)

    with col_mapa:
        mc.encuadrar_zona_si_falta(estado, mc.MAPA_OPERACION, red.zona)
        mapa = mc.nuevo_mapa(mc.MAPA_OPERACION, red.zona)
        mc.dibujar_limite_zona(mapa, red.zona)
        ver_original = bool(estado.get(CLAVE_VER_ORIGINAL, True))
        if fase == ss.ESCENARIO:
            _mapa_escenario(mapa, red)
            leyenda = LEYENDA_ESCENARIO
        elif fase == ss.PLANIFICACION:
            planning.dibujar_mapa(mapa, red, plan)
            leyenda = planning.LEYENDA
        elif fase == ss.SIMULACION_EN_CURSO:
            sim_view.dibujar_mapa(mapa, red, simulacion, ver_original)
            leyenda = sim_view.elementos_leyenda(
                ver_original,
                bool(simulacion.agent.bloqueos),
                estado.get(ss.CORTE_CANDIDATO) is not None,
            )
        else:
            results.dibujar_mapa(mapa, red, simulacion, ver_original)
            leyenda = results.elementos_leyenda(
                ver_original, bool(simulacion.agent.bloqueos)
            )
        datos = mc.mostrar_mapa(mapa, mc.MAPA_OPERACION)
        if fase in (ss.SIMULACION_EN_CURSO, ss.RESULTADOS):
            st.checkbox(
                "Mostrar el recorrido original (para compararlo)",
                key=clave_widget(CLAVE_VER_ORIGINAL, True),
                on_change=guardar_widget,
                args=(CLAVE_VER_ORIGINAL,),
            )
        mc.leyenda([*leyenda, mc.LEYENDA_LIMITE])

    # El clic se lee siempre (para no reprocesarlo más tarde), pero solo
    # tiene efecto en los estados que lo usan.
    punto = ss.leer_click(estado, mc.MAPA_OPERACION, datos)
    if fase == ss.ESCENARIO:
        _clic_escenario(red, punto)
    elif fase == ss.SIMULACION_EN_CURSO:
        sim_view.procesar_clic(red, punto)

    if fase == ss.PLANIFICACION:
        planning.analisis_tecnico(red, plan)
    elif fase == ss.SIMULACION_EN_CURSO:
        sim_view.bitacora(simulacion)
    elif fase == ss.RESULTADOS:
        results.orden_de_visita(red, simulacion)
        results.detalle(red, simulacion)
