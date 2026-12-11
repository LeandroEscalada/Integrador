"""Punto de entrada de la interfaz web (Streamlit) de SmartRoute IA.

Capa de presentación: navegación entre los dos módulos y configuración
geográfica global. Toda la lógica vive en ``core/`` y todos los algoritmos en
``algoritmos/``.

Los tres módulos de la consigna se reparten así:

* **Planificación y simulación inteligente** (``views.operation``): integra
  la planificación del reparto (consigna, módulo 1) y la simulación con
  replanificación (módulo 3) en un único flujo de cuatro estados, porque
  comparten el escenario y la simulación debe ejecutar el plan ya calculado.
* **Comparador de algoritmos** (``views.comparison``): módulo 2.

Uso:
    streamlit run app.py
"""

from __future__ import annotations

import streamlit as st

from views import comparison, operation, shared, zone_preview

# Nombre visible -> función que dibuja la vista.
MODULOS = {
    "Planificación y simulación": operation.render,
    "Comparador de algoritmos": comparison.render,
}


def main() -> None:
    """Configura la página, la zona de trabajo y dibuja el módulo elegido."""
    st.set_page_config(
        page_title="SmartRoute IA",
        page_icon="🚚",
        layout="wide",
    )

    shared.estilos()

    st.sidebar.title("SmartRoute IA")
    st.sidebar.caption(
        "Planificación de rutas de distribución urbana con algoritmos de búsqueda."
    )
    # Clave fija: el módulo elegido se conserva entre ejecuciones, y cambiar
    # de módulo no borra el estado del otro (vive en claves propias).
    eleccion = st.sidebar.radio("Módulo", list(MODULOS), key="app_modulo")
    st.sidebar.divider()

    red, previa = shared.configurar_zona()

    # El pie va al final de la barra: ocupa el alto que dejan libre los
    # controles (unos 860 px) y, en pantallas bajas, conserva una separación.
    st.html(
        "<style>.st-key-pie_barra { margin-top: max(1rem, calc(100vh - 860px)); }</style>"
    )
    with st.sidebar.container(key="pie_barra"):
        st.divider()
        st.caption(
            "Trabajo integrador · Inteligencia Artificial y Sistemas Expertos\n\n"
            "Datos viales: OpenStreetMap vía OSMnx."
        )

    # Mientras la zona elegida no esté cargada se la muestra en el mapa; el
    # trabajo sobre la zona anterior se conserva.
    if previa is not None:
        personalizada = st.session_state[shared.CLAVE_UBICACION] == shared.PERSONALIZADA
        zone_preview.render(previa, personalizada)
        return

    if red is None:
        st.title("SmartRoute IA")
        shared.mensaje(
            "info",
            "Elegí una zona de trabajo en la barra lateral y cargala para comenzar.",
        )
        return

    MODULOS[eleccion](red)


if __name__ == "__main__":
    main()
