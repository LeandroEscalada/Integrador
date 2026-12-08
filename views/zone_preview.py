"""Vista previa de la zona elegida, antes de cargar su red vial.

Capa de presentación. Muestra en el mapa dónde queda la zona indicada en la
barra lateral y qué área abarca su radio. Con una zona personalizada, un clic
en el mapa fija el centro: la latitud y la longitud se completan solas, sin
tener que buscarlas fuera de la aplicación.
"""

from __future__ import annotations

import folium
import streamlit as st

from core import graph_manager as gm
from views import map_components as mc
from views import session_state as ss
from views import shared
from views.map_components import limites_zona

COLOR_ZONA = "#1f6fb2"


# --------------------------------------------------------------------------- #
# Vista
# --------------------------------------------------------------------------- #
def _encuadrar_si_cambio(zona: gm.Zone) -> None:
    """Lleva el mapa a la zona cuando su centro cambia.

    Si el centro es el mismo (se movió el mapa o cambió solo el radio) se
    respeta el encuadre del usuario.
    """
    estado = st.session_state
    centro = (zona.lat, zona.lon)
    if estado.get(shared.CLAVE_CENTRO_VISTO) != centro:
        estado[shared.CLAVE_CENTRO_VISTO] = centro
        mc.encuadrar(estado, mc.MAPA_ZONA, limites_zona(zona))


def render(zona: gm.Zone, personalizada: bool) -> None:
    """Dibuja el mapa de la zona elegida y, si es personalizada, lee el clic."""
    estado = st.session_state
    if personalizada:
        st.title("Elegí la zona en el mapa")
        shared.mensaje(
            "info",
            "**Hacé clic en el mapa** para fijar el centro de la zona: la latitud "
            "y la longitud se completan solas. Podés alejar y arrastrar el mapa "
            "para llegar a otra localidad. Después cargala desde la barra lateral.",
        )
    else:
        st.title(zona.nombre)
        shared.mensaje(
            "info",
            "Vista previa de la zona elegida. Cargala desde la barra lateral para "
            "planificar sobre ella.",
        )

    _encuadrar_si_cambio(zona)
    mapa = mc.nuevo_mapa(mc.MAPA_ZONA, zona)
    # No interactivos: un clic dentro del recuadro debe llegar al mapa.
    folium.Rectangle(
        limites_zona(zona),
        color=COLOR_ZONA,
        weight=2,
        fill=True,
        fill_opacity=0.08,
        interactive=False,
    ).add_to(mapa)
    folium.CircleMarker(
        (zona.lat, zona.lon),
        radius=7,
        color="#ffffff",
        weight=2,
        fill=True,
        fill_color=COLOR_ZONA,
        fill_opacity=1.0,
        interactive=False,
    ).add_to(mapa)

    datos = mc.mostrar_mapa(mapa, mc.MAPA_ZONA)
    st.caption(
        f"Centro: {zona.lat:.6f}, {zona.lon:.6f} · el recuadro marca el área de "
        f"{shared.metros(zona.radio_m)} de radio."
    )
    punto = ss.leer_click(estado, mc.MAPA_ZONA, datos)
    if punto is not None and personalizada:
        shared.elegir_punto(estado, *punto)
        st.rerun()
