"""Núcleo de inteligencia artificial: algoritmos de búsqueda.

Los cinco algoritmos están implementados manualmente y comparten la misma
interfaz::

    algoritmo(grafo, origen, destino, heuristic=None) -> SearchResult

Esto permite ejecutarlos de forma intercambiable (por ejemplo, en el
comparador de algoritmos) sin que el resto del sistema conozca sus detalles
internos. Este paquete no depende de la interfaz gráfica ni de los servicios
cartográficos externos.
"""

from algoritmos.astar import astar
from algoritmos.bfs import bfs
from algoritmos.common import Heuristic
from algoritmos.dfs import dfs
from algoritmos.dijkstra import dijkstra
from algoritmos.greedy import greedy

# Registro nombre -> función, utilizado por la demostración y, más adelante,
# por el comparador de algoritmos de la interfaz.
ALGORITHMS: dict[str, object] = {
    "BFS": bfs,
    "DFS": dfs,
    "Dijkstra": dijkstra,
    "Voraz": greedy,
    "A*": astar,
}

# Algoritmos que utilizan una función heurística.
INFORMED_ALGORITHMS = ("Voraz", "A*")

__all__ = [
    "ALGORITHMS",
    "INFORMED_ALGORITHMS",
    "Heuristic",
    "astar",
    "bfs",
    "dfs",
    "dijkstra",
    "greedy",
]
