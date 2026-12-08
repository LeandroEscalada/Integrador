"""Árboles de búsqueda de los cinco algoritmos, debajo de la tabla comparativa.

Capa de presentación: el árbol lo arma ``core.search_tree`` a partir del
resultado de cada algoritmo; aquí solo se dibuja, con una pestaña por
algoritmo.
"""

from __future__ import annotations

from typing import Mapping, Optional, Sequence

import plotly.graph_objects as go
import streamlit as st

from algoritmos import INFORMED_ALGORITHMS
from core import graph_manager as gm
from core.metrics import AlgorithmBenchmark
from core.search_tree import SearchTree, TreeNode, build_search_tree
from models.search_result import NodeId
from views.shared import RedCargada, clave_widget, guardar_widget, metros, numero

CLAVE_DETALLE = "cmp_arbol_detalle"

COMPLETO = "Árbol completo"
# Opciones de detalle y cuántas expansiones dibuja cada una (None = todas).
DETALLES: dict[str, Optional[int]] = {
    COMPLETO: None,
    "Primeras 15": 15,
    "Primeras 40": 40,
    "Primeras 100": 100,
}

# Con más nodos que estos, los números de expansión se superponen.
MAX_ETIQUETAS = 80

# Cómo elige cada algoritmo el próximo nodo: explica la forma de su árbol.
REGLAS: dict[str, str] = {
    "BFS": "Cola FIFO: expande por niveles de profundidad.",
    "DFS": "Pila LIFO: sigue una rama hasta el fondo antes de volver.",
    "Dijkstra": "Expande el nodo de menor costo acumulado g(n).",
    "Voraz": "Expande el nodo que parece más cercano al destino, el de menor h(n).",
    "A*": "Expande el nodo de menor f(n) = g(n) + h(n).",
}

COLOR_RAMA = "#9aa0a6"
COLOR_ORIGEN = "#2e8540"
COLOR_DESTINO = "#c62828"


def detalle_nodo(
    nodo: TreeNode,
    algoritmo: str,
    nombre: str,
    destino: NodeId,
    h: Optional[float],
) -> str:
    """Texto que aparece al pasar el cursor sobre un nodo del árbol."""
    if nodo.padre is None:
        estado = "Origen (raíz)"
    elif nodo.nodo == destino:
        estado = "Destino"
    elif nodo.orden is None:
        estado = "Generado, sin expandir"
    else:
        estado = "Expandido"
    if nodo.orden is not None:
        estado += f" · expansión n.º {numero(nodo.orden)}"
    lineas = [
        f"<b>{nombre}</b>",
        estado,
        f"Profundidad: {nodo.profundidad}",
        f"g(n) = {metros(nodo.g)}",
    ]
    if h is not None:
        lineas.append(f"h(n) = {metros(h)}")
        if algoritmo == "A*":
            lineas.append(f"f(n) = {metros(nodo.g + h)}")
    return "<br>".join(lineas)


def _traza_ramas(
    pares: Sequence[tuple[TreeNode, TreeNode]], nombre: str, color: str, ancho: float
) -> go.Scatter:
    """Todas las ramas de un mismo estilo en una sola traza."""
    x: list[Optional[float]] = []
    y: list[Optional[int]] = []
    for padre, hijo in pares:
        x += [padre.x, hijo.x, None]
        y += [padre.profundidad, hijo.profundidad, None]
    return go.Scatter(
        x=x, y=y, mode="lines", name=nombre, hoverinfo="skip",
        line=dict(color=color, width=ancho),
    )


def figura_arbol(
    arbol: SearchTree,
    algoritmo: str,
    color: str,
    camino: Sequence[NodeId],
    destino: NodeId,
    textos: Mapping[NodeId, str],
) -> go.Figure:
    """Dibujo del árbol: raíz arriba y un nivel por profundidad.

    El camino solución se marca con trazo ancho. Origen, destino, expandidos y
    pendientes se distinguen además por la forma, no solo por el color.
    """
    por_nodo = {nodo.nodo: nodo for nodo in arbol.nodos}
    tramos_camino = set(zip(camino, camino[1:]))
    ramas: list[tuple[TreeNode, TreeNode]] = []
    solucion: list[tuple[TreeNode, TreeNode]] = []
    for nodo in arbol.nodos:
        if nodo.padre is None:
            continue
        par = (por_nodo[nodo.padre], nodo)
        (solucion if (nodo.padre, nodo.nodo) in tramos_camino else ramas).append(par)

    figura = go.Figure()
    figura.add_trace(_traza_ramas(ramas, "Ramas exploradas", COLOR_RAMA, 1))
    if solucion:
        figura.add_trace(_traza_ramas(solucion, "Camino solución", color, 4))

    etiquetar = len(arbol.nodos) <= MAX_ETIQUETAS
    tamano = 11 if etiquetar else 6
    raiz = [n for n in arbol.nodos if n.padre is None]
    meta = [n for n in arbol.nodos if n.nodo == destino and n.padre is not None]
    resto = [n for n in arbol.nodos if n.padre is not None and n.nodo != destino]
    grupos = [
        ("Expandidos", [n for n in resto if n.orden is not None], "circle", color, tamano),
        (
            "Generados sin expandir",
            [n for n in resto if n.orden is None],
            "circle-open",
            COLOR_RAMA,
            tamano,
        ),
        ("Origen", raiz, "square", COLOR_ORIGEN, 14),
        ("Destino", meta, "diamond", COLOR_DESTINO, 15),
    ]
    for nombre, nodos, forma, relleno, medida in grupos:
        if not nodos:
            continue
        figura.add_trace(
            go.Scatter(
                x=[n.x for n in nodos],
                y=[n.profundidad for n in nodos],
                mode="markers+text" if etiquetar else "markers",
                name=nombre,
                text=["" if n.orden is None else str(n.orden) for n in nodos],
                textposition="middle right",
                hovertext=[textos[n.nodo] for n in nodos],
                hoverinfo="text",
                marker=dict(symbol=forma, color=relleno, size=medida),
            )
        )

    figura.update_layout(
        title=dict(text=f"Árbol de búsqueda de {algoritmo}", y=0.98),
        height=520,
        margin=dict(t=80, b=10, l=10, r=10),
        legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0),
        hovermode="closest",
    )
    figura.update_xaxes(visible=False)
    figura.update_yaxes(
        title="Profundidad", autorange="reversed", showgrid=False, zeroline=False
    )
    return figura


def _resumen(fila: AlgorithmBenchmark, arbol: SearchTree) -> str:
    """Cifras del árbol completo, aunque se esté viendo recortado."""
    camino = (
        f"camino de {numero(fila.saltos)} saltos"
        if fila.encontrado
        else "no halló camino"
    )
    return (
        f"{numero(arbol.expandidos)} nodos expandidos · "
        f"{numero(arbol.generados)} generados · "
        f"profundidad máxima {numero(arbol.profundidad_maxima)} · {camino}."
    )


def render(
    red: RedCargada,
    comparacion: list[AlgorithmBenchmark],
    origen: NodeId,
    destino: NodeId,
    colores: Mapping[str, str],
) -> None:
    """Sección «Árboles de búsqueda», con una pestaña por algoritmo."""
    st.subheader("Árboles de búsqueda")
    st.caption(
        "La raíz es el origen y cada nodo cuelga del nodo desde el que se lo "
        "alcanzó. Los números indican el orden de expansión (se ven en las vistas "
        "con pocos nodos). Pasá el cursor sobre un nodo para ver sus datos; "
        "arrastrá un rectángulo para acercar y hacé doble clic para volver."
    )
    detalle = st.radio(
        "Detalle",
        list(DETALLES),
        horizontal=True,
        key=clave_widget(CLAVE_DETALLE, COMPLETO),
        on_change=guardar_widget,
        args=(CLAVE_DETALLE,),
    )
    limite = DETALLES[detalle]

    pestanas = st.tabs([fila.algoritmo for fila in comparacion])
    for pestana, fila in zip(pestanas, comparacion):
        arbol = build_search_tree(origen, fila.arbol, fila.orden_expansion, limite)
        informado = fila.algoritmo in INFORMED_ALGORITHMS
        textos = {
            n.nodo: detalle_nodo(
                n,
                fila.algoritmo,
                gm.node_label(red.grafo, n.nodo),
                destino,
                red.heuristica(red.grafo, n.nodo, destino) if informado else None,
            )
            for n in arbol.nodos
        }
        with pestana:
            st.markdown(f"{REGLAS.get(fila.algoritmo, '')} {_resumen(fila, arbol)}")
            st.plotly_chart(
                figura_arbol(
                    arbol,
                    fila.algoritmo,
                    colores.get(fila.algoritmo, "#888888"),
                    fila.camino,
                    destino,
                    textos,
                ),
                width="stretch",
                key=f"cmp_arbol_{fila.algoritmo}",
            )
