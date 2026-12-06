# SmartRoute IA

Sistema inteligente de planificación de rutas de distribución urbana mediante
algoritmos de búsqueda informada y desinformada, sobre una representación en
grafo de una red vial real.

> **Estado: Etapa 1 completada — núcleo de búsqueda.**
> La interfaz web, la descarga de mapas reales, el agente completo y la
> simulación corresponden a etapas posteriores (ver *Estado actual*).

## Descripción

El sistema permitirá planificar recorridos de entrega sobre la red vial de una
ciudad, comparar el comportamiento de cinco algoritmos de búsqueda bajo las
mismas condiciones y replanificar rutas ante bloqueos simulados de calles.

Se organiza en tres módulos:

1. **Planificación inteligente de rutas**: depósito, múltiples entregas, orden
   automático de visitas y cálculo de caminos con A\*.
2. **Comparador de algoritmos**: ejecución de los cinco algoritmos entre un
   origen y un destino, con tablas y gráficos de distancia, nodos expandidos y
   tiempo de ejecución.
3. **Simulación y replanificación**: desplazamiento del vehículo, bloqueo de
   tramos y recálculo de la ruta desde la posición actual.

## Objetivo académico

Trabajo integrador de la materia **Inteligencia Artificial y Sistemas
Expertos** (4.º año, Licenciatura en Sistemas de Información).

El objetivo es demostrar la aplicación práctica de los algoritmos de búsqueda
estudiados, comprender su funcionamiento interno y evaluar experimentalmente su
rendimiento. La inteligencia artificial del proyecto se fundamenta en los
algoritmos de búsqueda y en el comportamiento de un **agente inteligente basado
en objetivos**; no se utilizan modelos de lenguaje, redes neuronales ni
aprendizaje automático.

No se busca desarrollar un sistema logístico comercial.

### Algoritmos implementados

Los cinco algoritmos están implementados **manualmente**, sin utilizar las
funciones de búsqueda de NetworkX:

| Algoritmo | Tipo | Estructura | Función de evaluación | Óptimo |
| --- | --- | --- | --- | --- |
| BFS | No informada | Cola FIFO | profundidad | Sí en número de saltos |
| DFS | No informada | Pila LIFO | profundidad | No |
| Dijkstra | No informada | Cola de prioridad | `f(n) = g(n)` | Sí en distancia |
| Búsqueda voraz | Informada | Cola de prioridad | `f(n) = h(n)` | No |
| A\* | Informada | Cola de prioridad | `f(n) = g(n) + h(n)` | Sí con h admisible |

Donde `g(n)` es el costo real acumulado desde el origen y `h(n)` el costo
estimado hasta el destino.

NetworkX se usa únicamente como estructura de datos del grafo. Sus algoritmos
de búsqueda aparecen solo en las pruebas automatizadas, como referencia
independiente para verificar nuestros resultados.

## Tecnologías

| Tecnología | Uso | Etapa |
| --- | --- | --- |
| Python 3.13 | Lenguaje principal | 1 |
| NetworkX 3.4.2 | Representación y manipulación de grafos | 1 |
| Pytest 8.3.4 | Pruebas automatizadas | 1 |
| OSMnx | Obtención de redes viales | posterior |
| OpenStreetMap | Fuente de datos geográficos | posterior |
| Streamlit | Interfaz web | posterior |
| Folium + Streamlit-Folium | Mapas interactivos | posterior |
| Pandas | Presentación de resultados | posterior |
| Plotly | Gráficos comparativos | posterior |

Las dependencias de etapas posteriores están documentadas y comentadas en
`requirements.txt`; **todavía no se instalan**, para mantener el entorno mínimo.

## Estructura de directorios

```
SmartRoute-IA/
├── app.py                  # Punto de entrada Streamlit (reservado)
├── requirements.txt        # Dependencias de ejecución
├── requirements-dev.txt    # Dependencias de desarrollo
├── README.md
├── .gitignore
│
├── algoritmos/             # NÚCLEO DE IA: algoritmos de búsqueda
│   ├── bfs.py              #   búsqueda en amplitud
│   ├── dfs.py              #   búsqueda en profundidad
│   ├── dijkstra.py         #   costo uniforme
│   ├── greedy.py           #   búsqueda voraz
│   ├── astar.py            #   A* (algoritmo principal)
│   ├── heuristics.py       #   h(n): nula, euclidiana, Haversine, tabulada
│   └── common.py           #   validaciones, sucesores, métricas, tiempo
│
├── core/                   # LÓGICA DE APLICACIÓN (reservado)
│   ├── graph_manager.py    #   obtención y gestión de grafos viales
│   ├── agent.py            #   agente inteligente basado en objetivos
│   ├── planner.py          #   orden de entregas (vecino más cercano)
│   ├── simulator.py        #   simulación, bloqueos y replanificación
│   └── metrics.py          #   agregación de métricas comparativas
│
├── models/                 # MODELOS DE DATOS
│   ├── search_result.py    #   SearchResult (implementado)
│   └── delivery.py         #   punto de entrega (reservado)
│
├── views/                  # PRESENTACIÓN (reservado)
│   ├── planning.py
│   ├── comparison.py
│   └── simulation.py
│
├── data/maps/              # Caché de grafos descargados (etapa posterior)
├── tests/                  # Pruebas automatizadas
├── examples/
│   └── demo_search.py      # Demostración por consola
├── assets/
└── docs/
    └── architecture.md
```

## Instalación

Requisitos: Python 3.11 o superior (desarrollado con 3.13.7) y Git.

Desde la raíz del proyecto, en PowerShell (Windows):

```powershell
py -m venv .venv
```

```powershell
.\.venv\Scripts\Activate.ps1
```

```powershell
python -m pip install --upgrade pip
```

```powershell
pip install -r requirements-dev.txt
```

Si PowerShell impide ejecutar el script de activación, habilitar la política de
ejecución para el usuario actual:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

## Ejecutar las pruebas

Con el entorno virtual activado, desde la raíz del proyecto:

```powershell
python -m pytest
```

Para ver el detalle de cada prueba:

```powershell
python -m pytest -v
```

## Ejecutar la demostración inicial

```powershell
python examples/demo_search.py
```

La demostración ejecuta los cinco algoritmos sobre el grafo dirigido de
ejemplo (S, A, B, C, D, M) y muestra una tabla comparativa con distancia
recorrida, cantidad de saltos, nodos expandidos, tiempo de ejecución, camino
encontrado y orden de expansión.

Resultado esperado entre `S` y `M`:

| Algoritmo | Distancia | Saltos | Nodos expandidos | Camino |
| --- | ---: | ---: | ---: | --- |
| BFS | 1300 m | 3 | 5 | S → A → C → M |
| DFS | 1300 m | 3 | 3 | S → A → C → M |
| Dijkstra | **900 m** | 4 | 5 | S → A → B → D → M |
| Voraz | 1000 m | 3 | 3 | S → B → D → M |
| A\* | **900 m** | 4 | 4 | S → A → B → D → M |

El ejemplo muestra dos resultados centrales del trabajo: el camino con menos
conexiones (BFS, 3 saltos y 1300 m) no es el de menor distancia, y A\* alcanza
el mismo óptimo que Dijkstra expandiendo menos nodos gracias a la heurística.

## Uso del núcleo desde código

```python
import networkx as nx
from algoritmos import astar
from algoritmos.heuristics import haversine_distance

grafo = nx.MultiDiGraph()
grafo.add_node(1, x=-58.3816, y=-34.6037)   # x = longitud, y = latitud
grafo.add_node(2, x=-58.3700, y=-34.6090)
grafo.add_edge(1, 2, key=0, length=1580.0)  # length en metros

resultado = astar(grafo, 1, 2, haversine_distance)
print(resultado.camino, resultado.distancia_metros, resultado.nodos_expandidos)
```

Los cinco algoritmos comparten la firma
`algoritmo(grafo, origen, destino, heuristic=None)` y devuelven un
`SearchResult` con: `algoritmo`, `encontrado`, `camino`, `aristas`,
`distancia_metros`, `nodos_expandidos`, `tiempo_ms`, `orden_expansion` y
`mensaje`. Cuando no existe camino, `encontrado = False`, `camino = []` y
`distancia_metros = None` (nunca `0.0`).

## Estado actual del desarrollo

### Implementado (Etapa 1)

- [x] Estructura del proyecto y entorno virtual
- [x] Modelo `SearchResult` con validación de coherencia de métricas
- [x] Utilidades comunes: validaciones, sucesores, pesos, reconstrucción, tiempo
- [x] BFS, DFS, Dijkstra, búsqueda voraz y A\* implementados manualmente
- [x] Heurísticas: nula, euclidiana, Haversine y tabulada
- [x] Verificación de consistencia/admisibilidad de heurísticas
- [x] Soporte de `DiGraph` y `MultiDiGraph` con aristas paralelas
- [x] 130 pruebas automatizadas (todas superadas)
- [x] Demostración comparativa por consola

### Pendiente (etapas posteriores)

- [ ] Descarga de redes viales reales con OSMnx (`core/graph_manager.py`)
- [ ] Agente inteligente basado en objetivos (`core/agent.py`)
- [ ] Orden de entregas con vecino más cercano (`core/planner.py`)
- [ ] Simulación del vehículo y bloqueo de tramos (`core/simulator.py`)
- [ ] Métricas agregadas con múltiples ejecuciones (`core/metrics.py`)
- [ ] Interfaz web con Streamlit y mapas con Folium (`views/`, `app.py`)

## Documentación

- [`docs/architecture.md`](docs/architecture.md): arquitectura en capas,
  responsabilidades y decisiones de diseño.
