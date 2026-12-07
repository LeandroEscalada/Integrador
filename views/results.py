"""Estado 4 del módulo principal: resultados finales de la simulación.

Capa de presentación. Compara el plan original contra lo que efectivamente
ocurrió y distingue con claridad un reparto **completo** de uno que terminó
con entregas inalcanzables: en el segundo caso una distancia menor no es un
ahorro, es un reparto incompleto.
"""

from __future__ import annotations

from typing import Mapping

import folium
import plotly.graph_objects as go
import streamlit as st

from core import graph_manager as gm
from core.simulator import Simulation, SimulationSummary
from models.search_result import NodeId
from views import map_components as mc
from views import selection
from views import session_state as ss
from views import simulation as sim_view
from views.shared import (
    RedCargada,
    boton_confirmado,
    kilometros,
    mensaje,
    metros,
    numero,
    seccion,
)


# --------------------------------------------------------------------------- #
# Funciones puras
# --------------------------------------------------------------------------- #
def sin_regreso(resumen: SimulationSummary) -> bool:
    """True si debía volver al depósito y terminó en otro lado."""
    return resumen.vuelve_al_deposito and not resumen.en_deposito


def es_comparable(resumen: SimulationSummary) -> bool:
    """True si las dos distancias corresponden al mismo objetivo cumplido.

    Además de visitar las mismas entregas que el plan original
    (``resumen.comparable``), el reparto no puede haber quedado a medias: sin
    el regreso, el recorrido sale más corto sin ser mejor.
    """
    return (
        resumen.comparable
        and resumen.entregas_pendientes == 0
        and not sin_regreso(resumen)
    )


def veredicto(resumen: SimulationSummary) -> tuple[str, str]:
    """Clasifica el final del reparto en tres situaciones distintas.

    Completo; incompleto por entregas sin realizar; o con todas las entregas
    hechas pero sin el regreso obligatorio al depósito.

    Returns:
        Tupla (tipo de aviso: success, warning o error; texto).
    """
    total = resumen.entregas_totales
    todas = (
        "se realizó la única entrega" if total == 1
        else f"se realizaron las {total} entregas"
    )
    if resumen.reparto_completo:
        regreso = " y regresó al depósito" if resumen.vuelve_al_deposito else ""
        return "success", (
            f"**Reparto completo:** {todas}{regreso}."
        )
    if resumen.entregas_completadas == total and sin_regreso(resumen):
        return "warning", (
            f"**Entregas completas, sin regreso al depósito:** {todas}, "
            "pero el vehículo no pudo volver a su base."
        )
    partes = []
    if resumen.entregas_inalcanzables:
        partes.append(f"{resumen.entregas_inalcanzables} inalcanzable(s)")
    if resumen.entregas_pendientes:
        partes.append(f"{resumen.entregas_pendientes} pendiente(s)")
    if sin_regreso(resumen):
        partes.append("sin regreso al depósito")
    detalle = ", ".join(partes) or "incompleto"
    tipo = "error" if resumen.entregas_completadas == 0 else "warning"
    return tipo, (
        f"**Reparto incompleto:** {resumen.entregas_completadas} de {total} "
        f"entregas realizadas ({detalle})."
    )


def grafico_distancias(resumen: SimulationSummary) -> go.Figure:
    """Barras: distancia del plan original contra la efectivamente recorrida."""
    valores = [
        resumen.distancia_plan_original_m / 1000,
        resumen.distancia_recorrida_m / 1000,
    ]
    figura = go.Figure(
        go.Bar(
            x=valores,
            y=["Planificada", "Recorrida"],
            orientation="h",
            text=[f"{numero(v, 2)} km" for v in valores],
            # Afuera de la barra: sobre la trama el rótulo no se lee.
            textposition="outside",
            cliponaxis=False,
            marker=dict(
                color=[mc.COLOR_ORIGINAL, mc.COLOR_RECORRIDO_REALIZADO],
                # La trama distingue las barras sin depender del color.
                pattern=dict(shape=["/", ""]),
            ),
            hoverinfo="y+text",
        )
    )
    figura.update_layout(
        title="Distancia planificada y recorrida (km)",
        height=230,
        margin=dict(t=45, b=35, l=10, r=10),
        xaxis=dict(title="Distancia (km)", range=[0, max(valores) * 1.15 or 1]),
        yaxis=dict(autorange="reversed"),
        separators=",.",
    )
    return figura

def secuencia_realizada(simulacion: Simulation, letras: Mapping[NodeId, str]) -> str:
    """Orden en que se hicieron efectivamente las paradas («B → A → Depósito»)."""
    agente = simulacion.agent
    paradas = []
    for tramo in agente.tramos_recorridos:
        if tramo.destino == agente.deposito:
            paradas.append("Depósito")
        else:
            paradas.append(letras.get(tramo.destino, "?"))
    return " → ".join(paradas) or "—"


def secuencia_original(simulacion: Simulation, letras: Mapping[NodeId, str]) -> str:
    """Orden de paradas del plan original."""
    plan = simulacion.plan_original
    if plan is None:
        return "—"
    paradas = [
        "Depósito" if nodo == plan.deposito else letras.get(nodo, "?")
        for nodo in plan.orden_visita
    ]
    return " → ".join(paradas) or "—"


# --------------------------------------------------------------------------- #
# Mapa
# --------------------------------------------------------------------------- #
def dibujar_mapa(
    mapa: folium.Map,
    red: RedCargada,
    simulacion: Simulation,
    ver_original: bool = True,
) -> None:
    """Recorrido original contra recorrido final, con el estado de cada entrega."""
    grafo = red.grafo
    agente = simulacion.agent
    if ver_original:
        sim_view.dibujar_original(mapa, grafo, simulacion)
    mc.dibujar_recorrido(
        mapa,
        grafo,
        agente.aristas_recorridas,
        mc.COLOR_RECORRIDO_REALIZADO,
        peso=6,
        tooltip=f"Recorrido final · {metros(simulacion.distancia_recorrida_m)}",
    )
    mc.dibujar_sentido(
        mapa, grafo, agente.aristas_recorridas, mc.COLOR_RECORRIDO_REALIZADO
    )
    sim_view.dibujar_bloqueos(mapa, grafo, agente.bloqueos)
    sim_view.dibujar_entregas(
        mapa, grafo, agente, selection.identidades(st.session_state), con_orden=False
    )
    mc.marcador_deposito(mapa, grafo, agente.deposito)
    mc.marcador_vehiculo(mapa, grafo, agente.posicion)


def elementos_leyenda(
    ver_original: bool, hay_bloqueos: bool
) -> list[tuple[str, str, str]]:
    """Leyenda con solo lo que el mapa está mostrando."""
    elementos = [
        mc.LEYENDA_DEPOSITO,
        mc.LEYENDA_COMPLETADA,
        mc.LEYENDA_INALCANZABLE,
        mc.LEYENDA_VEHICULO,
        ("linea", mc.COLOR_RECORRIDO_REALIZADO, "Recorrido final"),
        ("flecha", mc.COLOR_RECORRIDO_REALIZADO, "Sentido de marcha"),
    ]
    if ver_original:
        elementos.append(mc.LEYENDA_ORIGINAL)
    if hay_bloqueos:
        elementos.append(mc.LEYENDA_BLOQUEO)
    return elementos


# --------------------------------------------------------------------------- #
# Panel lateral
# --------------------------------------------------------------------------- #
def panel(red: RedCargada, simulacion: Simulation) -> None:
    """Resultados del reparto y acciones para repetir o empezar de nuevo."""
    estado = st.session_state
    resumen = simulacion.resumen()
    letras = selection.identidades(estado)

    mensaje(*veredicto(resumen))

    col1, col2 = st.columns(2)
    col1.metric("Distancia planificada", kilometros(resumen.distancia_plan_original_m))
    col2.metric("Distancia recorrida", kilometros(resumen.distancia_recorrida_m))
    st.metric(
        "Entregas completadas",
        f"{resumen.entregas_completadas} / {resumen.entregas_totales}",
    )
    if es_comparable(resumen):
        # Sin diferencia apreciable no se muestra variación: una flecha junto a
        # un 0 % sugeriría un cambio que no existió.
        sin_cambio = abs(resumen.sobrecosto_m) < 0.5
        porcentaje = (
            None
            if sin_cambio or resumen.sobrecosto_pct is None
            else f"{numero(resumen.sobrecosto_pct, 1, signo=True)} %"
        )
        diferencia = (
            "0 m" if sin_cambio else f"{numero(resumen.sobrecosto_m, signo=True)} m"
        )
        st.metric(
            "Diferencia con el plan original",
            diferencia,
            delta=porcentaje,
            # Un reparto que no se completó nunca se pinta como una mejora.
            delta_color="inverse" if resumen.reparto_completo else "off",
        )
    else:
        st.markdown(
            "**Diferencia con el plan original: no comparable.** El recorrido final "
            "no cumplió el mismo objetivo que el planificado, así que una distancia "
            "menor no es un ahorro."
        )
    st.markdown(
        f"Inalcanzables: **{resumen.entregas_inalcanzables}** · "
        f"Cortes de calle: **{resumen.cortes_aplicados}** · "
        f"Replanificaciones: **{resumen.replanificaciones}**"
    )
    st.caption(
        f"Orden planificado: {secuencia_original(simulacion, letras)}  \n"
        f"Orden realizado: {secuencia_realizada(simulacion, letras)}"
    )

    seccion("Qué hacer ahora")

    def repetir() -> None:
        simulacion.reiniciar()
        estado.pop(ss.ULTIMO_CORTE, None)
        ss.ir_a(estado, ss.SIMULACION_EN_CURSO)

    boton_confirmado(
        "Repetir con el mismo plan",
        "repetir_simulacion",
        "Se descartarán estos resultados y el vehículo volverá al depósito con "
        "el plan original, sin cortes.",
        repetir,
        tipo="primary",
    )
    boton_confirmado(
        "Volver al recorrido planificado",
        "volver_al_plan",
        "Se descartarán estos resultados; el recorrido planificado se conserva.",
        lambda: ss.descartar_simulacion(st.session_state),
    )
    boton_confirmado(
        "Configurar un nuevo escenario",
        "nuevo_desde_resultados",
        "Se descartarán el recorrido planificado y estos resultados.",
        lambda: ss.editar_escenario(st.session_state),
    )


def detalle(red: RedCargada, simulacion: Simulation) -> None:
    """Gráfico comparativo (si corresponde) y, plegados, cortes y bitácora."""
    resumen = simulacion.resumen()
    if es_comparable(resumen):
        st.plotly_chart(grafico_distancias(resumen), width="stretch")
    if simulacion.registro_cortes:
        with st.expander("Cortes aplicados"):
            letras = selection.identidades(st.session_state)
            for posicion, corte in enumerate(simulacion.registro_cortes, start=1):
                _, texto = sim_view.describir_corte(corte, letras)
                st.markdown(
                    f"**{posicion}. {gm.edge_label(red.grafo, corte.arista)}** — {texto}"
                )
    sim_view.bitacora(simulacion)
