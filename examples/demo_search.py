"""Demostración por consola de los cinco algoritmos de búsqueda.

Ejecuta BFS, DFS, Dijkstra, búsqueda voraz y A* sobre el mismo grafo dirigido
de ejemplo y muestra una tabla comparativa. No requiere conexión a Internet ni
interfaz gráfica: el núcleo de búsqueda funciona de forma independiente.

Uso:
    python examples/demo_search.py
"""

from __future__ import annotations

import sys
from pathlib import Path

# Permite ejecutar el script directamente desde la raíz del proyecto.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import networkx as nx

from algoritmos import ALGORITHMS, INFORMED_ALGORITHMS, astar, dijkstra
from algoritmos.heuristics import is_consistent, null_heuristic, table_heuristic
from models import SearchResult

# --------------------------------------------------------------------------- #
# Grafo de ejemplo (dirigido y ponderado, distancias en metros)
# --------------------------------------------------------------------------- #
ARISTAS: list[tuple[str, str, float]] = [
    ("S", "A", 300),
    ("S", "B", 500),
    ("A", "C", 400),
    ("A", "B", 100),
    ("B", "D", 200),
    ("C", "M", 600),
    ("D", "M", 300),
]

# Tabla heurística admisible y consistente, calculada a mano.
TABLA_HEURISTICA: dict[str, float] = {
    "S": 700,
    "A": 500,
    "B": 400,
    "C": 500,
    "D": 300,
    "M": 0,
}

ORIGEN = "S"
DESTINO = "M"


def construir_grafo() -> nx.DiGraph:
    """Construye el grafo dirigido de ejemplo."""
    grafo = nx.DiGraph()
    for origen, destino, metros in ARISTAS:
        grafo.add_edge(origen, destino, length=metros)
    return grafo


def formatear_tabla(filas: list[list[str]], encabezados: list[str]) -> str:
    """Arma una tabla de texto alineada, sin dependencias externas."""
    columnas = list(zip(*([encabezados] + filas)))
    anchos = [max(len(celda) for celda in columna) for columna in columnas]
    separador = "-+-".join("-" * ancho for ancho in anchos)
    lineas = [
        " | ".join(texto.ljust(ancho) for texto, ancho in zip(encabezados, anchos)),
        separador,
    ]
    lineas.extend(
        " | ".join(texto.ljust(ancho) for texto, ancho in zip(fila, anchos))
        for fila in filas
    )
    return "\n".join(lineas)


def fila_de_resultado(resultado: SearchResult) -> list[str]:
    """Convierte un SearchResult en una fila de la tabla comparativa."""
    distancia = (
        f"{resultado.distancia_metros:.0f}"
        if resultado.distancia_metros is not None
        else "sin camino"
    )
    return [
        resultado.algoritmo,
        "si" if resultado.encontrado else "no",
        distancia,
        str(resultado.cantidad_aristas),
        str(resultado.nodos_expandidos),
        f"{resultado.tiempo_ms:.3f}",
        " -> ".join(str(nodo) for nodo in resultado.camino) or "-",
    ]


def main() -> None:
    """Ejecuta la demostración completa."""
    # La consola de Windows no siempre usa UTF-8; se ajusta si es posible.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    grafo = construir_grafo()
    heuristica = table_heuristic(TABLA_HEURISTICA)

    print("=" * 78)
    print("SmartRoute IA - Demostración del núcleo de búsqueda")
    print("=" * 78)
    print(f"Grafo dirigido: {grafo.number_of_nodes()} nodos, "
          f"{grafo.number_of_edges()} aristas (pesos en metros).")
    for origen, destino, metros in ARISTAS:
        print(f"  {origen} -> {destino}: {metros:.0f} m")
    print()
    print("Tabla heurística h(n) hasta el destino M:")
    print("  " + ", ".join(f"h({nodo})={valor:.0f}" for nodo, valor in TABLA_HEURISTICA.items()))
    consistente = is_consistent(grafo, heuristica, DESTINO)
    print(f"  Consistente (y por lo tanto admisible): {'si' if consistente else 'no'}")
    print()
    print(f"Búsqueda de {ORIGEN} a {DESTINO}")
    print("-" * 78)

    filas: list[list[str]] = []
    resultados: dict[str, SearchResult] = {}
    for nombre, buscar in ALGORITHMS.items():
        # Solo los algoritmos informados reciben la heurística.
        argumento = heuristica if nombre in INFORMED_ALGORITHMS else None
        resultado = buscar(grafo, ORIGEN, DESTINO, argumento)
        resultados[nombre] = resultado
        filas.append(fila_de_resultado(resultado))

    encabezados = [
        "Algoritmo",
        "Hallado",
        "Distancia",
        "Saltos",
        "Expandidos",
        "Tiempo (ms)",
        "Camino",
    ]
    print(formatear_tabla(filas, encabezados))
    print()

    print("Orden de expansión de cada algoritmo:")
    for nombre, resultado in resultados.items():
        orden = " -> ".join(str(nodo) for nodo in resultado.orden_expansion) or "-"
        print(f"  {nombre:9} {orden}")
    print()

    # Verificación adicional: A* con h(n) = 0 debe comportarse como Dijkstra.
    astar_nulo = astar(grafo, ORIGEN, DESTINO, null_heuristic)
    solo_dijkstra = dijkstra(grafo, ORIGEN, DESTINO)
    print("Comprobaciones:")
    print(f"  Distancia óptima esperada (calculada a mano): 900 m")
    print(f"  Dijkstra: {solo_dijkstra.distancia_metros:.0f} m "
          f"por {' -> '.join(solo_dijkstra.camino)}")
    print(f"  A* con heurística: {resultados['A*'].distancia_metros:.0f} m "
          f"({resultados['A*'].nodos_expandidos} nodos expandidos contra "
          f"{solo_dijkstra.nodos_expandidos} de Dijkstra)")
    print(f"  A* con h(n)=0 equivale a costo uniforme: "
          f"{astar_nulo.distancia_metros:.0f} m, "
          f"{astar_nulo.nodos_expandidos} nodos expandidos")
    print(f"  BFS minimiza saltos ({resultados['BFS'].cantidad_aristas}) pero no "
          f"distancia ({resultados['BFS'].distancia_metros:.0f} m)")
    print(f"  La búsqueda voraz halla una solución subóptima: "
          f"{resultados['Voraz'].distancia_metros:.0f} m")
    print()
    print("Nota: los tiempos provienen de una única ejecución y no permiten")
    print("afirmar que un algoritmo sea más rápido que otro. La comparación")
    print("experimental con múltiples ejecuciones corresponde al Módulo 2.")


if __name__ == "__main__":
    main()
