"""Comparador de algoritmos de búsqueda (segundo módulo).

Capa de presentación: no implementa ningún algoritmo ni calcula métricas.
Toma la red cargada y los puntos elegidos, delega en ``core.metrics`` y
muestra los resultados.

Dos modos:

* **Comparación libre**: origen y destino elegidos con clics en el mapa.
* **Tramo de la planificación**: los extremos de un tramo del recorrido
  planificado en el módulo principal. Como el comparador usa la misma red y la
  misma heurística, la distancia de A* coincide con la de ese tramo: es una
  verificación de coherencia entre los dos módulos.

Los resultados se guardan con la **huella** de los parámetros que los
produjeron (zona, modo, origen, destino y repeticiones). Si alguno cambia, la
tabla anterior deja de mostrarse en lugar de presentar números de otro
experimento.
"""

from __future__ import annotations

from typing import Any, Mapping, MutableMapping, Optional

import folium
import plotly.express as px
import streamlit as st

from core import graph_manager as gm
from core.metrics import (
    DISTANCE_TOLERANCE_M,
    AlgorithmBenchmark,
    benchmark,
    best_by,
    to_dataframe,
)
from models.delivery import RoutePlan
from models.search_result import NodeId
from views import map_components as mc
from views import planning, search_trees, selection
from views import session_state as ss
from views.shared import (
    RedCargada,
    clave_widget,
    guardar_widget,
    mensaje,
    metros,
    numero,
)

# Un color por algoritmo, usado en el mapa y en los gráficos para que el
# usuario pueda seguir a cada uno entre las distintas vistas.
COLORES: dict[str, str] = {
    "BFS": "#1f77b4",
    "DFS": "#d62728",
    "Dijkstra": "#2ca02c",
    "Voraz": "#ff7f0e",
    "A*": "#9467bd",
}

# Patrón de cada algoritmo cuando se superpone en el mapa, para no
# distinguirlos solo por el color (None = línea continua).
PATRONES: dict[str, Optional[str]] = {
    "BFS": "2 6",
    "DFS": "14 8",
    "Dijkstra": None,
    "Voraz": "14 5 3 5",
    "A*": "7 5",
}

# Nombres de columna que aclaran que los tiempos son de cómputo.
COLUMNAS_TIEMPO = {
    "Tiempo mediana (ms)": "Cómputo mediana (ms)",
    "Tiempo mín (ms)": "Cómputo mín (ms)",
    "Tiempo máx (ms)": "Cómputo máx (ms)",
}

# Límite de nodos dibujados al visualizar el orden de expansión, para que el
# mapa siga siendo fluido con algoritmos que expanden cientos de nodos.
MAX_NODOS_DIBUJADOS = 800

LIBRE = "Comparación libre"
TRAMO = "Tramo de la planificación"
MODOS = [LIBRE, TRAMO]

ORIGEN = "Origen"
DESTINO = "Destino"

CLAVE_MODO = "cmp_modo"
CLAVE_PROXIMO = "cmp_proximo"
CLAVE_TRAMO = "cmp_tramo"
CLAVE_REPETICIONES = "cmp_repeticiones"
CLAVE_VISIBLE = "cmp_visible"
CLAVE_SUPERPONER = "cmp_superponer"
CLAVE_EXPANSION = "cmp_expansion"

COLOR_ORIGEN = "#2e8540"
COLOR_DESTINO = "#c62828"


# --------------------------------------------------------------------------- #
# Funciones puras
# --------------------------------------------------------------------------- #
def firma_comparacion(
    zona_slug: str,
    modo: str,
    origen: Optional[NodeId],
    destino: Optional[NodeId],
    repeticiones: int,
) -> tuple:
    """Huella de los parámetros experimentales de una comparación."""
    return (zona_slug, modo, origen, destino, int(repeticiones))


def tramos_disponibles(
    plan: Optional[RoutePlan], estado: MutableMapping[str, Any]
) -> list[tuple[str, NodeId, NodeId]]:
    """Tramos del plan como (etiqueta, origen, destino) para elegir uno."""
    if plan is None:
        return []
    opciones = []
    for posicion, tramo in enumerate(plan.tramos, start=1):
        if posicion == 1 or tramo.origen == plan.deposito:
            desde = "Depósito"
        else:
            desde = f"Entrega {selection.identidad(estado, tramo.origen)}"
        hasta = planning.nombre_parada(estado, plan, posicion, tramo.destino)
        opciones.append(
            (
                f"{posicion}. {desde} → {hasta} ({metros(tramo.distancia_metros)})",
                tramo.origen,
                tramo.destino,
            )
        )
    return opciones


def _lista(nombres: list[str]) -> str:
    """«A», «A y B» o «A, B y C»."""
    if len(nombres) <= 1:
        return "".join(nombres)
    return ", ".join(nombres[:-1]) + " y " + nombres[-1]


def conclusiones(comparacion: list[AlgorithmBenchmark]) -> list[str]:
    """Lectura de los resultados que **reconoce los empates**.

    Si varios algoritmos comparten el mejor valor de una métrica, se nombran
    todos; si todos hallaron la misma distancia, no se señala a ninguno como
    «el de mayor distancia».
    """
    halladas = [fila for fila in comparacion if fila.encontrado]
    if not halladas:
        return ["Ningún algoritmo encontró un camino entre los puntos elegidos."]

    lineas = []
    optimos = [fila.algoritmo for fila in halladas if fila.es_optimo]
    lineas.append(
        f"**Costo óptimo alcanzado por:** {_lista(optimos) if optimos else 'ninguno'}."
    )

    menos_exp = best_by(comparacion, "nodos_expandidos")
    valor_exp = next(f.nodos_expandidos for f in halladas if f.algoritmo == menos_exp[0])
    lineas.append(
        f"**Menos nodos expandidos:** {_lista(menos_exp)} "
        f"({numero(valor_exp)} expansiones)."
    )

    menos_saltos = best_by(comparacion, "saltos")
    valor_saltos = next(f.saltos for f in halladas if f.algoritmo == menos_saltos[0])
    lineas.append(
        f"**Menos conexiones:** {_lista(menos_saltos)} ({valor_saltos} saltos)."
    )

    mayor = best_by(
        comparacion, "distancia_metros", mayor=True, tolerancia=DISTANCE_TOLERANCE_M
    )
    if len(mayor) == len(halladas):
        lineas.append(
            "**Distancia:** todos los algoritmos que hallaron camino obtuvieron "
            "la misma distancia."
        )
    else:
        peor = next(f for f in halladas if f.algoritmo == mayor[0])
        exceso = (
            ""
            if peor.exceso_sobre_optimo_pct is None
            else f", un {numero(peor.exceso_sobre_optimo_pct, 1)} % por encima del óptimo"
        )
        lineas.append(
            f"**Mayor distancia:** {_lista(mayor)} "
            f"({metros(peor.distancia_metros)}{exceso})."
        )

    sin_camino = [fila.algoritmo for fila in comparacion if not fila.encontrado]
    if sin_camino:
        lineas.append(f"**Sin camino:** {_lista(sin_camino)}.")
    return lineas


def tabla_resultados(comparacion: list[AlgorithmBenchmark]):
    """Tabla de la comparación, aclarando que los tiempos son de cómputo."""
    return to_dataframe(comparacion).rename(columns=COLUMNAS_TIEMPO)


def exportar_csv(
    comparacion: list[AlgorithmBenchmark], contexto: Mapping[str, Any]
) -> bytes:
    """Tabla de resultados en CSV, con el contexto del experimento.

    Se usa punto y coma como separador y coma decimal, el formato que abre
    directamente una planilla configurada en español. Cada fila repite el
    contexto (zona, extremos, repeticiones) para que el archivo se entienda
    sin la aplicación.
    """
    tabla = tabla_resultados(comparacion)
    for posicion, (columna, valor) in enumerate(contexto.items()):
        tabla.insert(posicion, columna, valor)
    return tabla.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig")


# --------------------------------------------------------------------------- #
# Selección de origen y destino
# --------------------------------------------------------------------------- #
def _extremos(
    red: RedCargada, modo: str, plan: Optional[RoutePlan]
) -> tuple[Optional[NodeId], Optional[NodeId]]:
    """Origen y destino vigentes según el modo."""
    estado = st.session_state
    if modo == LIBRE:
        return estado.get(ss.CMP_ORIGEN), estado.get(ss.CMP_DESTINO)
    opciones = tramos_disponibles(plan, estado)
    if not opciones:
        return None, None
    etiquetas = [opcion[0] for opcion in opciones]
    if estado.get(CLAVE_TRAMO) not in etiquetas:
        estado[CLAVE_TRAMO] = etiquetas[0]
    elegido = st.selectbox(
        "Tramo",
        etiquetas,
        key=clave_widget(CLAVE_TRAMO, etiquetas[0]),
        on_change=guardar_widget,
        args=(CLAVE_TRAMO,),
    )
    _, origen, destino = opciones[etiquetas.index(elegido)]
    return origen, destino


def _panel_libre(red: RedCargada) -> None:
    """Controles del modo libre: qué define el próximo clic y limpiar."""
    estado = st.session_state
    st.radio(
        "El próximo clic define",
        [ORIGEN, DESTINO],
        horizontal=True,
        key=clave_widget(CLAVE_PROXIMO, ORIGEN),
        on_change=guardar_widget,
        args=(CLAVE_PROXIMO,),
    )
    if estado.get(ss.CMP_ORIGEN) is not None or estado.get(ss.CMP_DESTINO) is not None:
        if st.button("Limpiar origen y destino", width="stretch", key="cmp_limpiar"):
            ss.limpiar_comparacion(estado)
            ss.limpiar_aviso(estado, ss.MODULO_COMPARADOR)
            estado[CLAVE_PROXIMO] = ORIGEN
            st.rerun()


def _procesar_clic(red: RedCargada, punto) -> None:
    """En modo libre, el clic fija el origen o el destino."""
    if punto is None:
        return
    estado = st.session_state
    if not mc.dentro_de_zona(red.zona, punto[0], punto[1]):
        ss.avisar(
            estado, "warning", mc.AVISO_FUERA_DE_ZONA, modulo=ss.MODULO_COMPARADOR
        )
        st.rerun()
    nodo, distancia = gm.nearest_node_with_distance(red.grafo, punto[0], punto[1])
    if distancia > selection.TOLERANCIA_CLIC_M:
        ss.avisar(
            estado,
            "warning",
            f"El clic quedó a {distancia:.0f} m de la intersección más cercana "
            f"(máximo {selection.TOLERANCIA_CLIC_M:.0f} m): marcá un punto sobre la "
            "red vial.",
            modulo=ss.MODULO_COMPARADOR,
        )
        st.rerun()
    ss.limpiar_aviso(estado, ss.MODULO_COMPARADOR)
    proximo = estado.get(CLAVE_PROXIMO, ORIGEN)
    if proximo == ORIGEN:
        estado[ss.CMP_ORIGEN] = nodo
        # Tras elegir el origen, el clic siguiente define el destino.
        estado[CLAVE_PROXIMO] = DESTINO
    else:
        estado[ss.CMP_DESTINO] = nodo
    st.rerun()


# --------------------------------------------------------------------------- #
# Mapa
# --------------------------------------------------------------------------- #
def _dibujar_mapa(
    mapa: folium.Map,
    red: RedCargada,
    origen: Optional[NodeId],
    destino: Optional[NodeId],
    comparacion: Optional[list[AlgorithmBenchmark]],
    plan: Optional[RoutePlan],
    modo: str,
) -> None:
    """Puntos elegidos y, si hay resultados vigentes, los caminos hallados."""
    estado = st.session_state
    grafo = red.grafo

    if modo == TRAMO and plan is not None:
        mc.dibujar_recorrido(
            mapa, grafo, plan.aristas, mc.COLOR_ORIGINAL, peso=3, guiones="6 6",
            opacidad=0.6, tooltip="Recorrido planificado",
        )

    if comparacion:
        visible = estado.get(CLAVE_VISIBLE, "A*")
        # El elegido va primero (debajo y más ancho): los superpuestos, con su
        # patrón, quedan visibles encima aunque compartan calles.
        destacado = next((f for f in comparacion if f.algoritmo == visible), None)
        if destacado is not None and destacado.encontrado:
            mc.dibujar_recorrido(
                mapa, grafo, destacado.aristas, COLORES.get(visible, "#888"),
                peso=8, opacidad=0.75,
                tooltip=(
                    f"{visible}: {metros(destacado.distancia_metros)}, "
                    f"{destacado.saltos} saltos, "
                    f"{numero(destacado.nodos_expandidos)} nodos expandidos"
                ),
            )
        if estado.get(CLAVE_SUPERPONER, False):
            for fila in comparacion:
                if fila.encontrado and fila.algoritmo != visible:
                    mc.dibujar_recorrido(
                        mapa, grafo, fila.aristas, COLORES.get(fila.algoritmo, "#888"),
                        peso=4, opacidad=0.9,
                        guiones=PATRONES.get(fila.algoritmo),
                        tooltip=f"{fila.algoritmo} · {metros(fila.distancia_metros)}",
                    )
        fila = next((f for f in comparacion if f.algoritmo == visible), None)
        if fila is not None and estado.get(CLAVE_EXPANSION, False):
            capa = folium.FeatureGroup(name="Nodos expandidos")
            for orden, nodo in enumerate(
                fila.orden_expansion[:MAX_NODOS_DIBUJADOS], start=1
            ):
                folium.CircleMarker(
                    gm.node_coordinates(grafo, nodo),
                    radius=3,
                    color=COLORES.get(fila.algoritmo, "#888"),
                    weight=1,
                    fill=True,
                    fill_opacity=0.55,
                    tooltip=f"Expansión n.º {orden}",
                ).add_to(capa)
            capa.add_to(mapa)

    if origen is not None and origen in grafo:
        mc.marcador_punto(mapa, grafo, origen, ORIGEN, COLOR_ORIGEN)
    if destino is not None and destino in grafo:
        mc.marcador_punto(mapa, grafo, destino, DESTINO, COLOR_DESTINO)


def elementos_leyenda(
    comparacion: Optional[list[AlgorithmBenchmark]],
    visible: str = "A*",
    superponer: bool = False,
    expansion: bool = False,
    plan_dibujado: bool = False,
) -> list[tuple[str, str, str]]:
    """Leyenda con solo lo que el mapa está mostrando."""
    elementos = [
        ("marca:O", COLOR_ORIGEN, "Origen"),
        ("marca:D", COLOR_DESTINO, "Destino"),
    ]
    if plan_dibujado:
        elementos.append(("guiones", mc.COLOR_ORIGINAL, "Recorrido planificado"))
    if not comparacion:
        return elementos
    for fila in comparacion:
        color = COLORES.get(fila.algoritmo, "#888888")
        if fila.algoritmo == visible:
            if fila.encontrado:
                elementos.append(
                    ("linea", color, f"{fila.algoritmo} (elegido, trazo ancho)")
                )
            if expansion:
                elementos.append(
                    ("punto", color, f"Nodos expandidos por {fila.algoritmo}")
                )
        elif superponer and fila.encontrado:
            patron = PATRONES.get(fila.algoritmo)
            tipo = "linea" if patron is None else f"patron:{patron}"
            elementos.append((tipo, color, fila.algoritmo))
    return elementos


# --------------------------------------------------------------------------- #
# Resultados
# --------------------------------------------------------------------------- #
def _mostrar_tabla(
    comparacion: list[AlgorithmBenchmark], contexto: Mapping[str, Any]
) -> None:
    """Tabla comparativa y exportación a CSV."""

    def decimales(cantidad: int):
        return lambda valor: numero(valor, cantidad)

    st.dataframe(
        tabla_resultados(comparacion).style.format(
            {
                "Distancia (m)": decimales(1),
                "Exceso sobre óptimo (%)": decimales(2),
                "Saltos": decimales(0),
                "Nodos expandidos": decimales(0),
                **{columna: decimales(3) for columna in COLUMNAS_TIEMPO.values()},
            },
            na_rep="-",
        ),
        width="stretch",
        hide_index=True,
    )
    st.caption(
        "«Cómputo» es lo que tarda el algoritmo en calcular el camino en esta "
        "computadora, no el tiempo que tardaría un vehículo en recorrerlo (la "
        "aplicación no lo estima)."
    )
    st.download_button(
        "Descargar resultados (CSV)",
        data=exportar_csv(comparacion, contexto),
        file_name="comparacion_algoritmos.csv",
        mime="text/csv",
        icon=":material/download:",
        key="cmp_csv",
    )


def _mostrar_graficos(comparacion: list[AlgorithmBenchmark]) -> None:
    """Gráficos de barras de las tres métricas comparables."""
    halladas = [fila for fila in comparacion if fila.encontrado]
    if not halladas:
        return
    nombres = [fila.algoritmo for fila in halladas]
    colores = {nombre: COLORES.get(nombre, "#888888") for nombre in nombres}
    metricas = [
        ("Distancia del camino (m)", [f.distancia_metros for f in halladas], 0),
        ("Nodos expandidos (cantidad)", [f.nodos_expandidos for f in halladas], 0),
        ("Tiempo de cómputo, mediana (ms)", [f.tiempo_ms_mediana for f in halladas], 3),
    ]
    columnas = st.columns(3)
    for columna, (titulo, valores, cifras) in zip(columnas, metricas):
        figura = px.bar(
            x=nombres,
            y=valores,
            color=nombres,
            color_discrete_map=colores,
            labels={"x": "Algoritmo", "y": titulo},
            title=titulo,
        )
        for barra in figura.data:
            barra.text = [numero(valor, cifras) for valor in barra.y]
            barra.textposition = "auto"
        figura.update_layout(
            showlegend=False,
            height=340,
            margin=dict(t=50, b=20),
            yaxis_title=None,
            separators=",.",
        )
        if cifras == 0:
            # Miles completos en el eje («12.000», no «12k»), como en la tabla.
            figura.update_yaxes(tickformat=",.0f")
        columna.plotly_chart(figura, width="stretch")

def _mostrar_conclusiones(comparacion: list[AlgorithmBenchmark]) -> None:
    """Lectura guiada de los resultados, con el recaudo metodológico."""
    st.markdown("\n".join(f"- {linea}" for linea in conclusiones(comparacion)))
    halladas = [fila for fila in comparacion if fila.encontrado]
    if halladas:
        mensaje(
            "info",
            f"Los tiempos de cómputo son la mediana de {halladas[0].repeticiones} "
            "ejecuciones sobre la misma consulta, descartando una de calentamiento. "
            "**Una sola consulta no alcanza para concluir que un algoritmo sea "
            "superior en general**: para eso hay que repetir la medición sobre "
            "muchos pares origen-destino distintos.",
        )


# --------------------------------------------------------------------------- #
# Vista
# --------------------------------------------------------------------------- #
def render(red: RedCargada) -> None:
    """Dibuja el comparador de algoritmos."""
    estado = st.session_state
    st.title("Comparador de algoritmos de búsqueda")
    st.caption(
        "Ejecuta BFS, DFS, Dijkstra, búsqueda voraz y A* sobre la misma red vial "
        "y entre el mismo origen y destino."
    )
    if ss.sincronizar_comparacion(estado, red.grafo):
        ss.avisar(
            estado,
            "info",
            "Se descartaron puntos ajenos a la red cargada.",
            modulo=ss.MODULO_COMPARADOR,
        )

    plan = ss.plan_vigente(estado)
    col_mapa, col_panel = st.columns([7, 3], gap="medium")

    with col_panel:
        aviso = ss.aviso_vigente(estado, ss.MODULO_COMPARADOR)
        if aviso is not None:
            mensaje(*aviso)

        modo = st.radio(
            "Modo",
            MODOS,
            key=clave_widget(CLAVE_MODO, LIBRE),
            on_change=guardar_widget,
            args=(CLAVE_MODO,),
        )
        if modo == LIBRE:
            _panel_libre(red)
        elif plan is None:
            mensaje(
                "info",
                "No hay un recorrido planificado vigente. Planificá uno en el módulo "
                "**Planificación y simulación** para comparar sus tramos.",
            )
        origen, destino = _extremos(red, modo, plan)

        for etiqueta, nodo in ((ORIGEN, origen), (DESTINO, destino)):
            texto = gm.node_label(red.grafo, nodo) if nodo is not None else "sin definir"
            st.markdown(f"**{etiqueta}:** {texto}")

        repeticiones = st.slider(
            "Repeticiones para medir el cómputo",
            min_value=1,
            max_value=15,
            key=clave_widget(CLAVE_REPETICIONES, 5),
            on_change=guardar_widget,
            args=(CLAVE_REPETICIONES,),
            help="Cuántas veces se ejecuta cada algoritmo para medir cuánto tarda en "
            "calcular. Se informa la mediana: más repeticiones dan una medición "
            "más estable.",
        )

        firma = firma_comparacion(red.zona.slug, modo, origen, destino, repeticiones)
        listo = origen is not None and destino is not None and origen != destino
        if origen is not None and origen == destino:
            mensaje("warning", "El origen y el destino son el mismo punto.")
        if st.button(
            "Ejecutar los cinco algoritmos",
            type="primary",
            width="stretch",
            disabled=not listo,
            key="cmp_ejecutar",
        ):
            with st.spinner("Ejecutando las búsquedas..."):
                resultado = benchmark(
                    red.grafo,
                    origen,
                    destino,
                    heuristic=red.heuristica,
                    repeticiones=repeticiones,
                )
            ss.guardar_comparacion(estado, resultado, firma)
            ss.limpiar_aviso(estado, ss.MODULO_COMPARADOR)
            puntos = [gm.node_coordinates(red.grafo, n) for n in (origen, destino)]
            for fila in resultado:
                if fila.encontrado:
                    puntos += gm.edges_coordinates(red.grafo, fila.aristas)
            mc.encuadrar(estado, mc.MAPA_COMPARADOR, puntos)
            st.rerun()

        comparacion = ss.comparacion_vigente(estado, firma)
        if comparacion is None and estado.get(ss.CMP_RESULTADO) is not None:
            st.caption(
                "Los parámetros cambiaron desde la última ejecución: los resultados "
                "anteriores no se muestran."
            )
        if comparacion:
            st.divider()
            nombres = [fila.algoritmo for fila in comparacion]
            inicial = "A*" if "A*" in nombres else nombres[0]
            if estado.get(CLAVE_VISIBLE) not in nombres:
                estado[CLAVE_VISIBLE] = inicial
            st.selectbox(
                "Algoritmo a visualizar",
                nombres,
                key=clave_widget(CLAVE_VISIBLE, inicial),
                on_change=guardar_widget,
                args=(CLAVE_VISIBLE,),
            )
            st.checkbox(
                "Superponer los demás recorridos",
                key=clave_widget(CLAVE_SUPERPONER, False),
                on_change=guardar_widget,
                args=(CLAVE_SUPERPONER,),
            )
            st.checkbox(
                "Mostrar los nodos expandidos",
                key=clave_widget(CLAVE_EXPANSION, False),
                on_change=guardar_widget,
                args=(CLAVE_EXPANSION,),
            )
            visible = next(
                f for f in comparacion if f.algoritmo == estado.get(CLAVE_VISIBLE)
            )
            if estado.get(CLAVE_EXPANSION) and len(visible.orden_expansion) > MAX_NODOS_DIBUJADOS:
                st.caption(
                    f"Se dibujan los primeros {MAX_NODOS_DIBUJADOS} de "
                    f"{len(visible.orden_expansion)} nodos expandidos."
                )

    with col_mapa:
        mc.encuadrar_zona_si_falta(estado, mc.MAPA_COMPARADOR, red.zona)
        mapa = mc.nuevo_mapa(mc.MAPA_COMPARADOR, red.zona)
        mc.dibujar_limite_zona(mapa, red.zona)
        _dibujar_mapa(mapa, red, origen, destino, comparacion, plan, modo)
        datos = mc.mostrar_mapa(mapa, mc.MAPA_COMPARADOR)
        mc.leyenda(
            [
                *elementos_leyenda(
                    comparacion,
                    estado.get(CLAVE_VISIBLE, "A*"),
                    bool(estado.get(CLAVE_SUPERPONER, False)),
                    bool(estado.get(CLAVE_EXPANSION, False)),
                    plan_dibujado=modo == TRAMO and plan is not None,
                ),
                mc.LEYENDA_LIMITE,
            ]
        )

    punto = ss.leer_click(estado, mc.MAPA_COMPARADOR, datos)
    if modo == LIBRE:
        _procesar_clic(red, punto)

    if not comparacion:
        return
    contexto = {
        "Zona": red.zona.nombre,
        "Radio (m)": red.zona.radio_m,
        "Modo": modo,
        "Origen (nodo)": origen,
        "Origen": gm.node_label(red.grafo, origen),
        "Destino (nodo)": destino,
        "Destino": gm.node_label(red.grafo, destino),
    }
    st.divider()
    st.subheader("Resultados")
    _mostrar_tabla(comparacion, contexto)
    search_trees.render(red, comparacion, origen, destino, COLORES)
    st.subheader("Gráficos y lectura")
    _mostrar_graficos(comparacion)
    _mostrar_conclusiones(comparacion)
