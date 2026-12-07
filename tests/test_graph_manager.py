"""Pruebas de la capa de datos geográficos.

Ninguna prueba descarga mapas, salvo la marcada con ``network``, que está
excluida de la ejecución normal (ver ``pytest.ini``).
"""

from __future__ import annotations

import math

import networkx as nx
import pytest

from algoritmos.heuristics import haversine_meters
from core import graph_manager as gm


@pytest.fixture
def grafo_vial_minimo() -> nx.MultiDiGraph:
    """Red vial mínima con la estructura que produce OSMnx.

    Incluye el atributo ``crs`` del grafo, identificadores de nodo tipo
    OpenStreetMap y dos aristas paralelas entre los mismos nodos.
    """
    grafo = nx.MultiDiGraph(crs="epsg:4326")
    coordenadas = {
        982374651: (-58.3816, -34.6037),
        17: (-58.3700, -34.6090),
        55500123: (-58.3600, -34.6150),
    }
    for nodo, (lon, lat) in coordenadas.items():
        grafo.add_node(nodo, x=lon, y=lat)

    def recta(a, b) -> float:
        lon1, lat1 = coordenadas[a]
        lon2, lat2 = coordenadas[b]
        return haversine_meters(lat1, lon1, lat2, lon2)

    # length = línea recta * 1.3, que simula el recorrido real de la calle.
    grafo.add_edge(982374651, 17, key=0, length=recta(982374651, 17) * 1.3, osmid=1)
    grafo.add_edge(982374651, 17, key=1, length=recta(982374651, 17) * 1.8, osmid=2)
    grafo.add_edge(17, 55500123, key=0, length=recta(17, 55500123) * 1.3, osmid=3)
    return grafo


@pytest.fixture
def grafo_vial_ciclico() -> nx.MultiDiGraph:
    """Red con un ciclo dirigido y un callejón sin salida en el borde.

    Reproduce lo que deja OSMnx al recortar por radio: calles de mano única
    que terminan contra el límite de la zona y dejan nodos sin salida.
    """
    grafo = nx.MultiDiGraph(crs="epsg:4326")
    coordenadas = {
        1: (-58.3800, -34.6000),
        2: (-58.3700, -34.6000),
        3: (-58.3700, -34.6100),
        99: (-58.3600, -34.6200),  # se llega, pero no se sale
    }
    for nodo, (lon, lat) in coordenadas.items():
        grafo.add_node(nodo, x=lon, y=lat)
    for origen, destino in [(1, 2), (2, 3), (3, 1)]:
        grafo.add_edge(origen, destino, key=0, length=1000.0)
    grafo.add_edge(3, 99, key=0, length=1500.0)
    return grafo


# --------------------------------------------------------------------------- #
# Zone
# --------------------------------------------------------------------------- #
def test_slug_translitera_tildes_y_enie():
    zona = gm.Zone("Córdoba - Nuñez", -31.4, -64.1, radio_m=800)
    assert zona.slug == "cordoba-nunez_-31p40000-64p10000_800m_drive"
    assert "ó" not in zona.slug and "ñ" not in zona.slug


def test_slug_distingue_las_coordenadas():
    """Dos zonas con el mismo nombre pero distinto lugar no comparten caché.

    Error detectado en la etapa 2: al elegir "Personalizada" y cambiar las
    coordenadas, la aplicación devolvía el grafo de la zona anterior porque la
    clave de caché dependía solo del nombre.
    """
    obelisco = gm.Zone("Zona personalizada", -34.6037, -58.3816, 1500)
    cordoba = gm.Zone("Zona personalizada", -31.4201, -64.1888, 1500)

    assert obelisco.slug != cordoba.slug
    assert gm.cache_path(obelisco) != gm.cache_path(cordoba)


def test_slug_distingue_coordenadas_muy_cercanas():
    """Cinco decimales: algo más de un metro de resolución."""
    una = gm.Zone("Zona", -34.60370, -58.38160, 1500)
    otra = gm.Zone("Zona", -34.60380, -58.38160, 1500)
    assert una.slug != otra.slug


def test_slug_distingue_radio_y_tipo_de_red():
    base = gm.Zone("Zona", -31.4, -64.1, radio_m=1000)
    otro_radio = gm.Zone("Zona", -31.4, -64.1, radio_m=2000)
    otra_red = gm.Zone("Zona", -31.4, -64.1, radio_m=1000, network_type="walk")

    assert base.slug != otro_radio.slug != otra_red.slug
    assert gm.cache_path(base).name.endswith(".graphml")
    assert gm.cache_path(base).parent == gm.MAPS_DIR


def test_centro_devuelve_lat_lon_en_ese_orden():
    zona = gm.Zone("Zona", -34.6, -58.4)
    assert zona.centro == (-34.6, -58.4)


def test_zonas_predefinidas_son_coherentes():
    assert gm.ZONAS_PREDEFINIDAS
    for nombre, zona in gm.ZONAS_PREDEFINIDAS.items():
        assert isinstance(zona, gm.Zone)
        assert -90 <= zona.lat <= 90
        assert -180 <= zona.lon <= 180
        assert zona.radio_m > 0
        assert zona.network_type == gm.DEFAULT_NETWORK_TYPE


# --------------------------------------------------------------------------- #
# Ida y vuelta por GraphML
# --------------------------------------------------------------------------- #
def test_graphml_conserva_los_tipos_numericos(grafo_vial_minimo, tmp_path):
    """GraphML serializa todo como texto: hay que verificar los tipos al leer.

    Si ``length``, ``x`` o ``y`` volvieran como cadenas, las distancias se
    calcularían mal de forma silenciosa.
    """
    ruta = tmp_path / "red.graphml"
    gm.save_graph(grafo_vial_minimo, ruta)
    recuperado = gm.load_graph(ruta)

    assert recuperado.number_of_nodes() == grafo_vial_minimo.number_of_nodes()
    assert recuperado.number_of_edges() == grafo_vial_minimo.number_of_edges()
    assert recuperado.is_multigraph()
    assert recuperado.is_directed()

    for nodo in recuperado.nodes:
        assert isinstance(nodo, int)
        assert isinstance(recuperado.nodes[nodo]["x"], float)
        assert isinstance(recuperado.nodes[nodo]["y"], float)

    for origen, destino, clave, datos in recuperado.edges(keys=True, data=True):
        assert isinstance(clave, int)
        assert isinstance(datos["length"], float)
        esperado = grafo_vial_minimo[origen][destino][clave]["length"]
        assert datos["length"] == pytest.approx(esperado)


def test_save_graph_no_deja_archivos_temporales(grafo_vial_minimo, tmp_path):
    """La escritura es atómica: temporal primero, renombrado después."""
    ruta = tmp_path / "red.graphml"
    gm.save_graph(grafo_vial_minimo, ruta)

    assert ruta.exists()
    assert list(tmp_path.glob("*.tmp")) == []


def test_save_graph_sobrescribe_una_cache_previa(grafo_vial_minimo, tmp_path):
    ruta = tmp_path / "red.graphml"
    ruta.write_text("contenido corrupto previo", encoding="utf-8")

    gm.save_graph(grafo_vial_minimo, ruta)

    assert gm.load_graph(ruta).number_of_nodes() == 3


def test_graphml_conserva_las_aristas_paralelas(grafo_vial_minimo, tmp_path):
    ruta = tmp_path / "red.graphml"
    gm.save_graph(grafo_vial_minimo, ruta)
    recuperado = gm.load_graph(ruta)

    assert len(recuperado[982374651][17]) == 2


# --------------------------------------------------------------------------- #
# prepare_graph
# --------------------------------------------------------------------------- #
def test_prepare_graph_acepta_un_grafo_valido(grafo_vial_minimo):
    gm.prepare_graph(grafo_vial_minimo)  # no debe lanzar


def test_prepare_graph_rechaza_nodos_sin_coordenadas(grafo_vial_minimo):
    grafo_vial_minimo.add_node(999)  # sin x ni y
    with pytest.raises(ValueError, match="coordenadas"):
        gm.prepare_graph(grafo_vial_minimo)


def test_prepare_graph_rechaza_pesos_invalidos(grafo_vial_minimo):
    grafo_vial_minimo.add_node(1000, x=-58.0, y=-34.0)
    grafo_vial_minimo.add_edge(17, 1000, key=0, length=-5)
    with pytest.raises(ValueError, match="negativo"):
        gm.prepare_graph(grafo_vial_minimo)


# --------------------------------------------------------------------------- #
# nearest_node y coordenadas
# --------------------------------------------------------------------------- #
def test_nearest_node_encuentra_el_nodo_mas_proximo(grafo_vial_minimo):
    # Punto a pocos metros del nodo 17.
    assert gm.nearest_node(grafo_vial_minimo, -34.60901, -58.37001) == 17
    # Punto a pocos metros del primer nodo.
    assert gm.nearest_node(grafo_vial_minimo, -34.60371, -58.38161) == 982374651


def test_nearest_node_es_exacto_sobre_el_propio_nodo(grafo_vial_minimo):
    for nodo, datos in grafo_vial_minimo.nodes(data=True):
        assert gm.nearest_node(grafo_vial_minimo, datos["y"], datos["x"]) == nodo


def test_nearest_node_rechaza_un_grafo_vacio():
    with pytest.raises(ValueError, match="no contiene nodos"):
        gm.nearest_node(nx.MultiDiGraph(), -34.6, -58.4)


def test_node_coordinates_devuelve_lat_lon(grafo_vial_minimo):
    """Folium espera (lat, lon); OSMnx guarda x = lon e y = lat."""
    lat, lon = gm.node_coordinates(grafo_vial_minimo, 17)
    assert lat == pytest.approx(-34.6090)
    assert lon == pytest.approx(-58.3700)


def test_path_coordinates_sigue_el_orden_del_camino(grafo_vial_minimo):
    camino = [982374651, 17, 55500123]
    coordenadas = gm.path_coordinates(grafo_vial_minimo, camino)

    assert len(coordenadas) == 3
    assert coordenadas[0] == gm.node_coordinates(grafo_vial_minimo, 982374651)
    assert coordenadas[-1] == gm.node_coordinates(grafo_vial_minimo, 55500123)


# --------------------------------------------------------------------------- #
# graph_summary
# --------------------------------------------------------------------------- #
def test_graph_summary_cuenta_aristas_paralelas(grafo_vial_minimo):
    resumen = gm.graph_summary(grafo_vial_minimo)

    assert resumen.nodos == 3
    assert resumen.aristas == 3
    # Dos aristas entre el mismo par cuentan como una paralela "extra".
    assert resumen.aristas_paralelas == 1
    assert resumen.es_multigrafo is True
    assert resumen.es_dirigido is True
    assert resumen.longitud_total_km > 0
    assert isinstance(resumen.longitud_total_km, float)
    # La red mínima es una cadena de mano única: no es fuertemente conexa.
    assert resumen.es_fuertemente_conexo is False


def test_graph_summary_sin_aristas_paralelas_en_digrafo(grafo_ejemplo):
    resumen = gm.graph_summary(grafo_ejemplo)

    assert resumen.aristas_paralelas == 0
    assert resumen.es_multigrafo is False
    assert resumen.longitud_total_km == pytest.approx(2.4)  # 2400 m en total


# --------------------------------------------------------------------------- #
# Componente enrutable
# --------------------------------------------------------------------------- #
def test_routable_subgraph_descarta_los_nodos_sin_salida(grafo_vial_ciclico):
    """Un nodo de borde al que se llega pero del que no se sale, se descarta."""
    assert gm.graph_summary(grafo_vial_ciclico).es_fuertemente_conexo is False

    enrutable = gm.routable_subgraph(grafo_vial_ciclico)

    # El nodo 99 es el callejón sin salida del borde de la zona.
    assert set(enrutable.nodes) == {1, 2, 3}
    # Ningún nodo de la componente puede quedarse sin salida.
    assert all(enrutable.out_degree(nodo) > 0 for nodo in enrutable.nodes)


def test_routable_subgraph_garantiza_camino_entre_cualquier_par(grafo_vial_ciclico):
    enrutable = gm.routable_subgraph(grafo_vial_ciclico)
    assert gm.graph_summary(enrutable).es_fuertemente_conexo is True


def test_routable_subgraph_conserva_atributos(grafo_vial_ciclico):
    enrutable = gm.routable_subgraph(grafo_vial_ciclico)
    for nodo in enrutable.nodes:
        assert "x" in enrutable.nodes[nodo] and "y" in enrutable.nodes[nodo]
    for _, _, datos in enrutable.edges(data=True):
        assert isinstance(datos["length"], float)


def test_routable_subgraph_en_un_grafo_sin_ciclos(grafo_vial_minimo):
    """Caso degenerado: sin ciclos cada nodo es su propia componente fuerte.

    No ocurre en una red vial real, que está llena de ciclos, pero conviene
    conocer el comportamiento: el recorte deja un único nodo.
    """
    assert gm.graph_summary(grafo_vial_minimo).es_fuertemente_conexo is False
    assert gm.routable_subgraph(grafo_vial_minimo).number_of_nodes() == 1


# --------------------------------------------------------------------------- #
# Admisibilidad de Haversine
# --------------------------------------------------------------------------- #
def test_admisibilidad_sobre_un_grafo_vial_valido(grafo_vial_minimo):
    informe = gm.verify_haversine_admissibility(grafo_vial_minimo)

    assert informe.aristas_evaluadas == 3
    assert informe.violaciones == 0
    assert informe.es_admisible is True
    # length = recta * 1.3 como mínimo, así que la peor relación es 1.3.
    assert informe.peor_relacion == pytest.approx(1.3)
    assert informe.factor_correccion == 1.0
    assert informe.aristas_problematicas == []


def test_admisibilidad_detecta_un_tramo_mas_corto_que_la_linea_recta(grafo_vial_minimo):
    """Un 'length' menor que la distancia en línea recta rompe la admisibilidad."""
    grafo_vial_minimo[982374651][17][0]["length"] = 10.0  # imposible: son ~1.2 km

    informe = gm.verify_haversine_admissibility(grafo_vial_minimo)

    assert informe.violaciones == 1
    assert informe.es_admisible is False
    assert informe.peor_relacion < 1.0
    assert informe.factor_correccion < 1.0
    assert (982374651, 17, 0) in informe.aristas_problematicas


def test_admisibilidad_ignora_los_bucles(grafo_vial_minimo):
    grafo_vial_minimo.add_edge(17, 17, key=0, length=50.0)
    informe = gm.verify_haversine_admissibility(grafo_vial_minimo)

    # El bucle no se evalúa: su línea recta es nula y no aporta información.
    assert informe.aristas_evaluadas == 3
    assert informe.es_admisible is True


def test_admisibilidad_sobre_un_grafo_sin_aristas():
    grafo = nx.MultiDiGraph()
    grafo.add_node(1, x=-58.0, y=-34.0)
    informe = gm.verify_haversine_admissibility(grafo)

    assert informe.aristas_evaluadas == 0
    assert informe.es_admisible is True
    assert informe.peor_relacion == 1.0
    assert math.isfinite(informe.peor_relacion)


# --------------------------------------------------------------------------- #
# Prueba con descarga real (excluida de la ejecución normal)
# --------------------------------------------------------------------------- #
@pytest.mark.network
def test_descarga_real_de_una_zona_pequena(tmp_path, monkeypatch):
    """Descarga una zona muy pequeña y verifica que sea utilizable.

    Ejecutar con: python -m pytest -m network
    """
    monkeypatch.setattr(gm, "MAPS_DIR", tmp_path)
    monkeypatch.setattr(gm, "OSM_CACHE_DIR", tmp_path / "osm_cache")

    zona = gm.Zone("Prueba Obelisco", -34.6037, -58.3816, radio_m=300)
    grafo = gm.load_or_download(zona)

    assert grafo.number_of_nodes() > 0
    assert grafo.is_multigraph() and grafo.is_directed()
    assert gm.cache_path(zona).exists()
    gm.prepare_graph(grafo)
    assert gm.verify_haversine_admissibility(grafo).es_admisible
    # load_or_download ya devuelve la componente enrutable.
    assert gm.graph_summary(grafo).es_fuertemente_conexo is True


# --------------------------------------------------------------------------- #
# Arista más cercana a una coordenada (Módulo 3: cortar una calle con un clic)
# --------------------------------------------------------------------------- #
@pytest.fixture
def grafo_dos_calles() -> nx.MultiDiGraph:
    """Dos calles desde una esquina: una al este (~1 km) y otra al sur."""
    grafo = nx.MultiDiGraph()
    grafo.add_node("A", x=-58.400, y=-34.600)
    grafo.add_node("B", x=-58.389, y=-34.600)
    grafo.add_node("C", x=-58.400, y=-34.605)
    grafo.add_edge("A", "B", key=0, length=1000.0)
    grafo.add_edge("A", "C", key=0, length=555.0)
    return grafo


def test_edge_coordinates_devuelve_los_dos_extremos(grafo_dos_calles):
    extremos = gm.edge_coordinates(grafo_dos_calles, ("A", "B", 0))
    assert extremos == [(-34.600, -58.400), (-34.600, -58.389)]


def test_la_distancia_se_mide_al_segmento_y_no_a_las_esquinas(grafo_dos_calles):
    """Un clic en el medio de la cuadra está lejos de ambas esquinas.

    El punto elegido está a 500 m de cada esquina de la calle A-B, pero a
    unos 50 m de la calle en sí. Medir contra los extremos elegiría mal.
    """
    lat, lon = -34.60045, -58.3945
    assert gm.distance_to_edge(
        grafo_dos_calles, ("A", "B", 0), lat, lon
    ) == pytest.approx(50.0, abs=2.0)


def test_nearest_edge_elige_la_calle_de_abajo_del_clic(grafo_dos_calles):
    aristas = [("A", "B", 0), ("A", "C", 0)]
    assert gm.nearest_edge(grafo_dos_calles, aristas, -34.60045, -58.3945) == (
        "A", "B", 0,
    )
    assert gm.nearest_edge(grafo_dos_calles, aristas, -34.6030, -58.4001) == (
        "A", "C", 0,
    )


def test_nearest_edge_sin_candidatos_devuelve_none(grafo_dos_calles):
    assert gm.nearest_edge(grafo_dos_calles, [], -34.6, -58.4) is None


def test_nearest_edge_solo_mira_las_aristas_indicadas(grafo_dos_calles):
    """Cortar una calle por la que el recorrido no pasa no tendría efecto."""
    assert gm.nearest_edge(
        grafo_dos_calles, [("A", "C", 0)], -34.60045, -58.3945
    ) == ("A", "C", 0)


def test_distance_to_edge_con_extremos_coincidentes(grafo_dos_calles):
    """Arista degenerada: se mide contra el punto, sin dividir por cero."""
    grafo_dos_calles.add_node("D", x=-58.400, y=-34.600)
    grafo_dos_calles.add_edge("A", "D", key=0, length=0.0)
    assert gm.distance_to_edge(
        grafo_dos_calles, ("A", "D", 0), -34.600, -58.400
    ) == pytest.approx(0.0, abs=1e-6)


# --------------------------------------------------------------------------- #
# Geometría real, aristas paralelas y etiquetas
# --------------------------------------------------------------------------- #
@pytest.fixture
def grafo_con_geometria() -> nx.MultiDiGraph:
    """Dos aristas paralelas 1 -> 2: una recta y otra curva con geometría."""
    from shapely.geometry import LineString

    grafo = nx.MultiDiGraph()
    grafo.add_node(1, x=-58.0000, y=-34.0000)
    grafo.add_node(2, x=-58.0000, y=-34.0010)
    grafo.add_edge(1, 2, key=0, length=111.0, name="Recta")
    curva = LineString([(-58.0000, -34.0000), (-58.0010, -34.0005), (-58.0000, -34.0010)])
    grafo.add_edge(1, 2, key=1, length=250.0, name=["Curva", "Curva"], geometry=curva)
    grafo.add_edge(2, 1, key=0, length=111.0, name="Recta")
    return grafo


def test_edge_coordinates_sigue_la_geometria_de_la_clave_elegida(grafo_con_geometria):
    recta = gm.edge_coordinates(grafo_con_geometria, (1, 2, 0))
    curva = gm.edge_coordinates(grafo_con_geometria, (1, 2, 1))
    assert recta == [(-34.0, -58.0), (-34.001, -58.0)]
    assert curva == [(-34.0, -58.0), (-34.0005, -58.001), (-34.001, -58.0)]


def test_edge_coordinates_corrige_una_geometria_invertida(grafo_con_geometria):
    from shapely.geometry import LineString

    datos = grafo_con_geometria[1][2][1]
    datos["geometry"] = LineString(list(datos["geometry"].coords)[::-1])
    puntos = gm.edge_coordinates(grafo_con_geometria, (1, 2, 1))
    assert puntos[0] == (-34.0, -58.0)


def test_edges_coordinates_no_repite_las_uniones(grafo_con_geometria):
    puntos = gm.edges_coordinates(grafo_con_geometria, [(1, 2, 1), (2, 1, 0)])
    assert puntos == [
        (-34.0, -58.0), (-34.0005, -58.001), (-34.001, -58.0), (-34.0, -58.0),
    ]


def test_la_distancia_a_una_calle_curva_se_mide_sobre_su_forma(grafo_con_geometria):
    # Punto sobre el vértice de la curva: lejos de la recta, encima de la curva.
    distancia_curva = gm.distance_to_edge(grafo_con_geometria, (1, 2, 1), -34.0005, -58.001)
    distancia_recta = gm.distance_to_edge(grafo_con_geometria, (1, 2, 0), -34.0005, -58.001)
    assert distancia_curva == pytest.approx(0.0, abs=0.01)
    assert distancia_recta > 80


def test_nearest_edge_respeta_la_distancia_maxima(grafo_con_geometria):
    aristas = gm.all_edges(grafo_con_geometria)
    cerca, d_cerca = gm.nearest_edge_with_distance(
        grafo_con_geometria, aristas, -34.0005, -58.00002, max_distancia_m=30
    )
    assert cerca is not None and d_cerca < 30
    lejos, d_lejos = gm.nearest_edge_with_distance(
        grafo_con_geometria, aristas, -34.0005, -58.01, max_distancia_m=30
    )
    assert lejos is None and d_lejos > 30


def test_all_edges_incluye_las_claves(grafo_con_geometria):
    assert sorted(gm.all_edges(grafo_con_geometria)) == [(1, 2, 0), (1, 2, 1), (2, 1, 0)]


def test_reverse_edges_devuelve_el_sentido_contrario(grafo_con_geometria):
    assert gm.reverse_edges(grafo_con_geometria, (2, 1, 0)) == [(1, 2, 0), (1, 2, 1)]
    assert gm.reverse_edges(grafo_con_geometria, (1, 2, 0)) == [(2, 1, 0)]


def test_reverse_edges_de_una_mano_unica_es_vacio(grafo_vial_minimo):
    assert gm.reverse_edges(grafo_vial_minimo, (982374651, 17, 0)) == []


def test_las_etiquetas_usan_los_nombres_de_las_calles(grafo_con_geometria):
    assert gm.edge_label(grafo_con_geometria, (1, 2, 0)) == "Recta"
    assert gm.edge_label(grafo_con_geometria, (1, 2, 1)) == "Curva"
    assert gm.node_label(grafo_con_geometria, 1) == "Recta y Curva"


def test_las_etiquetas_sin_nombre_tienen_un_texto_generico(grafo_vial_minimo):
    assert gm.node_label(grafo_vial_minimo, 17) == "Intersección sin nombre"
    assert gm.edge_label(grafo_vial_minimo, (982374651, 17, 0)) == "Calle sin nombre"


def test_nearest_node_with_distance_informa_los_metros(grafo_vial_minimo):
    nodo, distancia = gm.nearest_node_with_distance(grafo_vial_minimo, -34.6037, -58.3816)
    assert nodo == 982374651
    assert distancia == pytest.approx(0.0, abs=1e-6)


# --------------------------------------------------------------------------- #
# Heurística segura
# --------------------------------------------------------------------------- #
def test_la_heuristica_segura_es_haversine_si_es_admisible(grafo_vial_minimo):
    from algoritmos.heuristics import haversine_distance

    informe = gm.verify_haversine_admissibility(grafo_vial_minimo)
    assert gm.safe_heuristic(informe) is haversine_distance


def test_la_heuristica_segura_se_escala_si_no_es_admisible(grafo_vial_minimo):
    from algoritmos.heuristics import haversine_distance

    datos = grafo_vial_minimo[982374651][17][0]
    datos["length"] = datos["length"] / 1.3 * 0.5  # más corto que la recta
    informe = gm.verify_haversine_admissibility(grafo_vial_minimo)
    assert not informe.es_admisible
    h = gm.safe_heuristic(informe)
    base = haversine_distance(grafo_vial_minimo, 982374651, 17)
    assert h(grafo_vial_minimo, 982374651, 17) == pytest.approx(
        base * informe.factor_correccion
    )
    # Sobre esa arista, la heurística corregida ya no sobreestima.
    assert h(grafo_vial_minimo, 982374651, 17) <= datos["length"] + 1e-6


def test_un_factor_nulo_usa_la_heuristica_nula():
    from algoritmos.heuristics import null_heuristic

    informe = gm.AdmissibilityReport(aristas_evaluadas=1, violaciones=1, peor_relacion=0.0)
    assert gm.safe_heuristic(informe) is null_heuristic
