"""Estado de la sesión: un único lugar para las reglas de coherencia.

Streamlit vuelve a ejecutar el script completo ante cada interacción y solo
conserva lo que se guarda en ``st.session_state``. Este módulo concentra qué se
guarda y, sobre todo, **cuándo deja de valer**:

* **Zona cargada** (``geo_*``): la red vial sobre la que se trabaja. Se
  distingue de la zona *elegida* en la barra lateral: cambiar un control no
  descarta nada hasta que el usuario confirma la carga de la nueva zona.
* **Escenario** (``sel_*``): depósito, entregas y regreso. Ver
  ``views.selection``.
* **Plan original, óptimo y simulación** (``derivado_*``): calculados a partir
  del escenario; se borran juntos cuando el escenario cambia.
* **Fase** del módulo principal (``op_fase``): escenario, planificación,
  simulación o resultados.
* **Comparación** (``cmp_*``): origen, destino y resultados del comparador,
  guardados con la huella de los parámetros que los produjeron.
* **Encuadre y clics de cada mapa** (``vista_*``, ``click_*``).

Ninguna clave depende de que un widget esté dibujado, de modo que cambiar de
módulo no borra el estado del otro. Todas las funciones son puras sobre un
diccionario y se prueban sin levantar Streamlit.
"""

from __future__ import annotations

from typing import Any, MutableMapping, Optional

from core import graph_manager as gm
from views import selection

# --------------------------------------------------------------------------- #
# Claves
# --------------------------------------------------------------------------- #
ZONA_CARGADA = "geo_zona_cargada"

FASE = "op_fase"
CONFIRMACION = "op_confirmacion"
AVISO = "op_aviso"

# Módulos con avisos propios (uno no muestra los del otro).
MODULO_OPERACION = "operacion"
MODULO_COMPARADOR = "comparador"

PLAN = f"{selection.PREFIJO_DERIVADO}plan"
PLAN_FIRMA = f"{selection.PREFIJO_DERIVADO}plan_firma"
OPTIMO = f"{selection.PREFIJO_DERIVADO}optimo"
SIMULACION = f"{selection.PREFIJO_DERIVADO}simulacion"
ULTIMO_CORTE = f"{selection.PREFIJO_DERIVADO}ultimo_corte"
CORTE_CANDIDATO = f"{selection.PREFIJO_DERIVADO}corte_candidato"
TRAMO_VISIBLE = f"{selection.PREFIJO_DERIVADO}tramo_visible"

CMP_ORIGEN = "cmp_origen"
CMP_DESTINO = "cmp_destino"
CMP_RESULTADO = "cmp_resultado"
CMP_FIRMA = "cmp_firma"
CLAVES_COMPARACION = (CMP_ORIGEN, CMP_DESTINO, CMP_RESULTADO, CMP_FIRMA)

PREFIJO_VISTA = "vista_"
PREFIJO_LECTURA = "lectura_vista_"
PREFIJO_CLICK = "click_"
PREFIJO_BASE = "base_vista_"

# Fases del módulo principal, en orden.
ESCENARIO = "escenario"
PLANIFICACION = "planificacion"
SIMULACION_EN_CURSO = "simulacion"
RESULTADOS = "resultados"
FASES = (ESCENARIO, PLANIFICACION, SIMULACION_EN_CURSO, RESULTADOS)

ZOOM_INICIAL = 15


# --------------------------------------------------------------------------- #
# Zona cargada
# --------------------------------------------------------------------------- #
def zona_cargada(estado: MutableMapping[str, Any]) -> Optional[gm.Zone]:
    """Zona cuya red vial está cargada, o None si todavía no hay ninguna."""
    return estado.get(ZONA_CARGADA)


def hay_trabajo(estado: MutableMapping[str, Any]) -> bool:
    """True si cambiar de zona descartaría algo que el usuario armó."""
    return selection.hay_marcas(estado) or any(
        estado.get(clave) is not None
        for clave in (PLAN, SIMULACION, CMP_ORIGEN, CMP_DESTINO, CMP_RESULTADO)
    )


def aplicar_zona(estado: MutableMapping[str, Any], zona: gm.Zone) -> bool:
    """Fija la zona cargada y descarta lo que pertenecía al grafo anterior.

    Los identificadores de nodo pertenecen a un grafo concreto: el escenario,
    el recorrido, la simulación, la comparación y el encuadre de los mapas de
    otra zona no tienen sentido sobre la nueva.

    Returns:
        True si la zona cambió (y por lo tanto se descartó lo anterior).
    """
    anterior = zona_cargada(estado)
    estado[ZONA_CARGADA] = zona
    if anterior is not None and anterior.slug == zona.slug:
        return False
    selection.limpiar_seleccion(estado)
    estado[selection.CLAVE_ZONA] = zona.slug
    limpiar_comparacion(estado)
    for clave in [
        c
        for c in list(estado)
        if c.startswith((PREFIJO_VISTA, PREFIJO_LECTURA, PREFIJO_CLICK, PREFIJO_BASE))
    ]:
        estado.pop(clave, None)
    estado[FASE] = ESCENARIO
    estado.pop(CONFIRMACION, None)
    limpiar_aviso(estado, MODULO_OPERACION)
    limpiar_aviso(estado, MODULO_COMPARADOR)
    return anterior is not None


# --------------------------------------------------------------------------- #
# Plan original y simulación
# --------------------------------------------------------------------------- #
def plan_vigente(estado: MutableMapping[str, Any]):
    """Recorrido planificado, solo si corresponde al escenario actual.

    Si la huella guardada no coincide con la del escenario, el recorrido (y
    todo lo derivado) se descarta: nunca se muestra un resultado calculado
    para una configuración anterior.
    """
    plan = estado.get(PLAN)
    if plan is None:
        return None
    if estado.get(PLAN_FIRMA) != selection.firma(estado):
        selection.invalidar_derivados(estado)
        return None
    return plan


def guardar_plan(estado: MutableMapping[str, Any], plan) -> None:
    """Guarda el plan original y pasa a la fase de planificación.

    Descarta un óptimo o una simulación anteriores: correspondían a otro plan.
    """
    for clave in (OPTIMO, SIMULACION, ULTIMO_CORTE, CORTE_CANDIDATO, TRAMO_VISIBLE):
        estado.pop(clave, None)
    selection.reiniciar_reubicacion(estado)
    estado[PLAN] = plan
    estado[PLAN_FIRMA] = selection.firma(estado)
    ir_a(estado, PLANIFICACION)


def simulacion_vigente(estado: MutableMapping[str, Any]):
    """Simulación en curso, solo si su plan sigue siendo el vigente."""
    simulacion = estado.get(SIMULACION)
    if simulacion is None:
        return None
    plan = plan_vigente(estado)
    if plan is None or simulacion.plan_original is not plan:
        for clave in (SIMULACION, ULTIMO_CORTE, CORTE_CANDIDATO):
            estado.pop(clave, None)
        return None
    return simulacion


def guardar_simulacion(estado: MutableMapping[str, Any], simulacion) -> None:
    """Guarda la simulación recién iniciada y pasa a la fase de simulación."""
    estado[SIMULACION] = simulacion
    estado.pop(ULTIMO_CORTE, None)
    estado.pop(CORTE_CANDIDATO, None)
    ir_a(estado, SIMULACION_EN_CURSO)


def descartar_simulacion(estado: MutableMapping[str, Any]) -> None:
    """Borra la simulación y vuelve a la fase de planificación (plan intacto)."""
    for clave in (SIMULACION, ULTIMO_CORTE, CORTE_CANDIDATO):
        estado.pop(clave, None)
    ir_a(estado, PLANIFICACION)


def editar_escenario(estado: MutableMapping[str, Any]) -> None:
    """Vuelve al Estado 1 descartando el recorrido y la simulación."""
    selection.invalidar_derivados(estado)
    selection.reiniciar_reubicacion(estado)
    ir_a(estado, ESCENARIO)


def ir_a(estado: MutableMapping[str, Any], fase: str) -> None:
    """Cambia de fase (la coherencia la verifica :func:`fase_actual`)."""
    if fase not in FASES:
        raise ValueError(f"Fase desconocida: {fase!r}.")
    estado[FASE] = fase
    # El aviso y la confirmación pendiente de una fase no valen en otra.
    limpiar_aviso(estado)
    estado.pop(CONFIRMACION, None)


def fase_actual(estado: MutableMapping[str, Any]) -> str:
    """Fase del módulo principal, corregida si su estado no la sostiene.

    Una fase posterior exige lo que producen las anteriores: sin plan vigente
    no hay planificación que mostrar, y sin simulación no hay ni simulación ni
    resultados. Si falta algo se retrocede a la última fase válida.
    """
    fase = estado.get(FASE, ESCENARIO)
    if fase not in FASES:
        fase = ESCENARIO
    if fase in (SIMULACION_EN_CURSO, RESULTADOS) and simulacion_vigente(estado) is None:
        fase = PLANIFICACION
    if fase == PLANIFICACION and plan_vigente(estado) is None:
        fase = ESCENARIO
    estado[FASE] = fase
    return fase


# --------------------------------------------------------------------------- #
# Confirmación de acciones que descartan trabajo
# --------------------------------------------------------------------------- #
def pedir_confirmacion(estado: MutableMapping[str, Any], accion: str) -> None:
    """Deja pendiente una acción que descarta trabajo hasta que se confirme."""
    estado[CONFIRMACION] = accion


def confirmacion_pendiente(estado: MutableMapping[str, Any]) -> Optional[str]:
    """Acción esperando confirmación, o None."""
    return estado.get(CONFIRMACION)


def cancelar_confirmacion(estado: MutableMapping[str, Any]) -> None:
    """Descarta la acción pendiente sin ejecutarla."""
    estado.pop(CONFIRMACION, None)


# --------------------------------------------------------------------------- #
# Comparador
# --------------------------------------------------------------------------- #
def limpiar_comparacion(estado: MutableMapping[str, Any]) -> None:
    """Borra el origen, el destino y los resultados del comparador."""
    for clave in CLAVES_COMPARACION:
        estado.pop(clave, None)


def guardar_comparacion(
    estado: MutableMapping[str, Any], resultado: list, firma: tuple
) -> None:
    """Guarda los resultados junto con los parámetros que los produjeron."""
    estado[CMP_RESULTADO] = resultado
    estado[CMP_FIRMA] = firma


def comparacion_vigente(estado: MutableMapping[str, Any], firma: tuple):
    """Resultados del comparador solo si se obtuvieron con estos parámetros.

    Cambiar las repeticiones, el modo, el origen o el destino deja de
    mostrar la tabla anterior: sus números corresponderían a otro experimento.
    """
    if estado.get(CMP_FIRMA) != firma:
        return None
    return estado.get(CMP_RESULTADO)


def sincronizar_comparacion(estado: MutableMapping[str, Any], grafo) -> bool:
    """Descarta un origen o destino que ya no pertenece al grafo cargado.

    Returns:
        True si se descartó algo.
    """
    descartado = False
    for clave in (CMP_ORIGEN, CMP_DESTINO):
        nodo = estado.get(clave)
        if nodo is not None and nodo not in grafo:
            estado.pop(clave, None)
            estado.pop(CMP_RESULTADO, None)
            estado.pop(CMP_FIRMA, None)
            descartado = True
    return descartado


# --------------------------------------------------------------------------- #
# Encuadre y clics de los mapas
# --------------------------------------------------------------------------- #
def vista_guardada(
    estado: MutableMapping[str, Any], mapa: str, zona: gm.Zone
) -> tuple[tuple[float, float], int]:
    """Centro y zoom con los que dibujar el mapa indicado.

    Cada interacción vuelve a construir el mapa; sin recordar la vista el
    usuario perdería el encuadre con cada clic. Si todavía no hay vista
    guardada se usa el centro de la zona.
    """
    guardada = estado.get(PREFIJO_VISTA + mapa)
    if guardada is None:
        return (zona.lat, zona.lon), ZOOM_INICIAL
    (lat, lon), zoom = guardada
    return (lat, lon), zoom


def fijar_vista(
    estado: MutableMapping[str, Any],
    mapa: str,
    centro: tuple[float, float],
    zoom: int,
) -> None:
    """Impone un encuadre (por ejemplo, para mostrar un recorrido nuevo)."""
    estado[PREFIJO_VISTA + mapa] = ((float(centro[0]), float(centro[1])), int(zoom))
    # La vista inicial del mapa debe pasar a ser la impuesta (ver vista_base).
    estado.pop(PREFIJO_BASE + mapa, None)


def vista_base(
    estado: MutableMapping[str, Any],
    mapa: str,
    huella: str,
    vista: tuple[tuple[float, float], int],
) -> tuple[tuple[float, float], int]:
    """Vista inicial con la que se construye el mapa en esta ejecución.

    ``st_folium`` identifica el componente por el código JavaScript del mapa,
    que incluye su centro y zoom iniciales. Si la vista inicial siguiera al
    encuadre del usuario, cada zoom cambiaría ese código: el mapa se volvería
    a montar desde cero (parpadeo) y un zoom hecho durante la recarga se
    perdería. Por eso la vista inicial solo se actualiza cuando cambia lo que
    se dibuja (``huella``) o cuando se impone un encuadre; mientras tanto el
    código es idéntico, el componente no se remonta y Leaflet conserva el
    zoom y el desplazamiento del usuario.

    Args:
        huella: resumen del contenido dibujado en el mapa.
        vista: encuadre guardado del usuario, que pasa a ser la vista inicial
            si el contenido cambió.
    """
    guardada = estado.get(PREFIJO_BASE + mapa)
    if guardada is not None and guardada[0] == huella:
        return guardada[1]
    estado[PREFIJO_BASE + mapa] = (huella, vista)
    return vista


def recordar_vista(estado: MutableMapping[str, Any], mapa: str, datos: Any) -> bool:
    """Guarda el encuadre que informa el mapa, solo si el usuario lo movió.

    ``st_folium`` devuelve en **cada** ejecución el último centro y zoom que
    conoce, aunque nadie haya tocado el mapa. Si se copiara siempre, un
    encuadre impuesto por :func:`fijar_vista` (al generar un recorrido) se
    perdería en la ejecución siguiente, pisado por el valor viejo. Por eso se
    compara contra la última lectura y se ignora un dato repetido.

    Returns:
        True si el encuadre guardado cambió.
    """
    if not datos:
        return False
    centro = datos.get("center")
    zoom = datos.get("zoom")
    if not centro or zoom is None:
        return False
    lectura = ((float(centro["lat"]), float(centro["lng"])), int(zoom))
    if estado.get(PREFIJO_LECTURA + mapa) == lectura:
        return False
    estado[PREFIJO_LECTURA + mapa] = lectura
    if estado.get(PREFIJO_VISTA + mapa) == lectura:
        return False
    estado[PREFIJO_VISTA + mapa] = lectura
    return True


def leer_click(
    estado: MutableMapping[str, Any], mapa: str, datos: Any
) -> Optional[tuple[float, float]]:
    """Devuelve el clic nuevo del mapa como (lat, lon), o None si ya se procesó.

    ``st_folium`` sigue informando el último clic en cada ejecución: comparar
    contra el ya procesado evita repetir la acción en cada recarga.
    """
    if not datos or not datos.get("last_clicked"):
        return None
    punto = (float(datos["last_clicked"]["lat"]), float(datos["last_clicked"]["lng"]))
    if punto == estado.get(PREFIJO_CLICK + mapa):
        return None
    estado[PREFIJO_CLICK + mapa] = punto
    return punto


# --------------------------------------------------------------------------- #
# Avisos de la última acción
# --------------------------------------------------------------------------- #
# Un aviso no se borra al mostrarse: ``st_folium`` suele provocar una ejecución
# extra justo después de cada acción (informa el centro y el zoom del mapa), y
# un aviso "de una sola vez" se consumiría en esa ejecución sin llegar a verse.
# Por eso permanece hasta la siguiente acción del usuario (otro clic, un botón
# de control o un cambio de fase), que lo reemplaza o lo borra.
def _clave_aviso(modulo: str) -> str:
    return AVISO if modulo == MODULO_OPERACION else f"{AVISO}_{modulo}"


def avisar(
    estado: MutableMapping[str, Any],
    tipo: str,
    texto: str,
    modulo: str = MODULO_OPERACION,
) -> None:
    """Deja un aviso sobre la última acción, visible hasta la siguiente."""
    estado[_clave_aviso(modulo)] = (tipo, texto)


def aviso_vigente(
    estado: MutableMapping[str, Any], modulo: str = MODULO_OPERACION
) -> Optional[tuple[str, str]]:
    """El aviso de la última acción, sin borrarlo."""
    return estado.get(_clave_aviso(modulo))


def limpiar_aviso(
    estado: MutableMapping[str, Any], modulo: str = MODULO_OPERACION
) -> None:
    """Borra el aviso: lo llama cada nueva acción del usuario."""
    estado.pop(_clave_aviso(modulo), None)
