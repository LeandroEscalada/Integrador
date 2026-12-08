"""Configuración geográfica global y piezas compartidas por los módulos.

La zona de trabajo se elige **una sola vez**, en la barra lateral, y la usan
los dos módulos. Se distinguen dos cosas que antes se confundían:

* la zona **elegida** en los controles, que el usuario puede tocar libremente;
* la zona **cargada**, cuya red vial está en memoria y sobre la que existen el
  escenario, el recorrido, la simulación y la comparación.

Cambiar un control nunca descarta trabajo. Una zona predefinida ya descargada
se carga sola si no hay nada que perder; en los demás casos se muestra en el
mapa (``views.zone_preview``) y recién al pedir la carga (y confirmar, si hay
trabajo armado) se reemplaza la red. Así se evita perder un escenario por tocar
un desplegable sin querer.

Capa de presentación: no implementa algoritmos ni cálculos de métricas.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, MutableMapping, Optional

import networkx as nx
import streamlit as st

from algoritmos.common import Heuristic
from core import graph_manager as gm
from views import session_state as ss

# Claves de los controles de la barra lateral. Se dibujan en todas las
# ejecuciones (la barra es global), de modo que Streamlit nunca las descarta.
CLAVE_UBICACION = "geo_ubicacion"
CLAVE_LAT = "geo_lat"
CLAVE_LON = "geo_lon"
CLAVE_NOMBRE = "geo_nombre"
CLAVE_RADIO = "geo_radio"
CLAVE_RESTAURAR = "geo_restaurar"
CLAVE_CONFIRMAR_ZONA = "geo_confirmar"
CLAVE_PUNTO = "geo_punto"  # clic en el mapa, pendiente de pasar a los controles
CLAVE_ELEGIR = "geo_elegir_punto"  # selector abierto con la zona ya cargada
CLAVE_CENTRO_VISTO = "geo_centro_visto"  # último centro mostrado en la vista previa

PERSONALIZADA = "Personalizada"


# --------------------------------------------------------------------------- #
# Formato de números (el mismo en toda la interfaz)
# --------------------------------------------------------------------------- #
def numero(valor: float, decimales: int = 0, signo: bool = False) -> str:
    """Número con coma decimal y punto de miles: 1234.5 → «1.234,5»."""
    plantilla = f"{{:{'+' if signo else ''},.{decimales}f}}"
    return plantilla.format(valor).translate(str.maketrans(",.", ".,"))


def miles(cantidad: int) -> str:
    """Formatea un entero con punto como separador de miles."""
    return numero(cantidad)


def metros(valor: float) -> str:
    """«1.192 m»."""
    return f"{numero(valor)} m"


def kilometros(valor_m: float) -> str:
    """Distancia en metros expresada en kilómetros: «6,47 km»."""
    return f"{numero(valor_m / 1000, 2)} km"


# --------------------------------------------------------------------------- #
# Mensajes, secciones y estilos comunes
# --------------------------------------------------------------------------- #
# Cada tipo de mensaje lleva su propio símbolo, para no depender del color.
ICONOS_MENSAJE = {
    "success": ":material/check_circle:",
    "info": ":material/info:",
    "warning": ":material/warning:",
    "error": ":material/error:",
}


def mensaje(tipo: str, texto: str) -> None:
    """Muestra un aviso (success, info, warning o error) con su símbolo."""
    getattr(st, tipo)(texto, icon=ICONOS_MENSAJE[tipo])


def seccion(titulo: str) -> None:
    """Encabezado de un grupo dentro de un panel (siempre del mismo nivel)."""
    st.markdown(f"##### {titulo}")


# Las acciones destructivas se distinguen por la clave del botón: Streamlit
# agrega la clase ``st-key-<clave>`` a su contenedor.
PREFIJO_PELIGRO = "peligro_"
PREFIJO_CONFIRMAR = "confirmar_peligro_"
COLOR_PELIGRO = "#c62828"


def estilos() -> None:
    """Estilos propios: botones destructivos y pantallas angostas."""
    st.markdown(
        f"""<style>
[class*="st-key-{PREFIJO_PELIGRO}"] button {{border:2px solid {COLOR_PELIGRO};}}
[class*="st-key-{PREFIJO_PELIGRO}"] button:hover {{
    background:{COLOR_PELIGRO};border-color:{COLOR_PELIGRO};color:#fff;}}
[class*="st-key-{PREFIJO_CONFIRMAR}"] button,
[class*="st-key-{PREFIJO_CONFIRMAR}"] button:hover {{
    background:{COLOR_PELIGRO};border-color:{COLOR_PELIGRO};color:#fff;}}
/* Pantallas angostas: el texto se parte en líneas en lugar de cortarse con «…» */
[data-testid="stButton"] button [data-testid="stMarkdownContainer"],
[data-testid="stButton"] button p,
[data-testid="stCheckbox"] [data-testid="stMarkdownContainer"],
[data-testid="stCheckbox"] [data-testid="stMarkdownContainer"] p,
[data-testid="stRadio"] [data-testid="stMarkdownContainer"],
[data-testid="stRadio"] [data-testid="stMarkdownContainer"] p,
[data-testid="stWidgetLabel"] [data-testid="stMarkdownContainer"],
[data-testid="stWidgetLabel"] [data-testid="stMarkdownContainer"] p,
[data-testid="stMetric"] [data-testid="stMarkdownContainer"],
[data-testid="stMetric"] [data-testid="stMarkdownContainer"] p {{
    white-space:normal;overflow:visible;text-overflow:clip;}}
/* En las tablas del panel, el número y su unidad van juntos. */
[data-testid="stColumn"] [data-testid="stMarkdownContainer"] td:last-child {{
    white-space:nowrap;}}
/* Las métricas en paralelo del panel se apilan cuando no entran. */
[data-testid="stColumn"] [data-testid="stColumn"]:has([data-testid="stMetric"]) {{
    min-width:8.5rem;}}
@media (max-width:1200px) {{
    [data-testid="stMainBlockContainer"] {{padding-left:1.5rem;padding-right:1.5rem;}}
}}
</style>""",
        unsafe_allow_html=True,
    )


@dataclass(frozen=True)
class RedCargada:
    """Lo que los módulos necesitan de la red vial cargada.

    Attributes:
        zona: Zona efectivamente cargada.
        grafo: Red vial enrutable.
        resumen: Datos descriptivos del grafo.
        admisibilidad: Verificación de Haversine sobre este grafo.
        heuristica: Heurística segura para A* (corregida si hace falta).
    """

    zona: gm.Zone
    grafo: nx.MultiDiGraph
    resumen: gm.GraphSummary
    admisibilidad: gm.AdmissibilityReport
    heuristica: Heuristic


# --------------------------------------------------------------------------- #
# Cachés en memoria
# --------------------------------------------------------------------------- #
@st.cache_resource(show_spinner=False)
def cargar_grafo(
    nombre: str, lat: float, lon: float, radio_m: int, network_type: str
) -> nx.MultiDiGraph:
    """Carga el grafo de una zona, con caché en memoria entre interacciones.

    Recibe valores primitivos en lugar de un objeto Zone para que Streamlit
    pueda calcular la clave de caché sin ambigüedades. Sin esta caché, cada
    clic en el mapa volvería a leer el grafo del disco.
    """
    zona = gm.Zone(nombre, lat, lon, radio_m, network_type)
    return gm.load_or_download(zona)


@st.cache_resource(show_spinner=False)
def analizar_red(
    nombre: str, lat: float, lon: float, radio_m: int, network_type: str
) -> tuple[gm.GraphSummary, gm.AdmissibilityReport, Heuristic]:
    """Resumen, verificación de admisibilidad y heurística segura del grafo.

    Se calcula **una vez por zona** y no en cada ejecución del script: el
    resumen recorre todas las aristas y la verificación también, y ninguno de
    los dos cambia mientras el grafo sea el mismo.
    """
    grafo = cargar_grafo(nombre, lat, lon, radio_m, network_type)
    resumen = gm.graph_summary(grafo)
    informe = gm.verify_haversine_admissibility(grafo)
    return resumen, informe, gm.safe_heuristic(informe)


def _cargar(zona: gm.Zone) -> Optional[RedCargada]:
    """Carga (o descarga) la red de la zona informando los errores."""
    with st.spinner(
        f"Cargando la red vial de {zona.nombre} ({zona.radio_m} m)..."
    ):
        try:
            grafo = cargar_grafo(
                zona.nombre, zona.lat, zona.lon, zona.radio_m, zona.network_type
            )
            resumen, informe, heuristica = analizar_red(
                zona.nombre, zona.lat, zona.lon, zona.radio_m, zona.network_type
            )
        except Exception as error:  # red caída, zona sin calles, datos inválidos
            st.sidebar.error(
                f"No se pudo obtener la red vial de **{zona.nombre}**: {error}\n\n"
                "Verificá la conexión a Internet o probá con otra zona o radio.",
                icon=ICONOS_MENSAJE["error"],
            )
            return None
    return RedCargada(zona, grafo, resumen, informe, heuristica)


# --------------------------------------------------------------------------- #
# Controles de la barra lateral
# --------------------------------------------------------------------------- #
def _restaurar_controles(zona: gm.Zone) -> None:
    """Devuelve los controles a la zona cargada (al cancelar un cambio).

    Debe ejecutarse **antes** de dibujar los controles: Streamlit no permite
    cambiar el valor de un widget ya dibujado en la misma ejecución.
    """
    if zona.nombre in gm.ZONAS_PREDEFINIDAS:
        st.session_state[CLAVE_UBICACION] = zona.nombre
    else:
        st.session_state[CLAVE_UBICACION] = PERSONALIZADA
        st.session_state[CLAVE_LAT] = zona.lat
        st.session_state[CLAVE_LON] = zona.lon
        st.session_state[CLAVE_NOMBRE] = zona.nombre
    st.session_state[CLAVE_RADIO] = zona.radio_m


def elegir_punto(estado: MutableMapping[str, Any], lat: float, lon: float) -> None:
    """Anota el punto elegido en el mapa como centro de la zona personalizada.

    Los controles ya están dibujados cuando llega el clic, así que el punto se
    aplica en la ejecución siguiente (:func:`aplicar_punto`).
    """
    lon = (lon + 180.0) % 360.0 - 180.0  # el mapa permite dar la vuelta al mundo
    estado[CLAVE_PUNTO] = (round(lat, 6), round(lon, 6))


def aplicar_punto(estado: MutableMapping[str, Any]) -> None:
    """Completa latitud y longitud con el punto elegido, antes de los controles."""
    punto = estado.pop(CLAVE_PUNTO, None)
    if punto is None:
        return
    estado[CLAVE_UBICACION] = PERSONALIZADA
    estado[CLAVE_LAT], estado[CLAVE_LON] = punto
    # El usuario ya está mirando ese lugar: el mapa no debe volver a encuadrar.
    estado[CLAVE_CENTRO_VISTO] = punto
    estado.pop(CLAVE_CONFIRMAR_ZONA, None)


def carga_automatica(
    en_cache: bool, personalizada: bool, hay_zona: bool, hay_trabajo: bool
) -> bool:
    """True si la zona elegida puede cargarse sin preguntar.

    Hace falta que ya esté descargada. La primera de la sesión se carga
    siempre; después, solo una zona predefinida y cuando no hay trabajo que
    perder (una personalizada todavía se está eligiendo).
    """
    if not en_cache:
        return False
    if not hay_zona:
        return True
    return not personalizada and not hay_trabajo


def _zona_elegida() -> gm.Zone:
    """Dibuja los controles de zona y devuelve la zona que indican."""
    # Los valores iniciales se fijan en el estado y no con ``value=``: así
    # pueden restaurarse por código sin que Streamlit advierta un conflicto.
    cargada = ss.zona_cargada(st.session_state)
    propia = cargada is not None and cargada.nombre not in gm.ZONAS_PREDEFINIDAS
    for clave, inicial in (
        (CLAVE_LAT, -34.6037),
        (CLAVE_LON, -58.3816),
        (CLAVE_NOMBRE, cargada.nombre if propia else "Zona personalizada"),
        (CLAVE_RADIO, 1500),
    ):
        st.session_state.setdefault(clave, inicial)
    opciones = list(gm.ZONAS_PREDEFINIDAS) + [PERSONALIZADA]
    eleccion = st.sidebar.selectbox("Ubicación", opciones, key=CLAVE_UBICACION)

    if eleccion == PERSONALIZADA:
        st.sidebar.caption("Hacé clic en el mapa para completar estos datos.")
        lat = st.sidebar.number_input("Latitud", format="%.6f", key=CLAVE_LAT)
        lon = st.sidebar.number_input("Longitud", format="%.6f", key=CLAVE_LON)
        nombre = st.sidebar.text_input("Nombre de la zona", key=CLAVE_NOMBRE)
    else:
        base = gm.ZONAS_PREDEFINIDAS[eleccion]
        lat, lon, nombre = base.lat, base.lon, base.nombre
        # Si después se pasa a «Personalizada», el mapa de selección arranca en
        # la última zona que el usuario estaba mirando.
        st.session_state[CLAVE_LAT], st.session_state[CLAVE_LON] = lat, lon

    radio = st.sidebar.slider(
        "Radio (metros)",
        min_value=500,
        max_value=3000,
        step=250,
        key=CLAVE_RADIO,
        help=(
            "Distancia del centro a cada lado de la zona: OSMnx descarga un "
            "cuadrado. Un radio mayor produce un grafo más grande y búsquedas "
            "más lentas."
        ),
    )
    return gm.Zone(nombre=nombre, lat=float(lat), lon=float(lon), radio_m=int(radio))


def _mostrar_red(red: RedCargada) -> None:
    """Datos de la red cargada, plegados en la barra lateral."""
    resumen, informe = red.resumen, red.admisibilidad
    with st.sidebar.expander("Red vial cargada", expanded=False):
        st.markdown(
            f"**{red.zona.nombre}** · {red.zona.radio_m} m\n\n"
            f"- Intersecciones: {miles(resumen.nodos)}\n"
            f"- Tramos: {miles(resumen.aristas)} "
            f"({resumen.aristas_paralelas} paralelos)\n"
            f"- Calles: {numero(resumen.longitud_total_km, 1)} km"
        )
        if resumen.es_fuertemente_conexo:
            st.caption(
                "Se trabaja sobre la mayor componente fuertemente conexa: existe "
                "camino entre cualquier par de puntos."
            )
        else:
            st.caption("Atención: el grafo no es fuertemente conexo.")
        if informe.es_admisible:
            st.caption(
                f"Haversine **admisible**: {miles(informe.aristas_evaluadas)} "
                f"aristas verificadas (peor relación {numero(informe.peor_relacion, 4)}). "
                "A* devuelve caminos óptimos."
            )
        else:
            st.caption(
                f"Haversine **no admisible** en {informe.violaciones} aristas "
                f"(peor relación {numero(informe.peor_relacion, 4)}). Todos los módulos "
                f"usan h(n) × {numero(informe.factor_correccion, 4)}, que recupera la "
                "admisibilidad y con ella la optimalidad de A*."
            )


def configurar_zona() -> tuple[Optional[RedCargada], Optional[gm.Zone]]:
    """Barra lateral de zona de trabajo.

    Reglas:

    * Una zona ya descargada se carga sola cuando no hay nada que perder (ver
      :func:`carga_automatica`).
    * En los demás casos la zona elegida **no** reemplaza a la cargada: se
      muestra en el mapa y se ofrece cargarla (o descargarla, que puede tardar
      minutos) y, si eso descartaría trabajo, se pide confirmación. Cancelar
      devuelve los controles a la zona cargada.

    Returns:
        Tupla (red cargada o None, zona a mostrar en la vista previa o None).
    """
    estado = st.session_state
    cargada = ss.zona_cargada(estado)
    if estado.pop(CLAVE_RESTAURAR, False) and cargada is not None:
        _restaurar_controles(cargada)
        estado.pop(CLAVE_ELEGIR, None)
    aplicar_punto(estado)

    st.sidebar.subheader("Zona de trabajo")
    elegida = _zona_elegida()
    personalizada = estado[CLAVE_UBICACION] == PERSONALIZADA
    en_cache = gm.cache_path(elegida).exists()

    previa = None
    if cargada is None or cargada.slug != elegida.slug:
        if not _ofrecer_carga(elegida, cargada, en_cache, personalizada):
            previa = elegida
    elif personalizada:
        previa = _selector_de_punto(elegida)
    else:
        estado.pop(CLAVE_ELEGIR, None)

    cargada = ss.zona_cargada(estado)
    if cargada is None:
        return None, previa
    red = _cargar(cargada)
    if red is None:
        return None, previa
    _mostrar_red(red)
    return red, previa


def _selector_de_punto(cargada: gm.Zone) -> Optional[gm.Zone]:
    """Con una zona personalizada ya cargada, permite volver a elegir en el mapa."""
    estado = st.session_state
    abierto = estado.get(CLAVE_ELEGIR, False)
    etiqueta = "Volver sin cambiar" if abierto else "Elegir otro punto en el mapa"
    if st.sidebar.button(etiqueta, key="geo_elegir_boton"):
        estado[CLAVE_ELEGIR] = not abierto
        st.rerun()
    return cargada if abierto else None


def _ofrecer_carga(
    elegida: gm.Zone,
    cargada: Optional[gm.Zone],
    en_cache: bool,
    personalizada: bool,
) -> bool:
    """Gestiona el paso de la zona elegida a zona cargada.

    Returns:
        True si la zona elegida quedó cargada sin necesidad de preguntar.
    """
    estado = st.session_state

    if carga_automatica(
        en_cache, personalizada, cargada is not None, ss.hay_trabajo(estado)
    ):
        if _cargar(elegida) is None:
            return False
        ss.aplicar_zona(estado, elegida)
        estado.pop(CLAVE_CONFIRMAR_ZONA, None)
        return True

    if cargada is not None:
        st.sidebar.info(
            f"Hay una zona distinta elegida. Sigue cargada **{cargada.nombre}** "
            f"({cargada.radio_m} m) hasta que confirmes el cambio.",
            icon=ICONOS_MENSAJE["info"],
        )
    if not en_cache:
        st.sidebar.warning(
            f"La red de **{elegida.nombre}** ({elegida.radio_m} m) no está "
            "descargada. La descarga se hace una sola vez y puede tardar varios "
            "minutos, durante los cuales la página no responde.",
            icon=ICONOS_MENSAJE["warning"],
        )

    if estado.get(CLAVE_CONFIRMAR_ZONA):
        st.sidebar.warning(
            "Cambiar de zona descarta el escenario, el recorrido, la simulación "
            "y la comparación actuales.",
            icon=ICONOS_MENSAJE["warning"],
        )
        col1, col2 = st.sidebar.columns(2)
        if col1.button("Confirmar", key=f"{PREFIJO_CONFIRMAR}zona"):
            estado.pop(CLAVE_CONFIRMAR_ZONA, None)
            _aplicar(elegida)
        if col2.button("Cancelar", key="geo_confirmar_no"):
            estado.pop(CLAVE_CONFIRMAR_ZONA, None)
            estado[CLAVE_RESTAURAR] = True
            st.rerun()
        return False

    etiqueta = "Cargar esta zona" if en_cache else "Descargar y cargar"
    col1, col2 = st.sidebar.columns(2)
    if col1.button(etiqueta, type="primary", key="geo_cargar"):
        if cargada is not None and ss.hay_trabajo(estado):
            estado[CLAVE_CONFIRMAR_ZONA] = True
            st.rerun()
        _aplicar(elegida)
    if cargada is not None and col2.button("Descartar cambio", key="geo_descartar"):
        estado[CLAVE_RESTAURAR] = True
        st.rerun()
    return False


def _aplicar(zona: gm.Zone) -> None:
    """Carga la red de la zona y, si se pudo, la fija como zona cargada."""
    if _cargar(zona) is not None:
        st.session_state.pop(CLAVE_ELEGIR, None)
        ss.aplicar_zona(st.session_state, zona)
        st.rerun()


# --------------------------------------------------------------------------- #
# Acciones que descartan trabajo
# --------------------------------------------------------------------------- #
def boton_confirmado(
    etiqueta: str,
    accion: str,
    aviso: str,
    ejecutar: Callable[[], None],
    requiere_confirmacion: bool = True,
    tipo: str = "secondary",
    peligroso: bool = False,
) -> None:
    """Botón que, si descarta trabajo, pide confirmación antes de ejecutar.

    Con ``peligroso`` el botón inicial se marca como destructivo; el botón
    «Confirmar» se marca siempre, porque ejecutarlo descarta trabajo.

    La acción queda pendiente en el estado (``ss.CONFIRMACION``) entre una
    ejecución y la siguiente: el primer clic muestra la advertencia con
    «Confirmar» y «Cancelar», y solo el segundo ejecuta.
    """
    estado = st.session_state
    if ss.confirmacion_pendiente(estado) == accion:
        st.warning(aviso, icon=ICONOS_MENSAJE["warning"])
        col1, col2 = st.columns(2)
        if col1.button("Confirmar", key=f"{PREFIJO_CONFIRMAR}{accion}"):
            ss.cancelar_confirmacion(estado)
            ejecutar()
            st.rerun()
        if col2.button("Cancelar", key=f"canc_{accion}"):
            ss.cancelar_confirmacion(estado)
            st.rerun()
        return
    clave = f"{PREFIJO_PELIGRO if peligroso else 'btn_'}{accion}"
    if st.button(etiqueta, key=clave, type=tipo, width="stretch"):
        if requiere_confirmacion:
            ss.pedir_confirmacion(estado, accion)
        else:
            ejecutar()
        st.rerun()


# --------------------------------------------------------------------------- #
# Widgets cuyo valor sobrevive al cambio de módulo
# --------------------------------------------------------------------------- #
def clave_widget(clave: str, inicial) -> str:
    """Prepara un widget cuyo valor se guarda en ``clave`` y no en el widget.

    Streamlit borra el valor de un widget en cuanto deja de dibujarse (por
    ejemplo, al pasar al otro módulo). Para conservarlo, el valor vive en una
    clave propia y el widget se inicializa desde ella en cada ejecución; el
    widget debe declararse con ``on_change=guardar_widget, args=(clave,)``.

    Returns:
        La clave que debe usar el widget.
    """
    widget = f"w_{clave}"
    st.session_state[widget] = st.session_state.get(clave, inicial)
    return widget


def guardar_widget(clave: str) -> None:
    """Copia el valor del widget a su clave persistente (callback)."""
    st.session_state[clave] = st.session_state[f"w_{clave}"]
