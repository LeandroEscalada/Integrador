"""Paquete ZIP de resultados y recursos gráficos de una comparación."""

from __future__ import annotations

import re
import unicodedata
from io import BytesIO
from typing import Mapping
from zipfile import ZIP_DEFLATED, ZipFile

import networkx as nx

from core.metrics import AlgorithmBenchmark
from models.search_result import NodeId
from views.export_images import arboles_png, mapas_png


def _nombre_archivo(algoritmo: str) -> str:
    texto = algoritmo.replace("*", " estrella")
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", texto.lower()).strip("-")


def exportar_paquete(
    csv: bytes,
    comparacion: list[AlgorithmBenchmark],
    grafo: nx.Graph,
    origen: NodeId,
    destino: NodeId,
    colores: Mapping[str, str],
) -> bytes:
    """Empaqueta el CSV y un PNG de árbol y mapa por cada algoritmo."""
    arboles = arboles_png(comparacion, grafo, origen, destino, colores)
    mapas = mapas_png(comparacion, grafo, origen, destino, colores)
    salida = BytesIO()
    with ZipFile(salida, "w", compression=ZIP_DEFLATED) as paquete:
        paquete.writestr(
            "LEEME.txt",
            (
                "Comparación de algoritmos - Smart Route IA\n\n"
                "comparacion_algoritmos.csv contiene registros identificados "
                "por Tipo de registro:\n"
                "- resultado: métricas resumidas por algoritmo.\n"
                "- gráfico: valores usados por los gráficos comparativos.\n"
                "- árbol: nodos, relaciones padre-hijo y orden de expansión.\n"
                "- recorrido: aristas ordenadas del camino encontrado.\n\n"
                "arboles/ contiene un PNG por árbol de búsqueda. mapas/ contiene "
                "un PNG por algoritmo con la red vial y el camino resaltado; "
                "los mapas no incluyen teselas cartográficas de fondo.\n"
                "Datos de red: © OpenStreetMap contributors.\n"
            ),
        )
        paquete.writestr("comparacion_algoritmos.csv", csv)
        for algoritmo in arboles:
            nombre = _nombre_archivo(algoritmo)
            paquete.writestr(f"arboles/{nombre}.png", arboles[algoritmo])
            paquete.writestr(f"mapas/{nombre}.png", mapas[algoritmo])
    return salida.getvalue()
