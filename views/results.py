"""Estado 4 del módulo principal: resultados finales de la simulación.

Capa de presentación. Compara el plan original contra lo que efectivamente
ocurrió y distingue con claridad un reparto **completo** de uno que terminó
con entregas inalcanzables: en el segundo caso una distancia menor no es un
ahorro, es un reparto incompleto.
"""

from __future__ import annotations

import html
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

def secuencias(simulacion: Simulation) -> tuple[list[NodeId], list[NodeId]]:
    """Paradas (sin la partida) del plan original y las efectivamente hechas."""
    plan = simulacion.plan_original
    planificado = [] if plan is None else list(plan.orden_visita)
    realizado = [tramo.destino for tramo in simulacion.agent.tramos_recorridos]
    return planificado, realizado


def _subsecuencia_comun(a: list[NodeId], b: list[NodeId]) -> set[NodeId]:
    """Elementos de la subsecuencia común más larga de dos órdenes."""
    largo = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) - 1, -1, -1):
        for j in range(len(b) - 1, -1, -1):
            largo[i][j] = (
                largo[i + 1][j + 1] + 1
                if a[i] == b[j]
                else max(largo[i + 1][j], largo[i][j + 1])
            )
    comunes, i, j = set(), 0, 0
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            comunes.add(a[i])
            i, j = i + 1, j + 1
        elif largo[i + 1][j] >= largo[i][j + 1]:
            i += 1
        else:
            j += 1
    return comunes


def comparar_ordenes(
    planificado: list[NodeId], realizado: list[NodeId], deposito: NodeId
) -> tuple[list[NodeId], list[NodeId]]:
    """Entregas que cambiaron de orden relativo y entregas omitidas.

    El orden relativo se compara solo entre las entregas presentes en las dos
    secuencias: que una parada se corra de número porque antes se omitió otra
    no es un cambio de orden.

    Returns:
        Tupla (movidas, omitidas).
    """
    plan = [n for n in planificado if n != deposito]
    hecho = [n for n in realizado if n != deposito]
    comunes_plan = [n for n in plan if n in hecho]
    comunes_hecho = [n for n in hecho if n in plan]
    en_orden = _subsecuencia_comun(comunes_plan, comunes_hecho)
    movidas = [n for n in comunes_hecho if n not in en_orden]
    omitidas = [n for n in plan if n not in hecho]
    return movidas, omitidas


def interpretar(
    planificado: list[NodeId],
    realizado: list[NodeId],
    deposito: NodeId,
    inalcanzables: list[NodeId],
    pendientes: list[NodeId],
    falta_regreso: bool,
    letras: Mapping[NodeId, str],
) -> list[str]:
    """Conclusiones sobre la comparación; pueden darse varias a la vez."""

    def nombres(nodos: list[NodeId]) -> str:
        return ", ".join(letras.get(n, "?") for n in nodos)

    movidas, omitidas = comparar_ordenes(planificado, realizado, deposito)
    nuevas = [n for n in realizado if n != deposito and n not in planificado]
    textos = []
    if planificado and planificado == realizado:
        textos.append("El orden realizado coincide con el planificado.")
    if inalcanzables:
        textos.append(f"Entregas inalcanzables: {nombres(inalcanzables)}.")
    if pendientes:
        textos.append(f"Entregas que quedaron pendientes: {nombres(pendientes)}.")
    if movidas:
        textos.append(
            "El agente alteró la secuencia de visita: cambió el orden relativo "
            f"de {nombres(movidas)} (marcado con ⇄)."
        )
    elif omitidas:
        textos.append(
            f"Se omitieron entregas ({nombres(omitidas)}), pero las restantes "
            "conservaron su orden relativo."
        )
    if nuevas:
        textos.append(
            f"Se realizaron entregas que el plan no incluía: {nombres(nuevas)}."
        )
    if falta_regreso:
        textos.append("No se cumplió el regreso obligatorio al depósito.")
    return textos


# Tonos con contraste suficiente para texto blanco en claro y en oscuro.
_COLOR_PLANIFICADA = "#5f6b76"
_COLOR_REALIZADA = mc.COLOR_COMPLETADA
_COLOR_MOVIDA = "#b45309"
_COLOR_FALLIDA = "#c62828"
_COLOR_FLECHA = "#8a939c"


def _bloque(texto: str, color: str, ayuda: str, numero_parada: str = "",
            marca: str = "", tachado: bool = False) -> str:
    """Bloque de una parada, con su número encima."""
    contenido = html.escape(texto)
    if tachado:
        contenido = f"<s>{contenido}</s>"
    return (
        '<span style="display:inline-flex;flex-direction:column;'
        'align-items:center;">'
        '<span style="font-size:12px;line-height:16px;height:16px;">'
        f"{numero_parada}</span>"
        f'<span title="{html.escape(ayuda, quote=True)}" style="display:inline-flex;'
        "align-items:center;justify-content:center;gap:4px;height:36px;"
        "min-width:36px;padding:0 8px;box-sizing:border-box;border-radius:6px;"
        f"border:1px solid {_COLOR_FLECHA};background:{color};color:#fff;"
        'font-size:16px;font-weight:600;white-space:nowrap;">'
        f"{contenido}{marca}</span></span>"
    )


def _fila(bloques: list[str]) -> str:
    """Bloques unidos por flechas; pasan de línea sin desplazamiento lateral."""
    flecha = (
        f'<span style="font-size:14px;color:{_COLOR_FLECHA};line-height:36px;'
        'margin-right:6px;">→</span>'
    )
    pasos = "".join(
        '<span style="display:inline-flex;align-items:flex-end;">'
        f"{flecha if indice else ''}{bloque}</span>"
        for indice, bloque in enumerate(bloques)
    )
    return (
        '<div style="display:flex;flex-wrap:wrap;align-items:flex-end;'
        f'gap:8px 6px;margin-top:6px;">{pasos}</div>'
    )


def html_comparacion(
    planificado: list[NodeId],
    realizado: list[NodeId],
    deposito: NodeId,
    total: int,
    completadas: int,
    inalcanzables: list[NodeId],
    pendientes: list[NodeId],
    falta_regreso: bool,
    letras: Mapping[NodeId, str],
    lugares: Mapping[NodeId, str],
) -> str:
    """Sección completa: indicadores, las dos secuencias y su interpretación."""
    movidas, _ = comparar_ordenes(planificado, realizado, deposito)

    def ayuda(nodo: NodeId, situacion: str) -> str:
        nombre = (
            "Depósito" if nodo == deposito else f"Entrega {letras.get(nodo, '?')}"
        )
        partes = [nombre, lugares.get(nodo, ""), situacion]
        return " · ".join(parte for parte in partes if parte)

    def parada(nodo: NodeId, posicion: int, hecha: bool) -> str:
        numero_parada = str(posicion)
        if nodo == deposito:
            return _bloque(
                "DEP", mc.COLOR_DEPOSITO, ayuda(nodo, "regreso"), numero_parada
            )
        etiqueta = letras.get(nodo, "?")
        if not hecha:
            return _bloque(
                etiqueta, _COLOR_PLANIFICADA, ayuda(nodo, "planificada"), numero_parada
            )
        if nodo in movidas:
            return _bloque(
                etiqueta, _COLOR_MOVIDA, ayuda(nodo, "cambió de orden"),
                numero_parada, marca="<span>⇄</span>",
            )
        return _bloque(etiqueta, _COLOR_REALIZADA, ayuda(nodo, "realizada"), numero_parada)

    partida = _bloque("DEP", mc.COLOR_DEPOSITO, ayuda(deposito, "partida"))

    def secuencia(titulo: str, nodos: list[NodeId], hecha: bool) -> str:
        bloques = [partida] + [parada(n, i, hecha) for i, n in enumerate(nodos, 1)]
        return (
            '<div style="margin-top:24px;">'
            f'<div style="font-size:17px;font-weight:600;">{titulo}</div>'
            f"{_fila(bloques)}</div>"
        )

    sin_realizar = [
        _bloque(
            letras.get(n, "?"), _COLOR_FALLIDA, ayuda(n, "inalcanzable"),
            marca="<span>✕</span>", tachado=True,
        )
        for n in inalcanzables
    ] + [
        _bloque(letras.get(n, "?"), _COLOR_PLANIFICADA, ayuda(n, "pendiente"))
        for n in pendientes
    ]
    aparte = ""
    if sin_realizar:
        aparte = (
            '<div style="display:flex;flex-wrap:wrap;align-items:flex-end;'
            'gap:8px;margin-top:8px;">'
            '<span style="font-size:14px;line-height:36px;">Sin realizar:</span>'
            f"{''.join(sin_realizar)}</div>"
        )

    indicadores = "".join(
        f"<span>{nombre}: <strong>{valor}</strong></span>"
        for nombre, valor in (
            ("Entregas planificadas", total),
            ("Entregas realizadas", completadas),
            ("Entregas inalcanzables", len(inalcanzables)),
        )
    )
    conclusiones = "".join(
        f"<div>{html.escape(texto)}</div>"
        for texto in interpretar(
            planificado, realizado, deposito, inalcanzables, pendientes,
            falta_regreso, letras,
        )
    )
    return (
        '<div style="width:100%;box-sizing:border-box;padding:18px;margin:8px 0;'
        'border:1px solid rgba(128,128,128,0.35);border-radius:8px;">'
        '<div style="font-size:22px;font-weight:600;">'
        "Comparación del orden de visita</div>"
        '<div style="display:flex;flex-wrap:wrap;gap:4px 24px;font-size:15px;'
        f'margin-top:8px;">{indicadores}</div>'
        f"{secuencia('Orden planificado', planificado, False)}"
        f"{secuencia('Orden realizado', realizado, True)}"
        f"{aparte}"
        f'<div style="font-size:16px;line-height:1.6;margin-top:20px;">{conclusiones}</div>'
        "</div>"
    )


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


def orden_de_visita(red: RedCargada, simulacion: Simulation) -> None:
    """Comparación del orden planificado y el realizado, a todo el ancho."""
    agente = simulacion.agent
    resumen = simulacion.resumen()
    planificado, realizado = secuencias(simulacion)
    nodos = [agente.deposito] + [e.nodo for e in agente.entregas]
    st.markdown(
        html_comparacion(
            planificado,
            realizado,
            agente.deposito,
            total=resumen.entregas_totales,
            completadas=resumen.entregas_completadas,
            inalcanzables=[e.nodo for e in agente.inalcanzables],
            pendientes=[e.nodo for e in agente.pendientes],
            falta_regreso=sin_regreso(resumen),
            letras=selection.identidades(st.session_state),
            lugares={n: gm.node_label(red.grafo, n) for n in nodos},
        ),
        unsafe_allow_html=True,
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
