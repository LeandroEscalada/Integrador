"""Medición y comparación del rendimiento de los algoritmos de búsqueda.

Este módulo define *cómo* se compara, que es el aporte metodológico del
Módulo 2. Tres decisiones lo resumen:

1. La distancia, los saltos y los nodos expandidos son **deterministas**: se
   toman de una sola ejecución, porque repetirlos no aporta información.
2. Solo el **tiempo** se repite, y se informa la **mediana** con su mínimo y
   máximo. El promedio se contamina con cualquier interrupción del sistema
   operativo; la mediana es robusta frente a esos valores atípicos.
3. Se descartan ejecuciones de **calentamiento** antes de medir, porque la
   primera paga cachés de CPU y resolución de atributos que no forman parte
   del costo real del algoritmo.

Nunca se afirma que un algoritmo es más rápido que otro a partir de una
ejecución aislada: por eso todo resultado informa su cantidad de repeticiones.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from typing import Optional

import networkx as nx
import pandas as pd

from algoritmos import ALGORITHMS, INFORMED_ALGORITHMS, Heuristic
from models.search_result import EdgeRef, NodeId, SearchResult

# Algoritmo de referencia para el costo óptimo: Dijkstra garantiza el camino
# de costo mínimo con pesos no negativos, sin depender de ninguna heurística.
REFERENCE_ALGORITHM = "Dijkstra"

DEFAULT_REPETITIONS = 5
DEFAULT_WARMUPS = 1

# Tolerancia para considerar iguales dos distancias en metros. Dos caminos
# distintos de igual longitud pueden sumar sus tramos en otro orden y diferir
# en el último decimal por redondeo de punto flotante: sin tolerancia, un
# camino óptimo podría informarse como «0,000000001 % peor que el óptimo».
DISTANCE_TOLERANCE_M = 1e-6


@dataclass(frozen=True)
class AlgorithmBenchmark:
    """Métricas de un algoritmo sobre una consulta origen-destino concreta.

    Attributes:
        algoritmo: Nombre del algoritmo.
        encontrado: Si halló un camino.
        distancia_metros: Costo real del camino hallado, o None.
        saltos: Cantidad de conexiones (aristas) del camino.
        nodos_expandidos: Expansiones efectivas realizadas.
        tiempo_ms_mediana: Mediana del tiempo de ejecución.
        tiempo_ms_min: Mínimo observado.
        tiempo_ms_max: Máximo observado.
        repeticiones: Ejecuciones medidas (sin contar el calentamiento).
        exceso_sobre_optimo_pct: Cuánto se excede respecto del óptimo, en
            porcentaje. 0.0 significa que el camino es óptimo.
        camino: Nodos del recorrido.
        aristas: Aristas concretas del recorrido (con su clave), para dibujar
            la calle exacta que eligió el algoritmo entre aristas paralelas.
        orden_expansion: Nodos en el orden en que fueron expandidos.
        mensaje: Información adicional del resultado.
        arbol: Árbol de búsqueda (``hijo -> (padre, peso)``).
    """

    algoritmo: str
    encontrado: bool
    distancia_metros: Optional[float]
    saltos: int
    nodos_expandidos: int
    tiempo_ms_mediana: float
    tiempo_ms_min: float
    tiempo_ms_max: float
    repeticiones: int
    exceso_sobre_optimo_pct: Optional[float] = None
    camino: list[NodeId] = field(default_factory=list)
    orden_expansion: list[NodeId] = field(default_factory=list)
    mensaje: str = ""
    aristas: list[EdgeRef] = field(default_factory=list)
    distancia_optima_metros: Optional[float] = None
    arbol: dict[NodeId, tuple[NodeId, float]] = field(default_factory=dict)

    @property
    def es_optimo(self) -> bool:
        """True si el camino iguala al costo óptimo de referencia.

        Se compara en metros con :data:`DISTANCE_TOLERANCE_M`, no exigiendo un
        exceso exactamente nulo (ver la nota de esa constante).
        """
        if self.distancia_metros is None or self.distancia_optima_metros is None:
            return False
        return (
            abs(self.distancia_metros - self.distancia_optima_metros)
            <= DISTANCE_TOLERANCE_M
        )


def measure_algorithm(
    graph: nx.Graph,
    origen: NodeId,
    destino: NodeId,
    nombre: str,
    heuristic: Optional[Heuristic] = None,
    repeticiones: int = DEFAULT_REPETITIONS,
    calentamientos: int = DEFAULT_WARMUPS,
) -> tuple[SearchResult, list[float]]:
    """Ejecuta un algoritmo varias veces y devuelve su resultado y sus tiempos.

    Args:
        graph: Grafo sobre el que buscar.
        origen: Nodo inicial.
        destino: Nodo objetivo.
        nombre: Clave del algoritmo en ``ALGORITHMS``.
        heuristic: Heurística a usar; se pasa solo a los algoritmos informados.
        repeticiones: Ejecuciones medidas (mínimo 1).
        calentamientos: Ejecuciones previas descartadas.

    Returns:
        Tupla (último resultado, lista de tiempos en milisegundos).

    Raises:
        ValueError: Si el algoritmo no existe o las repeticiones son inválidas.
    """
    if nombre not in ALGORITHMS:
        raise ValueError(f"Algoritmo desconocido: {nombre!r}.")
    if repeticiones < 1:
        raise ValueError("Se requiere al menos una repetición.")
    if calentamientos < 0:
        raise ValueError("El calentamiento no puede ser negativo.")

    buscar = ALGORITHMS[nombre]
    # Los algoritmos no informados ignoran la heurística, pero se les pasa
    # None explícitamente para dejar claro que no la usan.
    argumento = heuristic if nombre in INFORMED_ALGORITHMS else None

    for _ in range(calentamientos):
        buscar(graph, origen, destino, argumento)

    tiempos: list[float] = []
    resultado: Optional[SearchResult] = None
    for _ in range(repeticiones):
        resultado = buscar(graph, origen, destino, argumento)
        tiempos.append(resultado.tiempo_ms)

    assert resultado is not None  # garantizado por repeticiones >= 1
    return resultado, tiempos


def benchmark(
    graph: nx.Graph,
    origen: NodeId,
    destino: NodeId,
    heuristic: Optional[Heuristic] = None,
    repeticiones: int = DEFAULT_REPETITIONS,
    calentamientos: int = DEFAULT_WARMUPS,
) -> list[AlgorithmBenchmark]:
    """Compara los cinco algoritmos sobre la misma consulta.

    Todos reciben exactamente el mismo grafo, origen y destino, y se miden con
    el mismo criterio: es la condición para que la comparación sea válida.

    Returns:
        Una lista de :class:`AlgorithmBenchmark`, en el orden de ``ALGORITHMS``.
    """
    crudos: dict[str, tuple[SearchResult, list[float]]] = {}
    for nombre in ALGORITHMS:
        crudos[nombre] = measure_algorithm(
            graph, origen, destino, nombre, heuristic, repeticiones, calentamientos
        )

    # Costo óptimo de referencia, para calcular el exceso de cada algoritmo.
    referencia, _ = crudos[REFERENCE_ALGORITHM]
    optimo = referencia.distancia_metros if referencia.encontrado else None

    comparacion: list[AlgorithmBenchmark] = []
    for nombre, (resultado, tiempos) in crudos.items():
        comparacion.append(
            AlgorithmBenchmark(
                algoritmo=nombre,
                encontrado=resultado.encontrado,
                distancia_metros=resultado.distancia_metros,
                saltos=resultado.cantidad_aristas,
                nodos_expandidos=resultado.nodos_expandidos,
                tiempo_ms_mediana=statistics.median(tiempos),
                tiempo_ms_min=min(tiempos),
                tiempo_ms_max=max(tiempos),
                repeticiones=repeticiones,
                exceso_sobre_optimo_pct=_exceso_porcentual(
                    resultado.distancia_metros, optimo
                ),
                camino=list(resultado.camino),
                orden_expansion=list(resultado.orden_expansion),
                mensaje=resultado.mensaje,
                aristas=list(resultado.aristas),
                distancia_optima_metros=optimo,
                arbol=dict(resultado.arbol),
            )
        )
    return comparacion


def _exceso_porcentual(
    distancia: Optional[float], optimo: Optional[float]
) -> Optional[float]:
    """Exceso porcentual de una distancia respecto del costo óptimo.

    Devuelve None cuando no hay camino o no hay referencia con la que
    comparar. Un óptimo de 0 metros (origen igual al destino) también da None,
    porque el porcentaje no está definido.
    """
    if distancia is None or optimo is None or optimo <= 0:
        return None
    if abs(distancia - optimo) <= DISTANCE_TOLERANCE_M:
        return 0.0
    return (distancia - optimo) / optimo * 100


def best_by(
    comparacion: list[AlgorithmBenchmark],
    atributo: str,
    mayor: bool = False,
    tolerancia: float = 0.0,
) -> list[str]:
    """Algoritmos que alcanzan el mejor valor de una métrica, **con empates**.

    Elegir «el» mejor con ``min()`` devuelve solo el primero de la lista
    cuando hay empate, y la interfaz terminaría atribuyéndole a un único
    algoritmo un resultado que comparten varios. Aquí se devuelven todos los
    que quedan a ``tolerancia`` del mejor valor.

    Args:
        comparacion: Resultados de :func:`benchmark`.
        atributo: Nombre del atributo de :class:`AlgorithmBenchmark`.
        mayor: True para buscar el máximo en lugar del mínimo.
        tolerancia: Diferencia máxima para considerar dos valores iguales.

    Returns:
        Nombres de los algoritmos empatados en el mejor valor, en el orden de
        la comparación. Lista vacía si ningún algoritmo halló camino.
    """
    halladas = [
        fila
        for fila in comparacion
        if fila.encontrado and getattr(fila, atributo) is not None
    ]
    if not halladas:
        return []
    valores = [float(getattr(fila, atributo)) for fila in halladas]
    mejor = max(valores) if mayor else min(valores)
    return [
        fila.algoritmo
        for fila, valor in zip(halladas, valores)
        if abs(valor - mejor) <= tolerancia
    ]


def to_dataframe(comparacion: list[AlgorithmBenchmark]) -> pd.DataFrame:
    """Convierte la comparación en una tabla lista para mostrar.

    Pandas se usa aquí solo para presentar resultados, no para calcularlos.
    """
    filas = [
        {
            "Algoritmo": fila.algoritmo,
            "Halló camino": "sí" if fila.encontrado else "no",
            "Distancia (m)": fila.distancia_metros,
            "Exceso sobre óptimo (%)": fila.exceso_sobre_optimo_pct,
            "Saltos": fila.saltos,
            "Nodos expandidos": fila.nodos_expandidos,
            "Tiempo mediana (ms)": fila.tiempo_ms_mediana,
            "Tiempo mín (ms)": fila.tiempo_ms_min,
            "Tiempo máx (ms)": fila.tiempo_ms_max,
            "Repeticiones": fila.repeticiones,
        }
        for fila in comparacion
    ]
    return pd.DataFrame(filas)
