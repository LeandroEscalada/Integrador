"""Pruebas de los cinco algoritmos de búsqueda.

Las funciones de búsqueda de NetworkX se utilizan aquí -y solo aquí- como
referencia independiente para verificar nuestras implementaciones manuales.

Cada prueba indica entre corchetes el punto del plan de validación que cubre.
"""

from __future__ import annotations

import math

import networkx as nx
import pytest

from algoritmos import ALGORITHMS, astar, bfs, dfs, dijkstra, greedy
from algoritmos.common import edge_weight, path_distance, validate_graph_weights
from algoritmos.heuristics import (
    euclidean_distance,
    haversine_distance,
    is_consistent,
    null_heuristic,
    table_heuristic,
)
from tests.conftest import (
    CAMINO_OPTIMO_EJEMPLO,
    DISTANCIA_OPTIMA_EJEMPLO,
    TABLA_HEURISTICA_EJEMPLO,
)


# --------------------------------------------------------------------------- #
# Verificaciones auxiliares
# --------------------------------------------------------------------------- #
def verificar_camino_valido(grafo, resultado, origen, destino) -> None:
    """Comprueba que el camino devuelto sea un recorrido real del grafo."""
    assert resultado.camino[0] == origen
    assert resultado.camino[-1] == destino
    # Cada par consecutivo debe ser una arista existente y respetar el sentido.
    for nodo_a, nodo_b in zip(resultado.camino, resultado.camino[1:]):
        assert grafo.has_edge(nodo_a, nodo_b)
    # Las aristas informadas deben coincidir con el camino y existir en el grafo.
    assert len(resultado.aristas) == len(resultado.camino) - 1
    for (u, v, clave), nodo_a, nodo_b in zip(
        resultado.aristas, resultado.camino, resultado.camino[1:]
    ):
        assert (u, v) == (nodo_a, nodo_b)
        if grafo.is_multigraph():
            assert clave in grafo[u][v]
        else:
            assert clave is None


# --------------------------------------------------------------------------- #
# [1] Existencia de camino / [11] reconstrucción / [12] distancia acumulada
# --------------------------------------------------------------------------- #
def test_todos_encuentran_camino_en_grafo_ejemplo(grafo_ejemplo, heuristica_ejemplo, algoritmo):
    nombre, buscar = algoritmo
    resultado = buscar(grafo_ejemplo, "S", "M", heuristica_ejemplo)

    assert resultado.encontrado, nombre
    assert resultado.algoritmo == nombre
    verificar_camino_valido(grafo_ejemplo, resultado, "S", "M")


def test_distancia_coincide_con_la_suma_real_de_pesos(
    grafo_ejemplo, heuristica_ejemplo, algoritmo
):
    """[12] La distancia informada debe ser la suma real de los pesos."""
    _, buscar = algoritmo
    resultado = buscar(grafo_ejemplo, "S", "M", heuristica_ejemplo)
    esperada = path_distance(grafo_ejemplo, resultado.camino)
    assert resultado.distancia_metros == pytest.approx(esperada)


# --------------------------------------------------------------------------- #
# [2] Inexistencia de camino
# --------------------------------------------------------------------------- #
def test_sin_camino_devuelve_resultado_vacio(grafo_sin_camino, algoritmo):
    nombre, buscar = algoritmo
    resultado = buscar(grafo_sin_camino, "X", "Z")

    assert resultado.encontrado is False
    assert resultado.camino == []
    assert resultado.aristas == []
    # No debe devolverse 0.0: se distinguiría mal de un recorrido válido.
    assert resultado.distancia_metros is None
    assert resultado.mensaje, nombre


# --------------------------------------------------------------------------- #
# [3] Origen y destino idénticos
# --------------------------------------------------------------------------- #
def test_origen_igual_a_destino(grafo_ejemplo, heuristica_ejemplo, algoritmo):
    _, buscar = algoritmo
    resultado = buscar(grafo_ejemplo, "S", "S", heuristica_ejemplo)

    assert resultado.encontrado is True
    assert resultado.camino == ["S"]
    assert resultado.aristas == []
    assert resultado.distancia_metros == 0.0
    # No se expandió ningún nodo: el objetivo se detecta al extraerlo.
    assert resultado.nodos_expandidos == 0


# --------------------------------------------------------------------------- #
# [4] Grafos con ciclos / [18] DFS evita ciclos
# --------------------------------------------------------------------------- #
def test_grafo_con_ciclos_no_produce_bucle_infinito(grafo_con_ciclos, algoritmo):
    _, buscar = algoritmo
    resultado = buscar(grafo_con_ciclos, "A", "D")

    assert resultado.encontrado
    # Un camino simple no repite nodos: prueba de que se controlan los ciclos.
    assert len(set(resultado.camino)) == len(resultado.camino)
    verificar_camino_valido(grafo_con_ciclos, resultado, "A", "D")


def test_dfs_evita_ciclos(grafo_con_ciclos):
    """[18] DFS debe terminar y no expandir dos veces el mismo nodo."""
    resultado = dfs(grafo_con_ciclos, "A", "D")

    assert resultado.encontrado
    assert resultado.camino == ["A", "B", "C", "D"]
    assert len(set(resultado.orden_expansion)) == len(resultado.orden_expansion)


# --------------------------------------------------------------------------- #
# [5] Grafos dirigidos
# --------------------------------------------------------------------------- #
def test_respeta_el_sentido_de_circulacion(grafo_una_via, algoritmo):
    _, buscar = algoritmo
    assert buscar(grafo_una_via, "A", "C").encontrado is True
    # El sentido inverso no existe: no debe inventarse un camino.
    assert buscar(grafo_una_via, "C", "A").encontrado is False


# --------------------------------------------------------------------------- #
# [6] Pesos diferentes: menos conexiones no es menor distancia
# --------------------------------------------------------------------------- #
def test_menor_cantidad_de_conexiones_no_es_menor_distancia(
    grafo_ejemplo, heuristica_ejemplo
):
    resultado_bfs = bfs(grafo_ejemplo, "S", "M")
    resultado_astar = astar(grafo_ejemplo, "S", "M", heuristica_ejemplo)

    assert resultado_bfs.cantidad_aristas < resultado_astar.cantidad_aristas
    assert resultado_bfs.distancia_metros > resultado_astar.distancia_metros


# --------------------------------------------------------------------------- #
# [7] Aristas paralelas
# --------------------------------------------------------------------------- #
def test_aristas_paralelas_usa_el_tramo_mas_corto(grafo_aristas_paralelas, algoritmo):
    nombre, buscar = algoritmo
    resultado = buscar(grafo_aristas_paralelas, 1, 2)

    assert resultado.encontrado
    assert resultado.camino == [1, 2]
    # De las dos aristas 1 -> 2 (500 m y 200 m) debe conservarse la clave 1.
    assert resultado.aristas == [(1, 2, 1)], nombre
    assert resultado.distancia_metros == pytest.approx(200.0)


def test_aristas_paralelas_camino_optimo(grafo_aristas_paralelas):
    resultado = dijkstra(grafo_aristas_paralelas, 1, 3)
    referencia = nx.dijkstra_path_length(grafo_aristas_paralelas, 1, 3, weight="length")

    assert resultado.distancia_metros == pytest.approx(referencia)
    assert resultado.camino == [1, 2, 3]
    assert resultado.aristas == [(1, 2, 1), (2, 3, 0)]


# --------------------------------------------------------------------------- #
# [8] Identificadores no consecutivos
# --------------------------------------------------------------------------- #
def test_identificadores_no_consecutivos(grafo_ids_no_consecutivos, algoritmo):
    _, buscar = algoritmo
    resultado = buscar(grafo_ids_no_consecutivos, 982374651, "deposito")

    assert resultado.encontrado
    verificar_camino_valido(grafo_ids_no_consecutivos, resultado, 982374651, "deposito")


def test_identificadores_no_consecutivos_costo_optimo(grafo_ids_no_consecutivos):
    resultado = astar(grafo_ids_no_consecutivos, 982374651, "deposito", null_heuristic)
    referencia = nx.dijkstra_path_length(
        grafo_ids_no_consecutivos, 982374651, "deposito", weight="length"
    )
    assert resultado.distancia_metros == pytest.approx(referencia)
    assert resultado.distancia_metros == pytest.approx(500.0)


# --------------------------------------------------------------------------- #
# [9] Validación de nodos inexistentes
# --------------------------------------------------------------------------- #
def test_nodo_origen_inexistente(grafo_ejemplo, algoritmo):
    _, buscar = algoritmo
    with pytest.raises(ValueError, match="origen"):
        buscar(grafo_ejemplo, "INEXISTENTE", "M")


def test_nodo_destino_inexistente(grafo_ejemplo, algoritmo):
    _, buscar = algoritmo
    with pytest.raises(ValueError, match="destino"):
        buscar(grafo_ejemplo, "S", "INEXISTENTE")


# --------------------------------------------------------------------------- #
# [10] Validación de pesos inválidos
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "nombre_fixture, patron",
    [
        ("grafo_peso_negativo", "negativo"),
        ("grafo_peso_infinito", "finito"),
        ("grafo_peso_nan", "finito"),
        ("grafo_sin_peso", "length"),
        ("grafo_peso_no_numerico", "numérico"),
    ],
)
def test_pesos_invalidos_interrumpen_la_busqueda(request, nombre_fixture, patron, algoritmo):
    grafo = request.getfixturevalue(nombre_fixture)
    _, buscar = algoritmo
    with pytest.raises(ValueError, match=patron):
        buscar(grafo, "A", "B")


def test_validacion_previa_de_todo_el_grafo(grafo_ejemplo, grafo_peso_negativo):
    validate_graph_weights(grafo_ejemplo)  # no debe lanzar
    with pytest.raises(ValueError):
        validate_graph_weights(grafo_peso_negativo)


# --------------------------------------------------------------------------- #
# [13] BFS encuentra el camino con menos conexiones
# --------------------------------------------------------------------------- #
def test_bfs_minimiza_la_cantidad_de_conexiones(grafo_ejemplo):
    resultado = bfs(grafo_ejemplo, "S", "M")
    # Referencia independiente: camino más corto en número de aristas.
    saltos_minimos = nx.shortest_path_length(grafo_ejemplo, "S", "M")

    assert resultado.cantidad_aristas == saltos_minimos == 3
    # Ese camino no es el de menor distancia (1300 m contra 900 m).
    assert resultado.distancia_metros == pytest.approx(1300.0)


# --------------------------------------------------------------------------- #
# [14] Dijkstra encuentra el costo mínimo
# --------------------------------------------------------------------------- #
def test_dijkstra_encuentra_el_costo_optimo(grafo_ejemplo):
    resultado = dijkstra(grafo_ejemplo, "S", "M")
    referencia = nx.dijkstra_path_length(grafo_ejemplo, "S", "M", weight="length")

    assert resultado.distancia_metros == pytest.approx(DISTANCIA_OPTIMA_EJEMPLO)
    assert resultado.distancia_metros == pytest.approx(referencia)
    assert resultado.camino == CAMINO_OPTIMO_EJEMPLO


# --------------------------------------------------------------------------- #
# [15] A* con heurística adecuada iguala a Dijkstra
# --------------------------------------------------------------------------- #
def test_astar_con_heuristica_tabulada_es_optimo(grafo_ejemplo, heuristica_ejemplo):
    resultado = astar(grafo_ejemplo, "S", "M", heuristica_ejemplo)

    assert resultado.distancia_metros == pytest.approx(DISTANCIA_OPTIMA_EJEMPLO)
    assert resultado.camino == CAMINO_OPTIMO_EJEMPLO


def test_astar_expande_menos_que_dijkstra(grafo_ejemplo, heuristica_ejemplo):
    """La información heurística debe reducir el esfuerzo de búsqueda."""
    resultado_astar = astar(grafo_ejemplo, "S", "M", heuristica_ejemplo)
    resultado_dijkstra = dijkstra(grafo_ejemplo, "S", "M")

    assert resultado_astar.distancia_metros == resultado_dijkstra.distancia_metros
    assert resultado_astar.nodos_expandidos <= resultado_dijkstra.nodos_expandidos


def test_astar_optimo_con_heuristica_euclidiana(grafo_cartesiano):
    resultado = astar(grafo_cartesiano, "A", "C", euclidean_distance)
    referencia = nx.dijkstra_path_length(grafo_cartesiano, "A", "C", weight="length")

    assert is_consistent(grafo_cartesiano, euclidean_distance, "C")
    assert resultado.camino == ["A", "B", "C"]
    assert resultado.distancia_metros == pytest.approx(referencia)


def test_astar_optimo_con_heuristica_haversine(grafo_geografico):
    resultado = astar(grafo_geografico, "N1", "N3", haversine_distance)
    referencia = nx.dijkstra_path_length(grafo_geografico, "N1", "N3", weight="length")

    assert is_consistent(grafo_geografico, haversine_distance, "N3")
    assert resultado.distancia_metros == pytest.approx(referencia)


# --------------------------------------------------------------------------- #
# [16] A* con heurística nula equivale a Dijkstra
# --------------------------------------------------------------------------- #
def test_astar_con_heuristica_nula_equivale_a_dijkstra(grafo_ejemplo):
    resultado_astar = astar(grafo_ejemplo, "S", "M", null_heuristic)
    resultado_dijkstra = dijkstra(grafo_ejemplo, "S", "M")

    assert resultado_astar.distancia_metros == pytest.approx(
        resultado_dijkstra.distancia_metros
    )
    assert resultado_astar.nodos_expandidos == resultado_dijkstra.nodos_expandidos


# --------------------------------------------------------------------------- #
# [17] La búsqueda voraz encuentra una solución válida, posiblemente subóptima
# --------------------------------------------------------------------------- #
def test_voraz_encuentra_solucion_valida_pero_suboptima(grafo_ejemplo, heuristica_ejemplo):
    resultado = greedy(grafo_ejemplo, "S", "M", heuristica_ejemplo)

    assert resultado.encontrado
    verificar_camino_valido(grafo_ejemplo, resultado, "S", "M")
    # h(B)=400 < h(A)=500, por lo que la búsqueda voraz prefiere S -> B
    # ignorando que llegar a B por A cuesta menos (400 m contra 500 m).
    assert resultado.camino == ["S", "B", "D", "M"]
    assert resultado.distancia_metros == pytest.approx(1000.0)
    assert resultado.distancia_metros > DISTANCIA_OPTIMA_EJEMPLO


# --------------------------------------------------------------------------- #
# [19] Coherencia de las métricas
# --------------------------------------------------------------------------- #
def test_coherencia_de_metricas(grafo_ejemplo, heuristica_ejemplo, algoritmo):
    nombre, buscar = algoritmo
    resultado = buscar(grafo_ejemplo, "S", "M", heuristica_ejemplo)

    assert resultado.nodos_expandidos == len(resultado.orden_expansion)
    assert resultado.nodos_expandidos > 0
    assert resultado.tiempo_ms >= 0.0
    # El objetivo se reconoce al extraerlo de la frontera: nunca se expande.
    assert "M" not in resultado.orden_expansion, nombre
    # Todo nodo expandido pertenece al grafo.
    assert all(nodo in grafo_ejemplo for nodo in resultado.orden_expansion)
    assert resultado.orden_expansion[0] == "S"


def test_metricas_coherentes_sin_solucion(grafo_sin_camino, algoritmo):
    _, buscar = algoritmo
    resultado = buscar(grafo_sin_camino, "X", "Z")

    assert resultado.nodos_expandidos == len(resultado.orden_expansion)
    # Se exploró la componente de X por completo: X e Y.
    assert sorted(resultado.orden_expansion) == ["X", "Y"]
    assert resultado.tiempo_ms >= 0.0


# --------------------------------------------------------------------------- #
# [20] Comportamiento reproducible frente a empates
# --------------------------------------------------------------------------- #
def test_reproducible_ante_empates(grafo_empates, algoritmo):
    _, buscar = algoritmo
    primera = buscar(grafo_empates, "I", "F", null_heuristic)
    ejecuciones = [buscar(grafo_empates, "I", "F", null_heuristic) for _ in range(3)]

    for resultado in ejecuciones:
        assert resultado.camino == primera.camino
        assert resultado.aristas == primera.aristas
        assert resultado.orden_expansion == primera.orden_expansion
        assert resultado.distancia_metros == primera.distancia_metros


def test_empates_resueltos_por_orden_de_insercion(grafo_empates):
    """Ante igual costo se conserva el primer camino descubierto (P1)."""
    assert dijkstra(grafo_empates, "I", "F").camino == ["I", "P1", "F"]
    assert astar(grafo_empates, "I", "F", null_heuristic).camino == ["I", "P1", "F"]


# --------------------------------------------------------------------------- #
# Reapertura de nodos en A* con una heurística admisible pero no consistente
# --------------------------------------------------------------------------- #
def test_astar_reabre_nodos_con_heuristica_no_consistente():
    grafo = nx.DiGraph()
    grafo.add_edge("S", "A", length=10)
    grafo.add_edge("S", "B", length=1)
    grafo.add_edge("B", "A", length=2)
    grafo.add_edge("A", "G", length=100)

    # h(B)=20 sobrestima el salto B -> A (2 m): la heurística es admisible
    # (nunca supera el costo real al objetivo) pero no consistente.
    heuristica = table_heuristic({"S": 0, "A": 0, "B": 20, "G": 0})
    assert not is_consistent(grafo, heuristica, "G")

    resultado = astar(grafo, "S", "G", heuristica)
    referencia = nx.dijkstra_path_length(grafo, "S", "G", weight="length")

    # Pese a la inconsistencia, A* conserva la optimalidad porque reabre A.
    assert resultado.distancia_metros == pytest.approx(referencia)
    assert resultado.camino == ["S", "B", "A", "G"]
    assert resultado.orden_expansion.count("A") == 2
    assert resultado.nodos_expandidos == len(resultado.orden_expansion)


# --------------------------------------------------------------------------- #
# Interfaz común
# --------------------------------------------------------------------------- #
def test_todos_los_algoritmos_comparten_la_interfaz(grafo_ejemplo, heuristica_ejemplo):
    assert set(ALGORITHMS) == {"BFS", "DFS", "Dijkstra", "Voraz", "A*"}
    for nombre, buscar in ALGORITHMS.items():
        # Misma firma posicional para los cinco.
        resultado = buscar(grafo_ejemplo, "S", "M", heuristica_ejemplo)
        assert resultado.algoritmo == nombre
        # También deben poder invocarse sin heurística.
        assert buscar(grafo_ejemplo, "S", "M").encontrado


def test_resultado_rechaza_metricas_incoherentes():
    from models import SearchResult

    with pytest.raises(ValueError):
        SearchResult("X", encontrado=True, camino=[], distancia_metros=10.0)
    with pytest.raises(ValueError):
        SearchResult("X", encontrado=False, distancia_metros=0.0)
    with pytest.raises(ValueError):
        SearchResult("X", encontrado=False, nodos_expandidos=3, orden_expansion=[])


# --------------------------------------------------------------------------- #
# Los cinco algoritmos sobre un grafo geográfico con aristas paralelas
# --------------------------------------------------------------------------- #
def test_todos_funcionan_sobre_multidigraph_geografico(grafo_geografico, algoritmo):
    nombre, buscar = algoritmo
    resultado = buscar(grafo_geografico, "N1", "N3", haversine_distance)

    assert resultado.encontrado, nombre
    verificar_camino_valido(grafo_geografico, resultado, "N1", "N3")
    assert math.isfinite(resultado.distancia_metros)


# --------------------------------------------------------------------------- #
# Peso de una arista concreta (avance calle por calle del Módulo 3)
# --------------------------------------------------------------------------- #
def test_edge_weight_lee_la_arista_paralela_indicada(grafo_aristas_paralelas):
    """A diferencia de los sucesores, acá la arista ya está elegida.

    Al avanzar paso a paso hay que leer el peso de la arista que el algoritmo
    efectivamente recorrió, no volver a elegir la más corta entre las
    paralelas: si no, la distancia recorrida no coincidiría con la planificada.
    """
    assert edge_weight(grafo_aristas_paralelas, 1, 2, 0) == 500.0
    assert edge_weight(grafo_aristas_paralelas, 1, 2, 1) == 200.0


def test_edge_weight_en_un_grafo_no_multiple(grafo_ejemplo):
    assert edge_weight(grafo_ejemplo, "S", "A") == 300.0
    assert edge_weight(grafo_ejemplo, "S", "A", None) == 300.0


def test_edge_weight_rechaza_una_arista_inexistente(grafo_ejemplo):
    with pytest.raises(KeyError):
        edge_weight(grafo_ejemplo, "S", "M")


def test_edge_weight_rechaza_un_peso_invalido(grafo_peso_negativo):
    with pytest.raises(ValueError, match="negativo"):
        edge_weight(grafo_peso_negativo, "A", "B")


def test_la_suma_de_los_pesos_es_la_distancia_del_camino(grafo_ejemplo, algoritmo):
    """Verificación cruzada: recorrer arista por arista da lo mismo."""
    nombre, funcion = algoritmo
    resultado = funcion(grafo_ejemplo, "S", "M")
    if not resultado.encontrado:
        pytest.skip(f"{nombre} no encontró camino en este grafo.")
    suma = sum(
        edge_weight(grafo_ejemplo, *arista) for arista in resultado.aristas
    )
    assert suma == pytest.approx(resultado.distancia_metros)
