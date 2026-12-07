"""Estado 2 del módulo principal: el recorrido planificado.

Capa de presentación: no implementa algoritmos ni decide órdenes de visita.
Muestra el plan que calculó ``core.planner`` (una sola vez, al pulsar
«Planificar») y ofrece iniciar la simulación **con ese mismo plan**. El
detalle algorítmico (búsquedas A*, nodos expandidos, comparación contra el
óptimo exacto) queda en una sección de análisis técnico desplegable.
"""

from __future__ import annotations

from typing import Any, MutableMapping

import folium
import networkx as nx
import pandas as pd
import streamlit as st

from core import graph_manager as gm
from core import planner
from core.agent import DeliveryAgent
from core.simulator import Simulation
from models.delivery import RoutePlan
from models.search_result import NodeId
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


# --------------------------------------------------------------------------- #
# Funciones puras de presentación
# --------------------------------------------------------------------------- #
def es_regreso(plan: RoutePlan, numero: int) -> bool:
    """True si el tramo número ``numero`` (base 1) es el regreso al depósito."""
    return plan.vuelve_al_deposito and numero == plan.cantidad_tramos


def orden_de_visita(plan: RoutePlan) -> dict[NodeId, int]:
    """Posición (base 1) de cada entrega en el orden de visita del plan."""
    return {nodo: numero for numero, nodo in enumerate(plan.entregas_realizadas, start=1)}


def nombre_parada(
    estado: MutableMapping[str, Any], plan: RoutePlan, numero: int, nodo: NodeId
) -> str:
    """«Entrega C» o «Depósito» para el destino de un tramo."""
    if es_regreso(plan, numero) or nodo == plan.deposito:
        return "Depósito"
    return f"Entrega {selection.identidad(estado, nodo)}"


def tabla_de_tramos(
    plan: RoutePlan,
    estado: MutableMapping[str, Any] | None = None,
    grafo: nx.Graph | None = None,
) -> pd.DataFrame:
    """Tabla del recorrido, tramo por tramo, con sus métricas de búsqueda."""
    estado = estado if estado is not None else {}
    filas = []
    for numero, tramo in enumerate(plan.tramos, start=1):
        fila = {
            "Parada": numero,
            "Destino": nombre_parada(estado, plan, numero, tramo.destino),
        }
        if grafo is not None:
            fila["Ubicación"] = gm.node_label(grafo, tramo.destino)
        fila.update(
            {
                "Distancia (m)": tramo.distancia_metros,
                "Saltos": len(tramo.camino) - 1,
                "Nodos expandidos": tramo.nodos_expandidos,
                "Cómputo A* (ms)": tramo.resultado.tiempo_ms,
            }
        )
        filas.append(fila)
    return pd.DataFrame(filas)


def estado_planificacion(plan: RoutePlan, regreso_pedido: bool) -> tuple[str, str]:
    """Situación del plan como (tipo de aviso, texto)."""
    if plan.vacio:
        return "error", (
            "**Sin recorrido:** ninguna entrega es alcanzable desde el depósito."
        )
    if not plan.completo:
        return "warning", (
            "**Planificación parcial:** hay entregas sin camino posible."
        )
    if regreso_pedido and not plan.vuelve_al_deposito:
        return "warning", (
            "**Planificación sin regreso:** no hay camino de vuelta al depósito."
        )
    return "success", "**Planificación completa:** todas las entregas son alcanzables."


def estado_regreso(plan: RoutePlan, regreso_pedido: bool) -> str:
    """Qué pasa con el regreso al depósito en este plan."""
    if not regreso_pedido:
        return "no solicitado"
    if plan.vuelve_al_deposito:
        return f"incluido como último tramo ({metros(plan.tramos[-1].distancia_metros)})"
    return "solicitado, pero no hay camino posible"


def etiqueta_tramo(
    estado: MutableMapping[str, Any], plan: RoutePlan, numero_tramo: int
) -> str:
    """«2. Entrega A → Entrega C (850 m)»."""
    tramo = plan.tramos[numero_tramo - 1]
    if numero_tramo == 1 or tramo.origen == plan.deposito:
        desde = "Depósito"
    else:
        desde = f"Entrega {selection.identidad(estado, tramo.origen)}"
    hasta = nombre_parada(estado, plan, numero_tramo, tramo.destino)
    return f"{numero_tramo}. {desde} → {hasta} ({metros(tramo.distancia_metros)})"


# --------------------------------------------------------------------------- #
# Acciones
# --------------------------------------------------------------------------- #
def planificar(red: RedCargada) -> RoutePlan:
    """Calcula el plan original **una sola vez** y lo guarda en el estado.

    No se ejecuta el agente para obtener una bitácora: el agente actúa recién
    en la simulación, y lo hace sobre este mismo plan.
    """
    estado = st.session_state
    plan = planner.plan_route(
        red.grafo,
        selection.deposito(estado),
        selection.entregas(estado),
        heuristic=red.heuristica,
        volver_al_deposito=selection.volver_al_deposito(estado),
    )
    ss.guardar_plan(estado, plan)
    puntos = gm.edges_coordinates(red.grafo, plan.aristas)
    puntos += [gm.node_coordinates(red.grafo, n) for n in selection.entregas(estado)]
    puntos.append(gm.node_coordinates(red.grafo, plan.deposito))
    mc.encuadrar(estado, mc.MAPA_OPERACION, puntos)
    return plan


def iniciar_simulacion(red: RedCargada, plan: RoutePlan) -> Simulation:
    """Crea la simulación a partir del plan original, sin replanificar."""
    estado = st.session_state
    nombres = {
        nodo: f"Entrega {letra}" for nodo, letra in selection.identidades(estado).items()
    }
    agente = DeliveryAgent(
        red.grafo,
        plan.deposito,
        selection.entregas(estado),
        heuristic=red.heuristica,
        volver_al_deposito=selection.volver_al_deposito(estado),
        nombres=nombres,
    )
    simulacion = Simulation(agente)
    simulacion.iniciar(plan)
    ss.guardar_simulacion(estado, simulacion)
    return simulacion



# --------------------------------------------------------------------------- #
# Mapa
# --------------------------------------------------------------------------- #
def dibujar_mapa(mapa: folium.Map, red: RedCargada, plan: RoutePlan) -> None:
    """Recorrido planificado, depósito y entregas con su orden de visita."""
    estado = st.session_state
    grafo = red.grafo
    elegido = estado.get(ss.TRAMO_VISIBLE, 0)
    if not 0 < elegido <= plan.cantidad_tramos:
        elegido = 0
    mc.dibujar_recorrido(
        mapa,
        grafo,
        plan.aristas,
        mc.COLOR_RECORRIDO_PENDIENTE,
        peso=3 if elegido else 5,
        opacidad=0.35 if elegido else 0.85,
        tooltip=f"Recorrido planificado · {metros(plan.distancia_total_metros)}",
    )
    if elegido:
        aristas = plan.tramos[elegido - 1].aristas
        mc.dibujar_recorrido(
            mapa,
            grafo,
            aristas,
            mc.COLOR_RECORRIDO_PENDIENTE,
            peso=8,
            opacidad=1.0,
            tooltip=etiqueta_tramo(estado, plan, elegido),
        )
    else:
        aristas = plan.aristas
    mc.dibujar_sentido(mapa, grafo, aristas, mc.COLOR_RECORRIDO_PENDIENTE)
    orden = orden_de_visita(plan)
    for nodo in selection.entregas(estado):
        inalcanzable = nodo in plan.inalcanzables
        mc.marcador_entrega(
            mapa,
            grafo,
            nodo,
            selection.identidad(estado, nodo),
            mc.COLOR_INALCANZABLE if inalcanzable else mc.COLOR_PENDIENTE,
            orden=orden.get(nodo),
            estado_texto="inalcanzable" if inalcanzable else "",
        )
    mc.marcador_deposito(mapa, grafo, plan.deposito)


LEYENDA = [
    mc.LEYENDA_DEPOSITO,
    mc.LEYENDA_PENDIENTE,
    mc.LEYENDA_INALCANZABLE,
    ("linea", mc.COLOR_RECORRIDO_PENDIENTE, "Recorrido planificado"),
    mc.LEYENDA_SENTIDO,
]


# --------------------------------------------------------------------------- #
# Panel lateral
# --------------------------------------------------------------------------- #
def panel(red: RedCargada, plan: RoutePlan) -> None:
    """Resultado operativo, detalle del recorrido y acciones."""
    estado = st.session_state
    grafo = red.grafo
    total = len(selection.entregas(estado))
    regreso_pedido = selection.volver_al_deposito(estado)

    # Nivel principal.
    mensaje(*estado_planificacion(plan, regreso_pedido))
    col1, col2 = st.columns(2)
    col1.metric("Distancia planificada", kilometros(plan.distancia_total_metros))
    col2.metric("Entregas alcanzables", f"{len(plan.entregas_realizadas)} / {total}")

    if st.button(
        "Iniciar simulación",
        type="primary",
        width="stretch",
        disabled=plan.vacio,
        icon=":material/play_arrow:",
        key="op_iniciar_sim",
    ):
        iniciar_simulacion(red, plan)
        st.rerun()

    # Nivel complementario.
    if not plan.completo:
        letras = ", ".join(selection.identidad(estado, n) for n in plan.inalcanzables)
        mensaje(
            "error",
            f"Entregas inalcanzables: **{letras}**. No existe camino hasta ellas; "
            "el resto del reparto se planificó igual.",
        )
    seccion("Orden de visita")
    lineas = []
    for posicion, tramo in enumerate(plan.tramos, start=1):
        destino = nombre_parada(estado, plan, posicion, tramo.destino)
        lineas.append(
            f"{posicion}. **{destino}** · {gm.node_label(grafo, tramo.destino)} "
            f"({metros(tramo.distancia_metros)})"
        )
    st.markdown("\n".join(lineas) or "—")
    st.markdown(f"**Regreso al depósito:** {estado_regreso(plan, regreso_pedido)}.")
    if plan.tramos:
        st.selectbox(
            "Ver un tramo en el mapa",
            list(range(plan.cantidad_tramos + 1)),
            format_func=lambda n: (
                "Todo el recorrido" if n == 0 else etiqueta_tramo(estado, plan, n)
            ),
            key=ss.TRAMO_VISIBLE,
        )

    st.write("")
    boton_confirmado(
        "Editar escenario",
        "editar_desde_plan",
        "Editar el escenario descarta el recorrido planificado.",
        lambda: ss.editar_escenario(st.session_state),
    )

# --------------------------------------------------------------------------- #
# Análisis técnico
# --------------------------------------------------------------------------- #
def analisis_tecnico(red: RedCargada, plan: RoutePlan) -> None:
    """Detalle algorítmico de la planificación, plegado por omisión."""
    estado = st.session_state
    with st.expander("Análisis técnico de la planificación"):
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Búsquedas A*", plan.evaluaciones_astar)
        col2.metric(
            "Cómputo de la planificación",
            f"{numero(plan.tiempo_planificacion_ms, 1)} ms",
            help="Tiempo de ejecución de las búsquedas en la computadora; no es "
            "el tiempo de viaje del vehículo, que la aplicación no estima.",
        )
        col3.metric("Nodos expandidos", numero(plan.nodos_expandidos))
        col4.metric("Tramos", plan.cantidad_tramos)
        st.caption(
            f"El orden lo decide la heurística del **vecino más cercano**, midiendo "
            f"la cercanía con la distancia real por calles (A*). Las "
            f"{plan.evaluaciones_astar} búsquedas incluyen las comparaciones "
            f"descartadas al elegir cada vecino; {plan.cantidad_tramos} forman el "
            f"recorrido final. Los nodos expandidos son los de esos tramos."
        )
        informe = red.admisibilidad
        if informe.es_admisible:
            st.markdown(
                "**Admisibilidad de la heurística:** Haversine no sobrestima en "
                f"ninguna de las {numero(informe.aristas_evaluadas)} aristas "
                f"(peor relación {numero(informe.peor_relacion, 4)})."
            )
        else:
            st.markdown(
                "**Admisibilidad de la heurística:** Haversine sobrestima en "
                f"{numero(informe.violaciones)} aristas; A* usó Haversine × "
                f"{numero(informe.factor_correccion, 4)} para corregirlo."
            )
        st.markdown("**Detalle de tramos**")
        st.dataframe(
            tabla_de_tramos(plan, estado, red.grafo).style.format(
                {
                    "Distancia (m)": lambda v: numero(v, 1),
                    "Cómputo A* (ms)": lambda v: numero(v, 3),
                }
            ),
            width="stretch",
            hide_index=True,
        )
        _seccion_optimo(red, plan)


def _seccion_optimo(red: RedCargada, plan: RoutePlan) -> None:
    """Comparación opcional contra el recorrido óptimo por fuerza bruta."""
    estado = st.session_state
    entregas = selection.entregas(estado)
    st.markdown("**Calidad de la heurística del vecino más cercano**")

    if len(entregas) > planner.MAX_ENTREGAS_FUERZA_BRUTA:
        st.caption(
            f"La comparación exacta admite hasta {planner.MAX_ENTREGAS_FUERZA_BRUTA} "
            f"entregas (hay {len(entregas)}: serían {len(entregas)}! permutaciones)."
        )
        return
    if not plan.completo:
        st.caption(
            "La comparación exacta requiere que todas las entregas sean alcanzables."
        )
        return

    optimo = estado.get(ss.OPTIMO)
    if optimo is None:
        if st.button(
            f"Calcular el óptimo exacto ({len(entregas)}! permutaciones)",
            key="op_calcular_optimo",
        ):
            with st.spinner("Evaluando todas las permutaciones..."):
                try:
                    estado[ss.OPTIMO] = planner.optimal_route(
                        red.grafo,
                        plan.deposito,
                        entregas,
                        heuristic=red.heuristica,
                        volver_al_deposito=selection.volver_al_deposito(estado),
                    )
                except ValueError as error:
                    mensaje("warning", f"No se pudo calcular el óptimo exacto: {error}")
                    return
            st.rerun()
        return

    exceso = planner.excess_over_optimal(plan, optimo)
    col1, col2, col3 = st.columns(3)
    col1.metric("Vecino más cercano", kilometros(plan.distancia_total_metros))
    col2.metric("Óptimo (fuerza bruta)", kilometros(optimo.distancia_total_metros))
    col3.metric(
        "Exceso sobre el óptimo", "-" if exceso is None else f"{numero(exceso, 1)} %"
    )
    if exceso is not None and exceso <= 0.001:
        mensaje(
            "success",
            "En este caso la heurística encontró **el recorrido óptimo**. No está "
            "garantizado: depende de la disposición de los puntos.",
        )
    elif exceso is not None:
        mensaje(
            "info",
            f"El vecino más cercano recorrió "
            f"{metros(plan.distancia_total_metros - optimo.distancia_total_metros)} más "
            f"que el óptimo ({numero(exceso, 1)} %): es el precio de decidir de forma "
            "voraz.",
        )

    def secuencia(recorrido: RoutePlan) -> str:
        return " → ".join(
            selection.identidad(estado, nodo) for nodo in recorrido.entregas_realizadas
        )

    st.caption(
        f"Orden del vecino más cercano: {secuencia(plan)}  \n"
        f"Orden óptimo: {secuencia(optimo)}  \n"
        f"Búsquedas A* del cálculo exacto: {optimo.evaluaciones_astar}."
    )
