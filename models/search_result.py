"""Modelo de resultado de una búsqueda.

Todos los algoritmos del paquete ``algoritmos`` devuelven una instancia de
:class:`SearchResult`. Mantener un único modelo de salida permite comparar los
cinco algoritmos bajo las mismas condiciones y evita que la capa de
presentación dependa de los detalles internos de cada búsqueda.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Hashable, Optional

# Identificador de nodo. OSMnx utiliza enteros grandes y los grafos de prueba
# utilizan cadenas: no se asume ningún tipo concreto ni numeración consecutiva.
NodeId = Hashable

# Clave de arista. En un MultiDiGraph identifica cuál de las aristas paralelas
# entre dos nodos fue efectivamente utilizada; en un DiGraph simple es None.
EdgeKey = Optional[Hashable]

# Arista concreta recorrida: (origen, destino, clave).
EdgeRef = tuple[NodeId, NodeId, EdgeKey]


@dataclass
class SearchResult:
    """Resultado de ejecutar un algoritmo de búsqueda sobre un grafo.

    Attributes:
        algoritmo: Nombre del algoritmo que produjo el resultado.
        encontrado: True si existe (y se halló) un camino origen -> destino.
        camino: Secuencia ordenada de nodos del recorrido, origen incluido.
        aristas: Aristas concretas utilizadas, en el orden del recorrido.
        distancia_metros: Costo real acumulado del camino. ``None`` cuando no
            hay solución (nunca 0.0, para no confundirlo con un recorrido
            válido en el que origen y destino coinciden).
        nodos_expandidos: Cantidad de expansiones efectivas realizadas.
        tiempo_ms: Tiempo de ejecución de la búsqueda, en milisegundos.
        orden_expansion: Nodos en el orden exacto en que fueron expandidos.
        mensaje: Información adicional (motivo de fallo, aclaraciones, etc.).
        arbol: Árbol de búsqueda al terminar: cada nodo generado (salvo el
            origen) con su padre y el peso de la arista que los une.
    """

    algoritmo: str
    encontrado: bool
    camino: list[NodeId] = field(default_factory=list)
    aristas: list[EdgeRef] = field(default_factory=list)
    distancia_metros: Optional[float] = None
    nodos_expandidos: int = 0
    tiempo_ms: float = 0.0
    orden_expansion: list[NodeId] = field(default_factory=list)
    mensaje: str = ""
    arbol: dict[NodeId, tuple[NodeId, float]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Valida la coherencia interna del resultado.

        Se verifica en el propio modelo para que ningún algoritmo pueda
        devolver métricas contradictorias (por ejemplo, un camino vacío con
        una distancia asociada).
        """
        if self.encontrado:
            if not self.camino:
                raise ValueError("Un resultado encontrado debe tener un camino no vacío.")
            if self.distancia_metros is None:
                raise ValueError("Un resultado encontrado debe tener una distancia.")
            if len(self.aristas) != len(self.camino) - 1:
                raise ValueError(
                    "La cantidad de aristas debe ser igual a la cantidad de nodos menos uno."
                )
        else:
            if self.camino:
                raise ValueError("Un resultado sin solución no puede tener camino.")
            if self.aristas:
                raise ValueError("Un resultado sin solución no puede tener aristas.")
            if self.distancia_metros is not None:
                raise ValueError(
                    "Un resultado sin solución debe tener distancia_metros = None."
                )
        if self.nodos_expandidos != len(self.orden_expansion):
            raise ValueError(
                "nodos_expandidos debe coincidir con la longitud de orden_expansion."
            )
        if self.nodos_expandidos < 0:
            raise ValueError("nodos_expandidos no puede ser negativo.")
        if self.tiempo_ms < 0:
            raise ValueError("tiempo_ms no puede ser negativo.")

    @property
    def cantidad_aristas(self) -> int:
        """Cantidad de conexiones (saltos) del camino encontrado."""
        return len(self.aristas)

    @property
    def nodo_origen(self) -> Optional[NodeId]:
        """Primer nodo del camino, o None si no hay solución."""
        return self.camino[0] if self.camino else None

    @property
    def nodo_destino(self) -> Optional[NodeId]:
        """Último nodo del camino, o None si no hay solución."""
        return self.camino[-1] if self.camino else None
