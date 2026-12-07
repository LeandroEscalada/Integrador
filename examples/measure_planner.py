"""Mide cuánto se aparta del óptimo la heurística del vecino más cercano.

Sobre la red vial real, compara el recorrido que produce el planificador
contra el recorrido óptimo calculado por fuerza bruta, en repartos con
entregas elegidas al azar. La semilla es fija, de modo que los números del
informe se pueden volver a obtener exactamente.

Uso:
    python -m examples.measure_planner

Requiere que la zona ya esté en caché (si no, la descarga de OpenStreetMap
puede tardar varios minutos).
"""

from __future__ import annotations

import random
import statistics
import time

from algoritmos.heuristics import haversine_distance
from core import graph_manager as gm
from core.planner import excess_over_optimal, optimal_route, plan_route

# Parámetros del experimento. Seis entregas mantienen la fuerza bruta en 720
# permutaciones por reparto, que es instantáneo y permite repetir muchas veces.
ZONA = "Buenos Aires - Obelisco"
ENTREGAS_POR_REPARTO = 6
REPARTOS = 30
SEMILLA = 20251206


def main() -> None:
    """Ejecuta el experimento e imprime las estadísticas."""
    zona = gm.ZONAS_PREDEFINIDAS[ZONA]
    grafo = gm.load_or_download(zona)
    deposito = gm.nearest_node(grafo, zona.lat, zona.lon)
    candidatos = [nodo for nodo in grafo.nodes if nodo != deposito]

    print(f"Zona: {zona.nombre} ({zona.radio_m} m de radio)")
    print(
        f"Grafo: {grafo.number_of_nodes()} nodos, "
        f"{grafo.number_of_edges()} aristas. Deposito: {deposito}"
    )

    generador = random.Random(SEMILLA)
    excesos: list[float] = []
    tiempos: list[float] = []
    aciertos = 0

    inicio = time.perf_counter()
    for _ in range(REPARTOS):
        entregas = generador.sample(candidatos, ENTREGAS_POR_REPARTO)

        marca = time.perf_counter()
        vecino = plan_route(grafo, deposito, entregas, heuristic=haversine_distance)
        tiempos.append((time.perf_counter() - marca) * 1000)

        optimo = optimal_route(grafo, deposito, entregas, heuristic=haversine_distance)
        exceso = excess_over_optimal(vecino, optimo)
        if exceso is None:
            continue
        excesos.append(exceso)
        if exceso < 1e-9:
            aciertos += 1
    total = time.perf_counter() - inicio

    print(
        f"\n{len(excesos)} repartos de {ENTREGAS_POR_REPARTO} entregas "
        f"(semilla {SEMILLA}), {total:.1f} s en total"
    )
    print(f"  exceso medio      : {statistics.mean(excesos):6.2f} %")
    print(f"  exceso mediano    : {statistics.median(excesos):6.2f} %")
    print(f"  exceso maximo     : {max(excesos):6.2f} %")
    print(f"  exceso minimo     : {min(excesos):6.2f} %")
    print(
        f"  alcanzo el optimo : {aciertos}/{len(excesos)} "
        f"({100 * aciertos / len(excesos):.0f} %)"
    )
    print(
        f"  planificacion     : mediana {statistics.median(tiempos):.1f} ms "
        f"por reparto"
    )


if __name__ == "__main__":
    main()
