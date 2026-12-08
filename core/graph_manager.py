"""Capa de datos geográficos: obtención y gestión de grafos de redes viales.

Responsabilidades:
    - Descargar redes viales reales de OpenStreetMap mediante OSMnx.
    - Guardarlas en caché local (GraphML) para no repetir descargas.
    - Resolver el nodo más cercano a una coordenada clickeada en el mapa.
    - Verificar que el grafo sea apto para los algoritmos de búsqueda.

Este módulo es la única parte del sistema que habla con OpenStreetMap. El
núcleo de búsqueda (``algoritmos/``) no lo importa y sigue funcionando sin
conexión a Internet.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import networkx as nx
import osmnx as ox

from algoritmos.common import Heuristic, validate_graph_weights
from algoritmos.heuristics import (
    EARTH_RADIUS_METERS,
    haversine_distance,
    haversine_meters,
    null_heuristic,
    scaled_heuristic,
)
from models.search_result import EdgeRef, NodeId

# Directorio de caché de grafos: SmartRoute-IA/data/maps/
MAPS_DIR = Path(__file__).resolve().parents[1] / "data" / "maps"

# Caché HTTP propia de OSMnx (respuestas de Overpass), separada de los grafos.
OSM_CACHE_DIR = MAPS_DIR / "osm_cache"

# Tipo de red vial: 'drive' son las calles transitables por automóvil, que es
# lo coherente con un vehículo de reparto.
DEFAULT_NETWORK_TYPE = "drive"


# --------------------------------------------------------------------------- #
# Zona geográfica
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Zone:
    """Zona geográfica de trabajo, definida por un punto central y un radio.

    Se usa un punto con radio en lugar del nombre de una ciudad completa para
    acotar el tamaño del grafo: una ciudad entera produce cientos de miles de
    nodos y vuelve inviable la comparación con BFS y DFS.

    Attributes:
        nombre: Nombre legible de la zona.
        lat: Latitud del centro, en grados decimales.
        lon: Longitud del centro, en grados decimales.
        radio_m: Radio de la zona a descargar, en metros.
        network_type: Tipo de red vial de OSMnx ('drive', 'walk', 'bike'...).
    """

    nombre: str
    lat: float
    lon: float
    radio_m: int = 1500
    network_type: str = DEFAULT_NETWORK_TYPE

    @property
    def centro(self) -> tuple[float, float]:
        """Centro de la zona como (latitud, longitud), el orden de OSMnx."""
        return (self.lat, self.lon)

    @property
    def slug(self) -> str:
        """Identificador apto para nombre de archivo, derivado de la zona.

        **Incluye las coordenadas**, no solo el nombre. Dos zonas distintas
        pueden llamarse igual (el caso típico es "Zona personalizada"): si la
        clave de caché dependiera solo del nombre, la segunda zona leería el
        archivo de la primera y la aplicación mostraría una ciudad equivocada
        sin avisar.

        Las tildes y la eñe se transliteran para que el nombre del archivo sea
        seguro en cualquier sistema de archivos. Cinco decimales equivalen a
        poco más de un metro de precisión, suficiente para distinguir zonas.
        """
        sin_tildes = "".join(
            caracter
            for caracter in unicodedata.normalize("NFKD", self.nombre)
            if not unicodedata.combining(caracter)
        )
        base = re.sub(r"[^a-z0-9]+", "-", sin_tildes.lower()).strip("-")
        coordenadas = f"{self.lat:+.5f}{self.lon:+.5f}".replace(".", "p")
        return f"{base}_{coordenadas}_{self.radio_m}m_{self.network_type}"


# Zonas de ejemplo para que la demostración funcione sin configurar nada. La
# primera es la que aparece elegida al abrir la aplicación.
ZONAS_PREDEFINIDAS: dict[str, Zone] = {
    "Apóstoles - Misiones": Zone("Apóstoles - Misiones", -27.9141, -55.7549),
    "Posadas - Misiones": Zone("Posadas - Misiones", -27.3665, -55.8941),
    "Buenos Aires - Obelisco": Zone("Buenos Aires - Obelisco", -34.6037, -58.3816),
    "Córdoba - Centro": Zone("Córdoba - Centro", -31.4201, -64.1888),
}


# --------------------------------------------------------------------------- #
# Resumen e informe de admisibilidad
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class GraphSummary:
    """Datos descriptivos de un grafo vial, para mostrar en la interfaz."""

    nodos: int
    aristas: int
    aristas_paralelas: int
    longitud_total_km: float
    es_multigrafo: bool
    es_dirigido: bool
    es_fuertemente_conexo: bool


@dataclass(frozen=True)
class AdmissibilityReport:
    """Resultado de verificar la admisibilidad de la heurística Haversine.

    La heurística estima la distancia en línea recta hasta el objetivo. Para
    ser admisible nunca debe superar el costo real, es decir que para toda
    arista debe cumplirse ``length >= haversine(extremos)``. Si alguna arista
    lo incumple, A* podría perder la optimalidad.

    Attributes:
        aristas_evaluadas: Cantidad de aristas analizadas (sin bucles).
        violaciones: Aristas cuyo ``length`` es menor que la línea recta.
        peor_relacion: Mínimo de ``length / haversine``. Si es >= 1 la
            heurística es admisible sobre este grafo.
        aristas_problematicas: Hasta diez aristas que incumplen, para inspección.
    """

    aristas_evaluadas: int
    violaciones: int
    peor_relacion: float
    aristas_problematicas: list[EdgeRef] = field(default_factory=list)

    @property
    def es_admisible(self) -> bool:
        """True si ninguna arista incumple la condición."""
        return self.violaciones == 0

    @property
    def factor_correccion(self) -> float:
        """Factor por el que multiplicar h(n) para recuperar la admisibilidad.

        Si el grafo ya es admisible devuelve 1.0. En caso contrario devuelve
        la peor relación hallada: escalar la heurística por ese valor la vuelve
        admisible, a costa de perder algo de poder informativo.
        """
        if self.es_admisible:
            return 1.0
        return self.peor_relacion


# --------------------------------------------------------------------------- #
# Configuración de OSMnx
# --------------------------------------------------------------------------- #
def configure_osmnx() -> None:
    """Configura OSMnx: caché de respuestas activada y sin salida por consola."""
    OSM_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    ox.settings.use_cache = True
    ox.settings.cache_folder = str(OSM_CACHE_DIR)
    ox.settings.log_console = False


# --------------------------------------------------------------------------- #
# Descarga y caché
# --------------------------------------------------------------------------- #
def cache_path(zona: Zone) -> Path:
    """Ruta del archivo GraphML en el que se guarda el grafo de la zona."""
    return MAPS_DIR / f"{zona.slug}.graphml"


def download_graph(zona: Zone) -> nx.MultiDiGraph:
    """Descarga la red vial de la zona desde OpenStreetMap.

    Requiere conexión a Internet. El grafo resultante es un MultiDiGraph
    simplificado: sus nodos son intersecciones reales y sus aristas tramos de
    calle con el atributo ``length`` en metros.
    """
    configure_osmnx()
    return ox.graph_from_point(
        zona.centro,
        dist=zona.radio_m,
        network_type=zona.network_type,
        # simplify=True (predeterminado) convierte los vértices de geometría
        # en un único tramo entre intersecciones.
        simplify=True,
    )


def save_graph(graph: nx.MultiDiGraph, ruta: Path) -> None:
    """Guarda un grafo en formato GraphML, de forma atómica.

    Se escribe primero en un archivo temporal y recién al terminar se lo
    renombra al nombre definitivo. Si el proceso se interrumpe a mitad de la
    escritura (Streamlit vuelve a ejecutar el script ante cualquier
    interacción), la caché queda sin el archivo en lugar de quedar con uno
    truncado que fallaría en cada carga posterior.
    """
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_suffix(ruta.suffix + ".tmp")
    try:
        ox.save_graphml(graph, temporal)
        temporal.replace(ruta)
    finally:
        temporal.unlink(missing_ok=True)


def load_graph(ruta: Path) -> nx.MultiDiGraph:
    """Lee un grafo desde GraphML forzando los tipos numéricos.

    GraphML serializa todo como texto. Los tipos se declaran explícitamente
    para que ``length``, ``x`` e ``y`` vuelvan como float: si volvieran como
    cadenas, las distancias se calcularían mal de forma silenciosa.
    """
    return ox.load_graphml(
        ruta,
        node_dtypes={"x": float, "y": float},
        edge_dtypes={"length": float},
    )


def load_or_download(zona: Zone, forzar_descarga: bool = False) -> nx.MultiDiGraph:
    """Devuelve el grafo de la zona, usando la caché local si existe.

    Args:
        zona: Zona geográfica solicitada.
        forzar_descarga: Si es True ignora la caché y vuelve a descargar.

    Returns:
        El grafo vial de la zona, ya validado.
    """
    ruta = cache_path(zona)
    if ruta.exists() and not forzar_descarga:
        grafo = load_graph(ruta)
    else:
        grafo = download_graph(zona)
        # La caché guarda la red tal como la entrega OpenStreetMap; el
        # recorte a la parte enrutable se aplica siempre al cargarla.
        save_graph(grafo, ruta)
    grafo = routable_subgraph(grafo)
    prepare_graph(grafo)
    return grafo


def routable_subgraph(graph: nx.MultiDiGraph) -> nx.MultiDiGraph:
    """Devuelve la mayor componente fuertemente conexa del grafo.

    Al recortar la red por un radio, OSMnx deja nodos en el borde que tienen
    calles de entrada pero ninguna de salida, y calles de mano única que
    terminan contra el límite de la zona. Sobre esos nodos cualquier búsqueda
    falla, aunque el grafo parezca conectado.

    En un grafo dirigido, la única garantía de que exista camino entre
    *cualquier* par de nodos es que pertenezcan a la misma componente
    **fuertemente** conexa (la conexión débil ignora el sentido de
    circulación y no alcanza). Quedarse con la mayor de ellas descarta un
    puñado de nodos del borde y asegura que todo punto que el usuario elija
    en el mapa sea alcanzable.

    NetworkX y OSMnx se usan aquí para preparar la estructura del grafo, no
    para resolver búsquedas: los cinco algoritmos siguen implementados a mano.
    """
    return ox.truncate.largest_component(graph, strongly=True)


def prepare_graph(graph: nx.MultiDiGraph) -> None:
    """Valida que el grafo sea apto para los algoritmos de búsqueda.

    Se ejecuta una sola vez al cargar el grafo, no durante la búsqueda: así
    las métricas de tiempo no incluyen el costo de la validación.

    Raises:
        ValueError: Si falta algún atributo necesario o hay pesos inválidos.
    """
    faltantes = [
        nodo
        for nodo, datos in graph.nodes(data=True)
        if "x" not in datos or "y" not in datos
    ]
    if faltantes:
        raise ValueError(
            f"{len(faltantes)} nodos sin coordenadas 'x'/'y' "
            f"(por ejemplo {faltantes[0]!r}); el grafo no es utilizable."
        )
    validate_graph_weights(graph)


# --------------------------------------------------------------------------- #
# Nodo más cercano a una coordenada
# --------------------------------------------------------------------------- #
def nearest_node_with_distance(
    graph: nx.Graph, lat: float, lon: float
) -> tuple[NodeId, float]:
    """Como :func:`nearest_node`, pero informa también la distancia en metros.

    La interfaz la usa para rechazar clics hechos lejos de la red vial (fuera
    de la zona descargada, en una plaza o sobre el río): asignar esos clics a
    la intersección más próxima ubicaría la entrega donde nadie la marcó.

    Raises:
        ValueError: Si el grafo está vacío.
    """
    mejor_nodo: Optional[NodeId] = None
    mejor_distancia = math.inf
    for nodo, datos in graph.nodes(data=True):
        distancia = haversine_meters(lat, lon, float(datos["y"]), float(datos["x"]))
        if distancia < mejor_distancia:
            mejor_nodo, mejor_distancia = nodo, distancia
    if mejor_nodo is None:
        raise ValueError("El grafo no contiene nodos.")
    return mejor_nodo, mejor_distancia


def nearest_node(graph: nx.Graph, lat: float, lon: float) -> NodeId:
    """Devuelve el nodo del grafo más cercano a una coordenada geográfica.

    Se implementa con una búsqueda lineal sobre los nodos usando la distancia
    de Haversine, en lugar de ``osmnx.nearest_nodes``: esa función exige
    instalar scikit-learn para construir un árbol KD, y el proyecto no admite
    librerías de aprendizaje automático. Con grafos de unos miles de nodos el
    recorrido lineal es inmediato y además reutiliza la misma función de
    distancia que la heurística de A*.

    Args:
        graph: Grafo con coordenadas 'x' (longitud) e 'y' (latitud).
        lat: Latitud del punto buscado.
        lon: Longitud del punto buscado.

    Raises:
        ValueError: Si el grafo está vacío.
    """
    return nearest_node_with_distance(graph, lat, lon)[0]


def node_coordinates(graph: nx.Graph, nodo: NodeId) -> tuple[float, float]:
    """Devuelve (latitud, longitud) de un nodo, el orden que espera Folium."""
    datos = graph.nodes[nodo]
    return (float(datos["y"]), float(datos["x"]))


def path_coordinates(graph: nx.Graph, camino: list[NodeId]) -> list[tuple[float, float]]:
    """Convierte un camino de nodos en coordenadas (lat, lon).

    Une las intersecciones con rectas: sirve como aproximación, pero para
    dibujar un recorrido conviene :func:`edges_coordinates`, que respeta la
    forma real de cada calle y la arista paralela concreta que se eligió.
    """
    return [node_coordinates(graph, nodo) for nodo in camino]


def _edge_data(graph: nx.Graph, arista: EdgeRef) -> dict:
    """Atributos de una arista concreta, identificada por su clave."""
    origen, destino, clave = arista
    datos = graph[origen][destino]
    if graph.is_multigraph():
        if clave in datos:
            return datos[clave]
        # Clave desconocida (no debería ocurrir): se usa la primera paralela.
        return next(iter(datos.values()))
    return datos


def edge_coordinates(graph: nx.Graph, arista: EdgeRef) -> list[tuple[float, float]]:
    """Forma real de una arista como lista de coordenadas (lat, lon).

    OSMnx simplifica la red: una arista une dos intersecciones, pero la calle
    entre ellas puede curvarse, y esa forma queda en el atributo ``geometry``
    (una ``LineString`` en longitud/latitud). Dibujar solo los extremos haría
    que el recorrido cruzara manzanas en línea recta y, con **aristas
    paralelas** entre las mismas esquinas, que dos calles distintas se vieran
    idénticas. Por eso se lee la geometría de la arista **por su clave**, que
    es la que el algoritmo eligió. Sin geometría (tramo recto) se usan los
    extremos.
    """
    origen, destino, _ = arista
    geometria = _edge_data(graph, arista).get("geometry")
    if geometria is not None and hasattr(geometria, "coords"):
        puntos = [(float(lat), float(lon)) for lon, lat in geometria.coords]
        if len(puntos) >= 2:
            # La geometría de OSMnx va del origen al destino de la arista; se
            # verifica igual por si el archivo la trajera invertida.
            inicio = node_coordinates(graph, origen)
            if _distancia_aprox(puntos[-1], inicio) < _distancia_aprox(puntos[0], inicio):
                puntos.reverse()
            return puntos
    return [node_coordinates(graph, origen), node_coordinates(graph, destino)]


def edges_coordinates(
    graph: nx.Graph, aristas: list[EdgeRef]
) -> list[tuple[float, float]]:
    """Coordenadas de una secuencia continua de aristas, sin repetir uniones."""
    puntos: list[tuple[float, float]] = []
    for arista in aristas:
        tramo = edge_coordinates(graph, arista)
        puntos.extend(tramo if not puntos else tramo[1:])
    return puntos


def _distancia_aprox(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Distancia en metros entre dos puntos (lat, lon)."""
    return haversine_meters(a[0], a[1], b[0], b[1])


# --------------------------------------------------------------------------- #
# Etiquetas legibles
# --------------------------------------------------------------------------- #
def _nombres(valor) -> list[str]:
    """Normaliza el atributo ``name`` de OSM, que puede ser texto o lista."""
    if valor is None:
        return []
    if isinstance(valor, (list, tuple)):
        return [str(nombre) for nombre in valor if nombre]
    texto = str(valor).strip()
    return [texto] if texto and texto.lower() != "nan" else []


def edge_label(graph: nx.Graph, arista: EdgeRef) -> str:
    """Nombre de la calle de una arista, o un texto genérico si no lo tiene."""
    nombres = _nombres(_edge_data(graph, arista).get("name"))
    return " / ".join(dict.fromkeys(nombres)) if nombres else "Calle sin nombre"


def node_label(graph: nx.Graph, nodo: NodeId) -> str:
    """Describe una intersección por las calles que se cruzan en ella.

    Los identificadores de OpenStreetMap (``1203948571``) no le dicen nada a
    quien usa el sistema; «Corrientes y Cerrito» sí. Se toman los nombres de
    las calles que entran y salen del nodo, sin repetir y en orden estable.
    """
    nombres: list[str] = []
    if graph.is_directed():
        vecinos = [(nodo, v) for v in graph.successors(nodo)]
        vecinos += [(u, nodo) for u in graph.predecessors(nodo)]
    else:
        vecinos = [(nodo, v) for v in graph.neighbors(nodo)]
    for origen, destino in vecinos:
        paralelas = graph[origen][destino]
        datos_aristas = paralelas.values() if graph.is_multigraph() else [paralelas]
        for datos in datos_aristas:
            for nombre in _nombres(datos.get("name")):
                if nombre not in nombres:
                    nombres.append(nombre)
    if not nombres:
        return "Intersección sin nombre"
    if len(nombres) == 1:
        return nombres[0]
    return f"{nombres[0]} y {nombres[1]}"


# --------------------------------------------------------------------------- #
# Arista más cercana a una coordenada
# --------------------------------------------------------------------------- #
def _proyectar(lat: float, lon: float, lat_referencia: float) -> tuple[float, float]:
    """Proyecta una coordenada a metros con una aproximación equirectangular.

    Válida para distancias urbanas: a pocos kilómetros del punto de
    referencia el error frente a la distancia real es despreciable, y permite
    hacer geometría plana (proyectar un punto sobre un segmento) con
    aritmética simple.
    """
    x = math.radians(lon) * math.cos(math.radians(lat_referencia)) * EARTH_RADIUS_METERS
    y = math.radians(lat) * EARTH_RADIUS_METERS
    return x, y


def _distance_to_segment(
    punto: tuple[float, float],
    a: tuple[float, float],
    b: tuple[float, float],
) -> float:
    """Distancia en metros de un punto (lat, lon) a un segmento a-b."""
    referencia = (a[0] + b[0]) / 2
    px, py = _proyectar(punto[0], punto[1], referencia)
    ax, ay = _proyectar(a[0], a[1], referencia)
    bx, by = _proyectar(b[0], b[1], referencia)

    dx, dy = bx - ax, by - ay
    longitud_cuadrada = dx * dx + dy * dy
    if longitud_cuadrada == 0:  # segmento degenerado: los extremos coinciden
        return math.hypot(px - ax, py - ay)

    # Proyección escalar del punto sobre el segmento, acotada a [0, 1] para
    # que el pie de la perpendicular no se escape fuera de la cuadra.
    posicion = ((px - ax) * dx + (py - ay) * dy) / longitud_cuadrada
    posicion = max(0.0, min(1.0, posicion))
    return math.hypot(px - (ax + posicion * dx), py - (ay + posicion * dy))


def distance_to_edge(graph: nx.Graph, arista: EdgeRef, lat: float, lon: float) -> float:
    """Distancia en metros de un punto al tramo de calle, no a sus extremos.

    Importa la distancia a la **calle**: al hacer clic sobre el medio de una
    cuadra larga, el punto está lejos de las dos esquinas pero encima de la
    calle. Se mide contra la forma real de la arista (todos sus segmentos),
    de modo que una calle curva se elige por donde realmente pasa.
    """
    puntos = edge_coordinates(graph, arista)
    return min(
        _distance_to_segment((lat, lon), a, b) for a, b in zip(puntos, puntos[1:])
    )


def all_edges(graph: nx.Graph) -> list[EdgeRef]:
    """Todas las aristas del grafo como ``(origen, destino, clave)``."""
    if graph.is_multigraph():
        return [(u, v, k) for u, v, k in graph.edges(keys=True)]
    return [(u, v, None) for u, v in graph.edges()]


def nearest_edge_with_distance(
    graph: nx.Graph,
    aristas: list[EdgeRef],
    lat: float,
    lon: float,
    max_distancia_m: Optional[float] = None,
) -> tuple[Optional[EdgeRef], float]:
    """Arista más cercana a una coordenada, con su distancia en metros.

    Si se indica ``max_distancia_m`` y la arista más cercana queda más lejos,
    se devuelve ``(None, distancia)``: un clic hecho lejos de toda calle no
    debe cortar una calle distante que el usuario no señaló.

    Returns:
        Tupla (arista o None, distancia a la más cercana; ``inf`` si no hay).
    """
    mejor: Optional[EdgeRef] = None
    mejor_distancia = math.inf
    for arista in aristas:
        distancia = distance_to_edge(graph, arista, lat, lon)
        if distancia < mejor_distancia:
            mejor, mejor_distancia = arista, distancia
    if max_distancia_m is not None and mejor_distancia > max_distancia_m:
        return None, mejor_distancia
    return mejor, mejor_distancia


def nearest_edge(
    graph: nx.Graph,
    aristas: list[EdgeRef],
    lat: float,
    lon: float,
    max_distancia_m: Optional[float] = None,
) -> Optional[EdgeRef]:
    """Devuelve, entre las aristas dadas, la más cercana a una coordenada.

    Returns:
        La arista más cercana, o None si la lista está vacía o si la más
        cercana supera ``max_distancia_m``.
    """
    return nearest_edge_with_distance(graph, aristas, lat, lon, max_distancia_m)[0]


def reverse_edges(graph: nx.Graph, arista: EdgeRef) -> list[EdgeRef]:
    """Aristas del sentido contrario de la misma calle (doble mano).

    Una calle de doble mano son dos aristas, una por sentido. Al cortar una
    calle en la realidad se cortan ambos sentidos; se devuelven las aristas
    ``destino -> origen`` para que la interfaz ofrezca cortarlas juntas.
    """
    origen, destino, _ = arista
    if not graph.has_edge(destino, origen):
        return []
    if graph.is_multigraph():
        return [(destino, origen, clave) for clave in graph[destino][origen]]
    return [(destino, origen, None)]


# --------------------------------------------------------------------------- #
# Descripción y verificación del grafo
# --------------------------------------------------------------------------- #
def graph_summary(graph: nx.Graph) -> GraphSummary:
    """Calcula los datos descriptivos del grafo."""
    if graph.is_multigraph():
        paralelas = sum(
            len(claves) - 1
            for _, vecinos in graph.adjacency()
            for _, claves in vecinos.items()
            if len(claves) > 1
        )
        longitudes = [datos["length"] for _, _, datos in graph.edges(data=True)]
    else:
        paralelas = 0
        longitudes = [datos["length"] for _, _, datos in graph.edges(data=True)]
    return GraphSummary(
        nodos=graph.number_of_nodes(),
        aristas=graph.number_of_edges(),
        aristas_paralelas=paralelas,
        # float() explicito: OSMnx devuelve numpy.float64 y ensucia la salida.
        longitud_total_km=float(sum(longitudes)) / 1000,
        es_multigrafo=graph.is_multigraph(),
        es_dirigido=graph.is_directed(),
        # Si es fuertemente conexo, existe camino entre cualquier par de nodos.
        es_fuertemente_conexo=(
            graph.number_of_nodes() > 0
            and graph.is_directed()
            and nx.is_strongly_connected(graph)
        ),
    )


def verify_haversine_admissibility(
    graph: nx.Graph, tolerancia_m: float = 1e-6
) -> AdmissibilityReport:
    """Verifica que la heurística de Haversine sea admisible sobre el grafo.

    Para cada arista compara su ``length`` con la distancia en línea recta
    entre sus extremos. En un grafo vial correcto ``length`` es la longitud
    real del tramo y por lo tanto nunca puede ser menor que la línea recta.

    Esta verificación es lo que permite afirmar que A* con Haversine devuelve
    el camino óptimo sobre la red real, en lugar de suponerlo.

    Args:
        graph: Grafo con coordenadas geográficas y pesos en metros.
        tolerancia_m: Margen admitido para absorber el error de punto flotante.
    """
    evaluadas = 0
    violaciones = 0
    peor_relacion = math.inf
    problematicas: list[EdgeRef] = []

    aristas = (
        graph.edges(keys=True, data=True)
        if graph.is_multigraph()
        else graph.edges(data=True)
    )
    for arista in aristas:
        origen, destino = arista[0], arista[1]
        clave = arista[2] if graph.is_multigraph() else None
        datos = arista[-1]
        # Los bucles tienen línea recta nula: no aportan información.
        if origen == destino:
            continue
        lat1, lon1 = node_coordinates(graph, origen)
        lat2, lon2 = node_coordinates(graph, destino)
        recta = haversine_meters(lat1, lon1, lat2, lon2)
        if recta <= 0:
            continue
        evaluadas += 1
        longitud = float(datos["length"])
        peor_relacion = min(peor_relacion, longitud / recta)
        if longitud + tolerancia_m < recta:
            violaciones += 1
            if len(problematicas) < 10:
                problematicas.append((origen, destino, clave))

    return AdmissibilityReport(
        aristas_evaluadas=evaluadas,
        violaciones=violaciones,
        peor_relacion=1.0 if peor_relacion is math.inf else peor_relacion,
        aristas_problematicas=problematicas,
    )


def safe_heuristic(informe: AdmissibilityReport) -> Heuristic:
    """Heurística para A* que es admisible sobre el grafo verificado.

    Si la verificación no encontró violaciones se usa Haversine tal cual. Si
    alguna arista mide menos que la línea recta entre sus extremos, Haversine
    podría sobreestimar y A* perdería la garantía de optimalidad: en ese caso
    se la escala por el factor de corrección del informe (ver
    :func:`algoritmos.heuristics.scaled_heuristic`). Un factor nulo (arista de
    longitud cero entre puntos distintos) deja como única opción segura la
    heurística nula, con la que A* se comporta como Dijkstra.

    Todos los módulos obtienen la heurística de aquí, de modo que la garantía
    vale igual en la planificación, la simulación y el comparador.
    """
    factor = informe.factor_correccion
    if factor >= 1.0:
        return haversine_distance
    if factor <= 0.0:
        return null_heuristic
    return scaled_heuristic(haversine_distance, factor)
