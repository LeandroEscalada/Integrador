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
│  Métricas, agente, planificador, simulador           │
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

Interacción con el usuario: selección de la zona y de los puntos,
visualización de mapas y presentación de tablas y gráficos.

**No contiene ninguna implementación de algoritmos de búsqueda ni cálculo de
métricas.** Solo invoca `core/` y muestra lo que recibe.

- `app.py`: zona global y navegación entre los dos módulos. Nada más.
- `views/operation.py`: módulo «Planificación y simulación inteligente»;
  enruta a cada estado del flujo y resuelve el Estado 1 (escenario).
- `views/planning.py`: Estado 2, recorrido planificado y análisis técnico.
- `views/simulation.py`: Estado 3, avance del vehículo y cortes de calle.
- `views/results.py`: Estado 4, comparación del plan contra lo recorrido.
- `views/comparison.py`: comparador de algoritmos (modo libre y modo tramo).
- `views/search_trees.py`: árboles de búsqueda de los cinco algoritmos. Cada
  resultado trae su árbol (`hijo -> (padre, peso)`, la tabla de predecesores)
  y `core/search_tree.py` calcula niveles, g(n) y posiciones sin volver a
  buscar.
- `views/shared.py`: zona elegida y cargada, carga del grafo, resumen de la
  red y botones con confirmación.
- `views/session_state.py`: estado de sesión centralizado (ver §13).
- `views/selection.py`: escenario (depósito, entregas e identidades).
- `views/map_components.py`: colores, marcadores, leyenda y encuadre comunes.
- `views/zone_preview.py`: área de la zona elegida antes de cargarla y
  elección del centro de una zona personalizada con un clic.

Las funciones de estado de `session_state.py`, `selection.py` y las
funciones puras de cada vista operan sobre un diccionario y se prueban sin
levantar Streamlit.

### 2.2 Capa de lógica de aplicación (`core/`)

Coordina el sistema y contiene el conocimiento del dominio:

- `metrics.py`: **implementado**. Medición repetida y comparación de los cinco
  algoritmos (ver §6).
- `graph_manager.py`: **implementado**. Capa de datos geográficos (ver §2.4).
- `planner.py`: **implementado**. Decide el orden de las entregas con la
  heurística del **vecino más cercano**, midiendo la cercanía con el costo del
  camino realmente disponible. Esta técnica no garantiza el óptimo global y
  **no debe confundirse con la función `h(n)`** de A\*: la primera ordena los
  destinos, la segunda guía la expansión de nodos dentro de una única
  búsqueda (ver §11).
- `agent.py`: **implementado**. Agente inteligente basado en objetivos.
  Mantiene el estado interno (posición actual, depósito, entregas pendientes,
  completadas e inalcanzables, recorrido planificado, tramos bloqueados y
  distancia acumulada) y ejecuta el ciclo **percepción → planificación →
  acción → actualización del estado**, dejando constancia en una bitácora.
- `simulator.py`: **implementado**. Dirige el avance del vehículo sobre el
  recorrido planificado, aplica los cortes de calle, decide cuándo hay que
  replanificar y compara lo ocurrido contra la planificación original
  (ver §12).

### 2.3 Núcleo de inteligencia artificial (`algoritmos/`)

Contiene los cinco algoritmos de búsqueda, las funciones heurísticas y las
utilidades comunes.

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

Única parte del sistema que habla con OpenStreetMap. Resuelve cuatro
problemas, cada uno con su decisión de diseño explicada en §4.

1. **Descarga** de la red vial con OSMnx, acotada por un punto y un radio.
2. **Caché** en GraphML dentro de `data/maps/`.
3. **Preparación**: recorte a la parte enrutable y validación de atributos.
4. **Resolución del nodo más cercano** a una coordenada clickeada en el mapa.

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
  recorrido real y para bloquear un tramo concreto durante la simulación.
- **Ante aristas paralelas se elige la de menor `length`**, y ante empate la
  primera según el orden de inserción, lo que hace el resultado reproducible.
- **No se asume numeración consecutiva de nodos.** Los identificadores de
  OpenStreetMap son enteros grandes y arbitrarios; los grafos de prueba usan
  cadenas. El código trata los nodos como claves opacas. Esta decisión de la
  etapa 1 se volvió útil en la etapa 2: permitió incorporar los identificadores
  reales de OSM sin tocar una línea del núcleo.
- **Los pesos se validan al recorrerlos**: un `length` ausente, no numérico, no
  finito o negativo interrumpe la búsqueda con un `ValueError` explícito.
  `validate_graph_weights()` valida el grafo completo por adelantado, y
  `prepare_graph()` lo invoca una sola vez al cargar la red.

## 4. Decisiones de la capa de datos geográficos

### 4.1 Zona acotada por punto y radio, no por ciudad

`graph_from_point(centro, dist=radio)` en lugar del nombre de una ciudad. Una
ciudad completa produce cientos de miles de nodos y vuelve inviable comparar
BFS y DFS. Con 1500 m de radio la red queda en el orden de los 700 nodos:
suficiente para que las diferencias entre algoritmos se vean con claridad.

### 4.2 Caché en dos niveles

| Nivel | Qué guarda | Dónde |
| --- | --- | --- |
| Caché HTTP de OSMnx | Respuestas crudas de Overpass | `data/maps/osm_cache/` |
| Caché de grafos | El grafo descargado, en GraphML | `data/maps/<slug>.graphml` |

El `slug` se deriva del nombre de la zona, **sus coordenadas**, su radio y el
tipo de red, de modo que dos configuraciones distintas nunca comparten
archivo. Las tildes se transliteran para que el nombre de archivo sea seguro.

Incluir las coordenadas no es un detalle: la primera versión usaba solo el
nombre, y como el nombre por defecto de una zona a medida es siempre "Zona
personalizada", **la segunda zona que el usuario definía leía el archivo de la
primera y la aplicación mostraba otra ciudad sin avisar**. Es el tipo de error
más peligroso, porque no falla: devuelve un resultado equivocado con toda
naturalidad. Hay una prueba de regresión que lo fija.

Medición real: la primera descarga tardó **209 s** en la zona del Obelisco y
**438 s** en Rosario; las lecturas posteriores desde la caché, **0,05 s**. Sin esta caché la aplicación
sería inusable, porque Streamlit vuelve a ejecutar el script con cada
interacción. Por eso el grafo además se envuelve en `st.cache_resource` dentro
de la vista, para no releer el archivo en cada clic.

La escritura es **atómica**: se guarda en un archivo temporal y recién al
terminar se lo renombra. Si el proceso se interrumpe a mitad de la escritura
—Streamlit vuelve a ejecutar el script ante cualquier interacción— la caché
queda sin el archivo en lugar de quedar con uno truncado que fallaría en cada
carga posterior.

**La caché guarda la red tal como la entrega OpenStreetMap.** El recorte a la
parte enrutable se aplica siempre al cargar, no antes de guardar: así el
archivo conserva el dato original y la transformación se puede revisar o
cambiar sin volver a descargar.

### 4.3 Tipos en el viaje de ida y vuelta por GraphML

GraphML serializa todo como texto. Si `length`, `x` o `y` volvieran como
cadenas, las distancias se calcularían mal **de forma silenciosa**, que es la
peor clase de error. Por eso `load_graph()` declara los tipos de forma
explícita y una prueba automatizada verifica el viaje de ida y vuelta,
incluidos los identificadores de nodo, las claves de aristas paralelas y los
valores numéricos.

### 4.4 Mayor componente fuertemente conexa

Al recortar la red por un radio, OSMnx deja nodos en el borde con calles de
entrada pero ninguna de salida, y calles de mano única que terminan contra el
límite de la zona. Si el usuario elige uno de esos nodos como origen, **toda
búsqueda falla aunque el grafo parezca conectado**. Ocurrió en la primera
prueba de la interfaz: los cinco algoritmos informaron "sin camino" tras una
única expansión.

En un grafo dirigido, la única garantía de que exista camino entre *cualquier*
par de nodos es que pertenezcan a la misma componente **fuertemente** conexa;
la conexión débil ignora el sentido de circulación y no alcanza. La red de
prueba tenía **una sola componente débilmente conexa pero 16 fuertemente
conexas**, y 6 nodos sin salida.

Por eso `load_or_download()` devuelve siempre la mayor componente fuertemente
conexa. En la zona de prueba eso descarta 15 nodos de 687 (2,2 %) y garantiza
que cualquier punto que el usuario elija sea alcanzable.

### 4.5 Nodo más cercano sin scikit-learn

`osmnx.nearest_nodes` exige instalar **scikit-learn** para construir un árbol
KD sobre un grafo sin proyectar. El proyecto no admite librerías de aprendizaje
automático, así que `nearest_node()` se implementa con un recorrido lineal
sobre los nodos usando la distancia de Haversine. Con grafos de unos miles de
nodos el costo es imperceptible, no agrega dependencias y reutiliza la misma
función de distancia que la heurística de A\*.

### 4.6 Admisibilidad verificada, no supuesta

`verify_haversine_admissibility()` compara, para cada arista, su `length`
contra la distancia en línea recta entre sus extremos. Si alguna arista fuera
más corta que la línea recta, la heurística sobrestimaría y A\* podría perder
la optimalidad.

Resultado sobre la red de prueba: **0 violaciones en 1276 aristas**, con una
relación mínima `length / Haversine` de 1,000000 (el valor exacto medido sobre
la red completa fue 1,000000031). Esto permite **afirmar** que A\* con
Haversine devuelve el camino óptimo sobre la red real, en lugar de suponerlo.

Si alguna red presentara violaciones, el informe devuelve el
`factor_correccion` por el que habría que multiplicar `h(n)` para recuperar la
admisibilidad, a costa de perder algo de poder informativo.

La aplicación **aplica** ese factor: `graph_manager.safe_heuristic(informe)`
devuelve Haversine tal cual si el factor es 1, Haversine escalada
(`heuristics.scaled_heuristic`) si está entre 0 y 1, y la heurística nula si
no hay un factor positivo. Escalar por la peor relación `length / línea recta`
conserva la admisibilidad y la consistencia, de modo que A\* sigue siendo
óptimo aun sobre una red con violaciones. La prueba
`test_escalar_recupera_la_admisibilidad_y_la_optimalidad` lo verifica sobre un grafo construido
para que Haversine sobrestime.

### 4.7 La selección pertenece a un grafo, no a la aplicación

Los identificadores de nodo solo tienen sentido dentro del grafo que los
contiene. Si el usuario elige un origen en una ciudad y después cambia de
zona, ese nodo no existe en el grafo nuevo: leer sus coordenadas lanza
`KeyError` y buscar un camino lanza `ValueError`. En la primera versión eso
rompía la interfaz con un traceback.

`session_state.aplicar_zona()` descarta el escenario, el recorrido, la
simulación, la comparación y el encuadre de los mapas cada vez que cambia la
zona cargada; `selection.sincronizar_estado()` y
`session_state.sincronizar_comparacion()` verifican además que cada nodo
guardado siga perteneciendo al grafo cargado, lo que cubre el caso de volver a
descargar una zona cuyos nodos cambiaron. Son funciones puras sobre el
diccionario de estado, de modo que se prueban sin levantar Streamlit
(`tests/test_session_state.py`, `tests/test_selection_state.py`,
`tests/test_comparison_state.py`).

### 4.8 La descarga se confirma, no se dispara sola

Descargar una zona nueva tarda minutos y durante ese tiempo la página no
responde. Por eso la aplicación no descarga al cambiar el desplegable: si la
zona no está en caché, muestra una advertencia con el tiempo esperable y un
botón explícito, con el área dibujada sobre el mapa. Una zona predefinida ya
descargada se abre al instante, sin botón, salvo que haya trabajo en curso que
se perdería; una personalizada se carga con el botón cuando ya hay otra abierta,
porque sus datos se siguen editando (`shared.carga_automatica`).

## 5. Interfaz común de los algoritmos

```python
algoritmo(grafo, origen, destino, heuristic=None) -> SearchResult
```

Los cinco algoritmos comparten exactamente esta firma, incluso los no
informados (que ignoran `heuristic`). Es lo que permite al comparador
ejecutarlos en un bucle sin conocer sus diferencias internas, y cambiar de
algoritmo en el planificador sin tocar las capas superiores.

El registro `ALGORITHMS` asocia nombre y función; `INFORMED_ALGORITHMS` indica
cuáles reciben realmente la heurística. Una prueba automatizada verifica que
los algoritmos no informados **nunca** la invoquen.

## 6. Criterios de medición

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

### 6.1 Metodología de la comparación (`core/metrics.py`)

Tres reglas, que son el aporte metodológico del comparador:

1. **La distancia, los saltos y los nodos expandidos se toman de una sola
   ejecución**, porque son deterministas: repetirlos no aporta información.
2. **Solo el tiempo se repite**, y se informa la **mediana** con su mínimo y
   máximo. El promedio se contamina con cualquier interrupción del sistema
   operativo; la mediana es robusta frente a esos valores atípicos.
3. **Se descartan ejecuciones de calentamiento** antes de medir, porque la
   primera paga cachés de CPU y resolución de atributos que no forman parte del
   costo real del algoritmo.

Todo resultado informa su cantidad de repeticiones, y la interfaz aclara que
una sola consulta no alcanza para concluir que un algoritmo sea más rápido que
otro en general.

El **exceso sobre el óptimo** se calcula contra Dijkstra, que garantiza el
costo mínimo con pesos no negativos sin depender de ninguna heurística. Cuando
no hay camino, o cuando el óptimo es 0 metros (origen igual al destino), el
porcentaje queda indefinido y se informa como tal, nunca como 0.

## 7. Reproducibilidad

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

Sobre redes reales puede haber **varios caminos de costo óptimo**. Dijkstra y
A\* pueden devolver recorridos distintos con exactamente la misma distancia
(ocurre en la zona de prueba: 31 y 33 saltos para los mismos 3514,6 m). La
comparación válida es por **costo**, no por igualdad de nodos.

## 8. Decisión sobre A\*: sin conjunto de nodos cerrados

A\* no mantiene un conjunto de nodos cerrados. La obsolescencia de las entradas
de la cola se detecta comparando el costo de la entrada con el mejor `g(n)`
conocido. La consecuencia es que **un nodo ya expandido puede reabrirse** si
más tarde aparece un camino más económico hacia él.

Con una heurística **consistente** esto nunca ocurre y el costo adicional es
nulo. Con una heurística admisible pero no consistente, la reapertura es lo que
preserva la optimalidad. Dijkstra usa el mismo esquema; al ser los pesos no
negativos, nunca reabre nodos.

## 9. Dependencias entre módulos

```
views/  ──►  core/  ──►  algoritmos/  ──►  models/
                 └───────────────────────►  models/
```

Ningún módulo de `algoritmos/` importa de `core/` ni de `views/`: el núcleo de
IA no conoce OSMnx, Streamlit ni Pandas. `models/` no importa de ninguna otra
capa del proyecto. No existen dependencias circulares.

OSMnx y Streamlit aparecen únicamente en `core/graph_manager.py` y en
`views/` respectivamente, de modo que las pruebas del núcleo corren sin ellos
y sin conexión a Internet.

## 10. Pruebas

| Archivo | Cubre |
| --- | --- |
| `tests/test_algorithms.py` | Los cinco algoritmos, 20 escenarios de validación |
| `tests/test_heuristics.py` | Heurísticas, admisibilidad y consistencia |
| `tests/test_graph_manager.py` | Caché, tipos en GraphML, componente enrutable, nodo cercano, admisibilidad |
| `tests/test_metrics.py` | Medición repetida, mediana, exceso sobre el óptimo |
| `tests/test_delivery.py` | Modelos de entrega: coherencia del tramo y de la cadena del recorrido |
| `tests/test_planner.py` | Orden del vecino más cercano, distancia contra el óptimo exacto, bloqueos, asimetría |
| `tests/test_agent.py` | Estado interno, ciclo del agente, replanificación por bloqueo |
| `tests/test_comparison_state.py` | Estado de selección del comparador al cambiar de zona |
| `tests/test_selection_state.py` | Selección compartida de depósito y entregas, estado derivado, encuadre del mapa |
| `tests/test_simulator.py` | Avance paso a paso, cortes de calle, replanificación y comparación contra el plan original |

La suite completa corre **sin conexión a Internet**. La única prueba que
descarga datos reales lleva el marcador `network` y está excluida por defecto
en `pytest.ini`; se ejecuta con `python -m pytest -m network`.

## 11. Decisiones de la planificación de entregas

### 11.1 Dos niveles de decisión, dos heurísticas distintas

El reparto exige decidir dos cosas independientes:

| Nivel | Pregunta | Técnica | Garantía |
| --- | --- | --- | --- |
| Recorrido | ¿En qué orden visito las entregas? | Vecino más cercano | Ninguna |
| Camino | ¿Cómo llego de una parada a la siguiente? | A\* con Haversine | Óptimo |

Elegir el mejor orden es el problema del viajante de comercio (TSP), que es
NP-difícil: con `n` entregas hay `n!` recorridos posibles. Se usa entonces una
**heurística constructiva**, el vecino más cercano, que no reconsidera sus
decisiones.

La confusión a evitar es llamar "heurística" a las dos cosas sin distinguirlas.
La heurística del vecino más cercano **no es la función `h(n)`** de A\*: la
primera ordena destinos, la segunda estima el costo restante dentro de una
única búsqueda. Son decisiones de distinto nivel y con distintas garantías.

### 11.2 La cercanía se mide por calles, no en línea recta

Para decidir cuál es la entrega "más cercana" se ejecuta A\* y se usa la
**distancia real del camino**, no la distancia de Haversine.

El motivo es la asimetría que introducen las calles de mano única: en una red
dirigida `d(a, b) ≠ d(b, a)`. La prueba
`test_la_distancia_de_ida_no_es_la_de_vuelta` lo fija sobre un ciclo de mano
única donde ir cuesta 300 m y volver cuesta 100 m. Decidir con la línea recta
—que es simétrica por construcción— produciría órdenes de visita peores, y la
matriz de costos del problema dejaría de representar la red real.

Consecuencia práctica: la matriz de distancias del TSP es **asimétrica**, lo
que descarta las simplificaciones habituales del TSP simétrico.

### 11.3 Costo de la planificación

El vecino más cercano compara todos los destinos pendientes en cada paso:

```
n + (n-1) + (n-2) + ... + 1  =  n(n+1)/2 búsquedas A*
```

Con 10 entregas son 55 búsquedas; con el regreso al depósito, 56. Las pruebas
`test_cantidad_de_busquedas_es_la_esperada` y
`test_el_regreso_suma_una_busqueda_mas` fijan ese número exacto.

`RoutePlan` distingue dos métricas que suelen confundirse:

- `evaluaciones_astar`: todas las búsquedas de la planificación, incluidas las
  descartadas al comparar candidatos. Es el **esfuerzo de planificar**.
- `nodos_expandidos`: solo las expansiones de los tramos que forman el
  recorrido final. Es el **costo del recorrido elegido**.

La clase `_SearchCache` memoriza los resultados por par origen-destino y
contabiliza únicamente las búsquedas efectivamente ejecutadas, de modo que el
tiempo informado es tiempo de cómputo y no una suma inflada por la caché.

### 11.4 La calidad de la heurística se mide, no se supone

`optimal_route()` calcula el recorrido de distancia mínima evaluando las `n!`
permutaciones. **No se usa en la aplicación**: existe para cuantificar cuánto
se aparta la heurística del óptimo. Tiene un tope de
`MAX_ENTREGAS_FUERZA_BRUTA = 8` (40 320 permutaciones) para que la interfaz no
pueda lanzar un cálculo interminable.

El grafo de prueba `grafo_reparto` está construido para que la heurística
**falle**, de modo que la diferencia quede medida:

```
Cadena:  B --- F1 --- D --- A --- F2 --- F3 --- F4 --- C
        -200  -100     0   +100  +200   +300   +400  +500   (metros)

Depósito D, entregas A, B, C, sin regreso:
  Vecino más cercano:  A (100) → B (300) → C (700)  = 1100 m
  Óptimo real:         B (200) → A (300) → C (400)  =  900 m
  Exceso medido:       22,22 %
```

Desde el depósito, A está a 100 m y es lo más cerca; pero arrancar por B —que
está a 200 m, del lado opuesto— evita cruzar dos veces la cadena. El agente
voraz no puede ver eso porque no mira más allá del paso siguiente.

La verificación es doble: `test_ninguna_permutacion_mejora_al_optimo` recalcula
todas las permutaciones con `networkx.shortest_path_length` como referencia
independiente del propio `optimal_route()`.

Sobre la **red vial real** la diferencia también se midió. `examples/measure_planner.py`
compara los dos recorridos en 30 repartos de 6 entregas elegidas al azar sobre
Buenos Aires - Obelisco (672 nodos), con semilla fija para que los números se
puedan reproducir:

| Medida | Valor |
| --- | ---: |
| Exceso medio sobre el óptimo | 8,88 % |
| Exceso mediano | 8,25 % |
| Exceso máximo | 23,57 % |
| Exceso mínimo | 0,00 % |
| Repartos en que alcanzó el óptimo | 2 de 30 (7 %) |

La lectura para el informe: el vecino más cercano **casi nunca encuentra el
óptimo** (7 % de los casos), pero se queda **cerca** (menos del 9 % de más, en
promedio). Es el compromiso típico de una heurística constructiva: renuncia a
la garantía a cambio de un costo que no explota con la cantidad de entregas.

Un ejemplo concreto medido en la aplicación, con depósito en el Obelisco y
4 entregas: recorrido de 5,86 km en 5 tramos, resuelto con 11 búsquedas A\* en
11,8 ms, y en ese caso particular coincidió con el óptimo.

### 11.5 Un destino inalcanzable no invalida el reparto

Si no existe camino hasta una entrega, queda registrada en
`RoutePlan.inalcanzables` y **el resto del recorrido se planifica igual**. Una
dirección inaccesible es un dato a informar, no un motivo para cancelar el
reparto completo.

Un detalle no obvio: un destino inalcanzable desde la posición actual puede ser
alcanzable desde otra parada, porque el grafo es dirigido. Por eso los
destinos **no se descartan en el primer intento fallido**: se reintentan en
cada paso, y solo se declaran inalcanzables cuando ninguno de los pendientes
es alcanzable desde la posición actual.

### 11.6 Los bloqueos no tocan los algoritmos de búsqueda

`blocked_view()` devuelve una **vista** del grafo sin los tramos bloqueados,
construida con `networkx.restricted_view`. La vista no copia el grafo: filtra
las aristas al momento de consultarlas.

La consecuencia importante es de arquitectura: bloquear calles **no exigió
modificar ni una línea de los cinco algoritmos**, que siguen recorriendo la
adyacencia con la misma función `successors()`. Los bloqueos son una propiedad
del grafo sobre el que se busca, no un caso especial de la búsqueda.

Es un uso de NetworkX como estructura de datos, no como motor de búsqueda: el
proyecto prohíbe sus funciones de búsqueda (`nx.shortest_path`, `nx.astar_path`
y similares), no su manipulación de grafos.

Cuando se bloquean todas las aristas paralelas entre dos intersecciones, el par
desaparece de la adyacencia; si queda alguna, la búsqueda la usa. Esto funciona
porque los algoritmos ya conservaban la clave `(u, v, clave)` de cada arista
recorrida desde la Etapa 1.

### 11.7 Qué es del agente y qué del planificador

`DeliveryAgent` **no implementa búsquedas ni decide órdenes de visita**. Sabe:

- qué quiere lograr (entregar todo y volver al depósito),
- cómo está ahora (posición, pendientes, completadas, inalcanzables, bloqueos,
  distancia acumulada),
- y cuándo su plan dejó de servir.

El ciclo se expone como métodos separados para que cada etapa sea observable:

| Etapa | Método | Efecto |
| --- | --- | --- |
| Percepción | `percibir()` | Devuelve un `Perception` inmutable |
| Planificación | `planificar()` / `replanificar()` | Delega en `core.planner` |
| Acción | `ejecutar_tramo()` | Avanza al próximo destino |
| Actualización | (interno a la acción) | Posición, distancia, estado de la entrega |

`Perception` es inmutable a propósito: permite registrar en la bitácora qué
veía el agente cuando tomó cada decisión, que es lo que hace auditable su
comportamiento.

Agregar o quitar una entrega **invalida el plan vigente** en lugar de
parchearlo: un plan que ya no corresponde al objetivo es un plan equivocado.
`bloquear()` devuelve si el bloqueo afecta al recorrido planificado, que es la
percepción que dispara el replanteo durante la simulación.

### 11.8 El regreso al depósito

Un reparto cierra el circuito: el vehículo vuelve a su base. El regreso es
opcional (`volver_al_deposito`) pero está activado por omisión.

El tramo de regreso **no exige que haya habido entregas**: si el vehículo está
fuera del depósito —el caso típico de una replanificación con todo ya
entregado— volver sigue siendo parte del recorrido. La condición es
`volver_al_deposito and posicion != deposito`, no la cantidad de tramos.

## 12. Decisiones de la simulación

### 12.1 La acción elemental es la calle, no el tramo

Hasta la Etapa 3 el agente avanzaba de parada en parada. Para simular hacía
falta bajar un nivel: `DeliveryAgent.avanzar_arista()` recorre **una sola
calle**. No es solo cuestión de animación — es lo que permite cortar una calle
**con el vehículo en movimiento** y que replanifique desde donde está, que es
exactamente lo que pide el enunciado.

`ejecutar_tramo()` se reimplementó encima de la acción elemental: repite
`avanzar_arista()` hasta completar un tramo. Las 26 pruebas del agente de la
Etapa 3 siguen pasando sin modificarse, lo que confirma que el cambio no
alteró el comportamiento observable.

El peso de cada calle se lee con `common.edge_weight()`, que toma la arista
**ya elegida** por su clave. Es distinto de `_best_parallel_edge()`, que elige
entre las aristas paralelas: si al avanzar se volviera a elegir, la distancia
recorrida no coincidiría con la planificada. La prueba
`test_la_suma_de_las_calles_es_la_distancia_del_plan` fija esa igualdad.

### 12.2 Lo recorrido y lo pendiente son dos cosas distintas

El agente guarda tres registros que no hay que confundir:

| Registro | Qué es |
| --- | --- |
| `aristas_recorridas` | Las calles que el vehículo realmente pisó, desvíos incluidos |
| `tramos_recorridos` | Los tramos del plan que llegó a completar |
| `aristas_pendientes` | Lo que falta, con el tramo en curso recortado |

El tercero es el importante para los cortes: del tramo en curso solo cuentan
las calles **que faltan recorrer**. Cortar una calle que el vehículo ya dejó
atrás no lo obliga a nada, y `plan_afectado()` lo refleja.

### 12.3 El corte se conoce al informarlo, no al chocarse

Cuando un corte afecta al recorrido pendiente, `Simulation.bloquear()`
**replanifica en el acto** en lugar de dejar que el vehículo siga avanzando
hasta la calle cortada. Es lo que hace un sistema de navegación real: conoce
el corte apenas se informa y no tiene por qué mandar el vehículo hacia allí.

El agente, por su lado, conserva la otra conducta: si por algún motivo llega a
una calle cortada, `avanzar_arista()` replanifica ahí mismo y lo intenta una
sola vez más. Son dos defensas en distinto nivel, no una duplicada.

Una calle de doble mano son **dos aristas**. `Simulation.bloquear_tramos()`
corta varias de una vez y cuenta **un solo corte y una sola
replanificación**: cortar los dos sentidos por separado haría replanificar dos
veces y mostraría dos efectos parciales que no describen el corte real. Cada
corte queda en `registro_cortes`, que los resultados muestran al final.

`Simulation.iniciar(plan)` **adopta** el recorrido ya planificado mediante
`DeliveryAgent.adoptar_plan()` (que verifica que corresponda al depósito, a la
posición y a las entregas del agente) en lugar de volver a calcularlo: lo que
se simula es exactamente lo que el usuario vio en la planificación.
`reiniciar()` vuelve al depósito con ese mismo objeto de plan y sin cortes.

### 12.4 Un corte no se mide solo en metros

`BlockOutcome` informa cuatro cosas distintas sobre un corte:

- si la calle **ya estaba** cortada (no hubo cambio),
- si **afectaba** al recorrido pendiente,
- si hubo **replanificación**,
- cuánto cambió la **distancia prevista**, y qué entregas quedaron sin camino.

La última distinción es la que evita una lectura equivocada: **un corte puede
acortar el recorrido**. No porque mejore, sino porque dejó entregas
inalcanzables y hay menos para repartir. En ese caso la interfaz no presenta
la diferencia como una variación del costo: dice que las distancias **no son
comparables** porque cubren conjuntos de entregas distintos
(`SimulationSummary.comparable`). En los resultados se habla de «distancia
recorrida», nunca de un recorrido «más corto» a secas.

### 12.5 Un ejemplo medido en la aplicación

Depósito en el Obelisco y 3 entregas sobre la red real (672 nodos):

| Momento | Distancia |
| --- | ---: |
| Plan original | 6,48 km |
| Tras cortar una calle a 1,25 km de reparto | 7,23 km |
| **Costo del corte** | **+755 m (+11,7 %)** |

Las 3 entregas se completaron igual y el vehículo volvió al depósito: el
corte encareció el reparto pero no lo rompió. Liberar después la calle no
reescribe lo ya recorrido —los 7,23 km siguen ahí—, solo vuelve a abrir el
camino para lo que falte.

### 12.6 Liberar una calle devuelve las entregas descartadas

Al levantar un corte, las entregas marcadas como inalcanzables **vuelven a
estar pendientes** antes de replanificar. Lo contrario las perdería para
siempre: el estado `INALCANZABLE` describe una situación del entorno, no una
propiedad de la entrega.

### 12.7 Cortar con un clic: distancia a la geometría de la calle

`graph_manager.nearest_edge_with_distance()` elige la calle **entre todas las
del grafo** y la interfaz informa después si afecta o no al recorrido
pendiente: así el usuario puede cortar también una calle por la que el
vehículo no pasa y ver que no hace falta replanificar.

La distancia se mide **a la geometría real de la calle** (la polilínea
`geometry` de OSMnx, o el segmento entre sus extremos si no la tiene), tomando
el mínimo sobre sus segmentos: al hacer clic sobre el medio de una cuadra
curva el punto está lejos de las dos esquinas pero encima de la calle. Se
proyectan las coordenadas a metros con una aproximación equirectangular local
—válida a escala urbana— y se acota la proyección escalar al intervalo
`[0, 1]` para que el pie de la perpendicular no se escape del segmento.

Un clic a más de **30 m** de cualquier calle no selecciona nada. El corte se
hace en dos pasos: el clic **resalta** la calle (violeta punteado) y el panel
indica si forma parte del recorrido pendiente; recién al confirmar se corta.
Si la calle es de doble mano se ofrece cortar los dos sentidos
(`graph_manager.reverse_edges`); las flechas del resaltado marcan exactamente
las aristas que se cortarían y cambian al desmarcar la opción. La selección
está **apagada por defecto**: así el mapa se puede mover y acercar sin cortar
nada por accidente.

Las mismas funciones de geometría (`edge_coordinates`, `edges_coordinates`)
dibujan los recorridos: las líneas siguen las calles, no la recta entre
esquinas, y cada arista se lee **por su clave**, de modo que con aristas
paralelas se dibuja la que el algoritmo eligió.

### 12.8 El escenario se comparte entre las fases

El depósito y las entregas viven en `views/selection.py`. Cada entrega recibe
una **identidad permanente** (A, B, C…) al marcarse, que no se reutiliza al
quitar otra; el **orden de visita** (1, 2, 3…) es otra cosa, lo decide el
planificador y se muestra aparte. Mezclar las dos cosas hacía que una entrega
cambiara de nombre al replanificar.

Todo lo que se calcula a partir del escenario (el recorrido planificado, el
óptimo exacto, la simulación en curso, el último corte) se guarda bajo el
prefijo `derivado_`. Además el plan se guarda junto con la **firma** del
escenario (zona, depósito, entregas y regreso al depósito): si la firma
cambió, `session_state.plan_vigente()` descarta el plan. Así incluso cambiar
solo la opción de volver al depósito invalida el recorrido, cosa que antes no
ocurría.

### 12.9 Un solo mapa por módulo

Cada módulo tiene **un único mapa** que cambia de contenido según el estado:
marcas del escenario, recorrido planificado, avance de la simulación o
resultados. Mostrar dos mapas a la vez haría la página pesada y ambigua sobre
dónde hay que hacer clic.

## 13. Arquitectura de la interfaz

### 13.1 Flujo de cuatro estados

El módulo «Planificación y simulación inteligente» reemplaza a los antiguos
módulos 1 y 3:

| Estado | Qué se hace | Clic en el mapa |
| --- | --- | --- |
| 1. Escenario | Marcar depósito y entregas | Depósito / entrega |
| 2. Planificación | Ver el recorrido, el orden y el análisis técnico | Sin efecto |
| 3. Simulación | Avanzar, cortar y liberar calles | Solo con el modo corte |
| 4. Resultados | Plan original contra lo recorrido | Sin efecto |

`session_state.fase_actual()` **corrige** la fase si el estado no la sostiene:
sin plan vigente no hay planificación, y sin simulación no hay simulación ni
resultados. Así ningún estado inconsistente (por ejemplo, un plan invalidado)
puede dejar la interfaz mostrando algo que ya no existe.

El plan se calcula **una sola vez** al pulsar «Planificar recorrido»; las
recargas posteriores lo leen del estado. Las acciones que descartan trabajo
(editar el escenario con un plan o una simulación, repetir, cambiar de zona)
piden confirmación con `shared.boton_confirmado`.

### 13.2 Estado de sesión centralizado

Streamlit vuelve a ejecutar el script entero en cada interacción, de modo que
todo lo que debe sobrevivir vive en `st.session_state`. `views/session_state.py`
reúne sus claves y las reglas que las relacionan —fase, plan y firma,
simulación, confirmaciones, comparación, encuadre de cada mapa, clics y
avisos— como funciones puras sobre un diccionario, que se prueban sin
Streamlit (`tests/test_session_state.py`).

Tres detalles de Streamlit condicionan el diseño:

- **Widgets que desaparecen.** Un widget que no se dibuja pierde su valor.
  Los controles que deben sobrevivir a un cambio de fase o de módulo guardan
  su valor en una clave persistente (`shared.clave_widget` /
  `shared.guardar_widget`).
- **Ejecuciones extra del mapa.** `st_folium` informa en cada ejecución su
  último clic, centro y zoom. El clic se procesa solo si es distinto del ya
  procesado en ese mapa (`leer_click`), el encuadre se guarda solo si la
  lectura cambió (`recordar_vista`) y los avisos permanecen hasta la
  siguiente acción del usuario, porque el mapa suele provocar una ejecución
  más justo después de cada acción y un aviso «de una sola vez» se perdería.
- **Recarga de módulos.** Si Streamlit recarga un módulo durante la sesión,
  los enumerados de los objetos guardados en el estado dejan de ser el mismo
  objeto que el importado: por eso la vista compara `SimulationStatus` por
  valor (`==`) y no por identidad.

### 13.3 Encuadre del mapa

La vista (centro y zoom) se guarda por mapa y se respeta entre recargas: el
usuario puede acercarse a una zona y seguir trabajando sin que el mapa salte.
Solo se reencuadra a propósito al generar un recorrido o una comparación:
`map_components.vista_para_limites()` calcula en Python, con la proyección de
Web Mercator, el centro y el mayor zoom que contienen todos los puntos, y lo
guarda como vista nueva. Se evitó `fit_bounds` de Leaflet porque se
reaplicaría en cada recarga y anularía el encuadre elegido por el usuario.

**El zoom no vuelve a montar el mapa.** `st_folium` identifica el componente
por el código JavaScript del mapa, que incluye el centro y el zoom iniciales.
En una primera versión la vista inicial seguía al encuadre del usuario: cada
zoom cambiaba ese código, el mapa se volvía a montar desde cero (parpadeo) y
un zoom hecho durante la recarga se perdía. Ahora la vista inicial
(`session_state.vista_base`) solo cambia cuando cambia **lo que se dibuja**
—resumido por `map_components.huella_contenido`, que recorre tipo,
coordenadas y opciones de cada elemento sin generar el HTML— o cuando se
impone un encuadre. Mientras tanto el código del mapa es idéntico, el
componente no se remonta y Leaflet conserva el zoom y el desplazamiento.
Cuando el contenido sí cambia, el mapa se remonta con el último encuadre del
usuario. No se usan los parámetros `center`/`zoom` de `st_folium`: los
aplica cada vez que difieren del último valor recibido, y devolverle el
encuadre del usuario con una recarga de atraso haría saltar el mapa hacia
atrás.

### 13.4 Convenciones visuales

`views/map_components.py` define una sola paleta para toda la aplicación:
depósito, entrega pendiente, completada e inalcanzable, vehículo, recorrido
original (gris punteado), pendiente (azul), realizado (verde), calle cortada
(rojo) y calle seleccionada (violeta). Cada mapa lleva su leyenda de
convenciones. Las entregas se dibujan con su letra y, si hay recorrido, con una
insignia del orden de visita.

El color nunca es la única señal: la entrega completada lleva ✓, la
inalcanzable ✕, la calle cortada un símbolo de prohibido, el vehículo y el
depósito tienen formas propias, el recorrido original y la calle seleccionada
son punteados y flechas indican el sentido de marcha. Las flechas y los
símbolos son marcadores no interactivos, para no capturar los clics con los que
se elige una calle.

### 13.5 Comparador

El comparador tiene dos modos: **libre** (origen y destino por clic, con la
misma tolerancia de 120 m que el escenario) y **tramo** (un tramo del
recorrido planificado vigente). Los resultados se guardan con una firma
(zona, modo, origen, destino y repeticiones) y solo se muestran si coincide
con los parámetros actuales: cambiar las repeticiones descarta la tabla
anterior en lugar de mostrarla como si correspondiera a la nueva medición.

Las conclusiones usan `metrics.best_by()` con tolerancia, de modo que los
empates se informan como empates («Dijkstra y A\*»), y se aclara que una sola
consulta no alcanza para afirmar que un algoritmo sea superior en general. La
tabla se exporta a CSV con separador `;`, coma decimal y codificación
`utf-8-sig`, para que Excel en español la abra sin ajustes.

### 13.6 Criterios de interfaz

Los ajustes toman como referencia Kendall, K. E., & Kendall, J. E. (2014),
*Análisis y diseño de sistemas* (9.ª ed.), Pearson Educación, capítulos 11
(salidas), 12 (entradas) y 14 (interacción humano-computadora).

- **Retroalimentación.** El panel dice qué hará el próximo clic y qué falta
  para continuar. Los avisos de la simulación informan qué pasó, qué
  consecuencia tuvo y qué decidió el agente, con las distancias reales.
- **Prevención de errores.** Toda acción que descarta trabajo pide
  confirmación. Los botones destructivos tienen contorno rojo y el color
  principal es azul (`.streamlit/config.toml`), así el rojo queda reservado
  para errores y borrado.
- **Jerarquía de las salidas.** Primero el estado y los indicadores
  principales, después el detalle operativo y por último lo técnico, en
  desplegables.
- **Comparaciones honestas.** La diferencia contra el plan solo se calcula si
  el recorrido cumplió el mismo objetivo; una distancia menor por entregas sin
  hacer no se presenta como mejora.
- **Consistencia.** `views/shared.py` centraliza el formato numérico en español
  (coma decimal, punto de miles), los mensajes con icono y los estilos.
- **Adaptabilidad.** En pantallas angostas los textos se parten en líneas, las
  métricas se apilan y se reducen los márgenes. Se revisó a 1920, 1440, 1366 y
  1024 px de ancho. El encuadre automático del mapa supone un ancho fijo
  (`ANCHO_ENCUADRE_PX`), por lo que a 1024 px el recorrido puede quedar
  parcialmente fuera de la vista hasta alejar el zoom.
