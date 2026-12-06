# Arquitectura de SmartRoute IA

## 1. Enfoque general

El sistema utiliza una **arquitectura monolítica modular** organizada en cuatro
capas. Cada capa solo puede depender de las capas inferiores, lo que evita
dependencias circulares y permite probar y defender el núcleo de inteligencia
artificial de forma aislada.

```
┌──────────────────────────────────────────────────────┐
│  Capa de presentación           app.py, views/       │
│  Interfaz web (Streamlit), mapas (Folium)            │
└───────────────────────┬──────────────────────────────┘
                        │ usa
┌───────────────────────▼──────────────────────────────┐
│  Capa de lógica de aplicación   core/                │
│  Agente, planificador, simulador, métricas           │
└──────────┬────────────────────────────┬──────────────┘
           │ usa                        │ usa
┌──────────▼──────────────┐  ┌──────────▼──────────────┐
│  Núcleo de IA           │  │  Datos geográficos      │
│  algoritmos/            │  │  core/graph_manager.py  │
│  BFS, DFS, Dijkstra,    │  │  OSMnx, OpenStreetMap,  │
│  voraz, A*, heurísticas │  │  caché en data/maps/    │
└──────────┬──────────────┘  └──────────┬──────────────┘
           └────────────┬───────────────┘
                        │ usa
                ┌───────▼────────┐
                │  models/       │
                │  SearchResult  │
                └────────────────┘
```

## 2. Responsabilidades por capa

### 2.1 Capa de presentación (`app.py`, `views/`)

Interacción con el usuario: selección de la ciudad, del depósito y de los
puntos de entrega, visualización de mapas y presentación de tablas y gráficos.

**No contiene ninguna implementación de algoritmos de búsqueda.** Solo invoca
la capa de lógica de aplicación y muestra los `SearchResult` recibidos.

Estado: reservada para una etapa posterior.

### 2.2 Capa de lógica de aplicación (`core/`)

Coordina el sistema y contiene el conocimiento del dominio logístico:

- `agent.py`: agente inteligente basado en objetivos. Mantiene el estado
  interno (posición actual, depósito, entregas pendientes y completadas,
  recorrido planificado, tramos bloqueados y distancia acumulada) y ejecuta el
  ciclo **percepción → planificación → acción → actualización del estado**.
- `planner.py`: decide el orden de las entregas con la heurística del **vecino
  más cercano**, usando el costo del camino realmente disponible. Esta técnica
  no garantiza el óptimo global y **no debe confundirse con la función `h(n)`**
  de A\*: la primera ordena los destinos, la segunda guía la expansión de nodos
  dentro de una única búsqueda.
- `simulator.py`: desplazamiento del vehículo, bloqueo de tramos, detección de
  rutas afectadas y replanificación desde la posición actual considerando solo
  las entregas pendientes.
- `metrics.py`: agregación de métricas de múltiples ejecuciones para el
  comparador.

Estado: reservada para etapas posteriores.

### 2.3 Núcleo de inteligencia artificial (`algoritmos/`)

Implementado en la etapa actual. Contiene los cinco algoritmos de búsqueda, las
funciones heurísticas y las utilidades comunes.

- `common.py`: validación de nodos y pesos, generación de sucesores respetando
  el sentido de circulación, reconstrucción del camino, medición del tiempo y
  construcción del `SearchResult`. Centralizar esto garantiza que los cinco
  algoritmos midan sus métricas **con el mismo criterio**, requisito para que
  la comparación experimental sea válida.
- `bfs.py`, `dfs.py`, `dijkstra.py`, `greedy.py`, `astar.py`: un algoritmo por
  módulo, con la misma interfaz pública.
- `heuristics.py`: `null_heuristic`, `euclidean_distance`,
  `haversine_distance`, `table_heuristic` y la verificación `is_consistent`.

**Esta capa funciona sin la interfaz gráfica y sin servicios cartográficos
externos**: solo necesita un grafo de NetworkX en memoria. Es lo que permite
probarla con grafos pequeños y sin conexión a Internet.

### 2.4 Capa de datos geográficos (`core/graph_manager.py`, `data/maps/`)

Obtiene las redes viales de OpenStreetMap mediante OSMnx, las prepara
(simplificación, atributos de longitud) y las almacena en caché en
`data/maps/` para no repetir descargas.

Estado: reservada para una etapa posterior.

### 2.5 Modelos (`models/`)

Estructuras de datos compartidas, sin lógica de negocio. `SearchResult` es el
contrato de salida único de los cinco algoritmos.

## 3. Representación del grafo

La red vial se representa como un grafo **dirigido y ponderado** de NetworkX.

| Elemento | Representa | Atributos |
| --- | --- | --- |
| Nodo | Intersección o punto de la red vial | `x` (longitud), `y` (latitud) |
| Arista | Tramo de calle con su sentido | `length` (metros) |

Decisiones relevantes:

- **Se admiten `DiGraph` y `MultiDiGraph`.** Las redes de OSMnx son
  `MultiDiGraph`: puede haber varias aristas entre las mismas dos
  intersecciones. La función `successors()` detecta el tipo de grafo y actúa en
  consecuencia.
- **Se conserva la clave de la arista utilizada.** Cada paso del camino se
  registra como `(origen, destino, clave)`. Esto será necesario para dibujar el
  recorrido real y para bloquear un tramo concreto en el Módulo 3.
- **Ante aristas paralelas se elige la de menor `length`**, y ante empate la
  primera según el orden de inserción, lo que hace el resultado reproducible.
- **No se asume numeración consecutiva de nodos.** Los identificadores de
  OpenStreetMap son enteros grandes y arbitrarios; los grafos de prueba usan
  cadenas. El código trata los nodos como claves opacas.
- **Los pesos se validan al recorrerlos**: un `length` ausente, no numérico, no
  finito o negativo interrumpe la búsqueda con un `ValueError` explícito.
  `validate_graph_weights()` permite además validar el grafo completo por
  adelantado.

## 4. Interfaz común de los algoritmos

```python
algoritmo(grafo, origen, destino, heuristic=None) -> SearchResult
```

Los cinco algoritmos comparten exactamente esta firma, incluso los no
informados (que ignoran `heuristic`). Es lo que permite al comparador del
Módulo 2 ejecutarlos en un bucle sin conocer sus diferencias internas, y
cambiar de algoritmo en el planificador sin tocar las capas superiores.

El registro `ALGORITHMS` del paquete `algoritmos` asocia nombre y función.

## 5. Criterios de medición

Para que la comparación entre algoritmos sea válida, las tres métricas se
definen una sola vez y se aplican igual a los cinco:

- **Distancia recorrida**: suma de los pesos reales de las aristas
  efectivamente utilizadas, acumulada durante la reconstrucción del camino. Así
  la distancia informada corresponde exactamente al camino devuelto.
- **Nodos expandidos**: cada expansión efectiva, es decir cada vez que se
  examinan los sucesores de un nodo. **No** se cuentan las entradas obsoletas
  extraídas de una cola de prioridad, ni se confunden los nodos descubiertos
  con los expandidos. Si un nodo debe reabrirse y expandirse otra vez, esa
  expansión se cuenta de nuevo. Por construcción,
  `nodos_expandidos == len(orden_expansion)`.
- **Tiempo de ejecución**: medido con `time.perf_counter_ns()`, abarcando solo
  la búsqueda y la obtención de su resultado. Quedan excluidas la descarga de
  mapas, la construcción del grafo, el renderizado de la interfaz y la
  generación de gráficos.

**Prueba de objetivo al extraer de la frontera.** Los cinco algoritmos
comprueban si el nodo es el destino en el momento de sacarlo de la frontera, no
al generarlo. Dijkstra y A\* lo necesitan para garantizar la optimalidad, y
aplicarlo también a BFS, DFS y la búsqueda voraz mantiene la métrica de nodos
expandidos comparable entre los cinco. Una consecuencia observable es que el
nodo destino nunca aparece en `orden_expansion`.

## 6. Reproducibilidad

El comportamiento ante empates está definido, no es casual:

- Las colas de prioridad usan un **contador incremental** como segundo criterio
  de ordenamiento. Ante igual `f(n)` se expande lo insertado primero. Además
  evita comparar identificadores de nodos, que no siempre son comparables entre
  sí (por ejemplo, un entero y una cadena).
- Los sucesores se recorren en el **orden de inserción** de las aristas en el
  grafo, que NetworkX conserva.
- DFS apila los sucesores en orden inverso para expandir primero el primer
  sucesor según ese mismo orden.

Dos ejecuciones sobre el mismo grafo devuelven siempre el mismo camino, las
mismas aristas y el mismo orden de expansión.

## 7. Decisión sobre A\*: sin conjunto de nodos cerrados

A\* no mantiene un conjunto de nodos cerrados. La obsolescencia de las entradas
de la cola se detecta comparando el costo de la entrada con el mejor `g(n)`
conocido. La consecuencia es que **un nodo ya expandido puede reabrirse** si
más tarde aparece un camino más económico hacia él.

Con una heurística **consistente** esto nunca ocurre y el costo adicional es
nulo. Con una heurística admisible pero no consistente, la reapertura es lo que
preserva la optimalidad. Dijkstra usa el mismo esquema; al ser los pesos no
negativos, nunca reabre nodos.

## 8. Dependencias entre módulos

```
views/  ──►  core/  ──►  algoritmos/  ──►  models/
                 └───────────────────────►  models/
```

Ningún módulo de `algoritmos/` importa de `core/` ni de `views/`. `models/` no
importa de ninguna otra capa del proyecto. No existen dependencias circulares.
