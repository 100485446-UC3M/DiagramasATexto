# Diagramas a lenguaje natural

Módulo que recibe un diagrama y devuelve una descripción en lenguaje natural.

Es lo que ya funciona en la plataforma (herramienta *Visio to Text*), sacado como módulo Python independiente y simplificado para que puedas partir de él. Con los ejemplos incluidos da el mismo análisis que el código de la plataforma.

## Ficheros

| Fichero | Qué es |
| --- | --- |
| `diagrama_a_texto.py` | Toda la lógica. La función principal es `describe_diagram(grafo)`. |
| `api.py` | API FastAPI con el endpoint al que llama la plataforma. |
| `test_diagrama_a_texto.py` | Pruebas (pytest). |
| `ejemplos/flujo_validacion.json` | Diagrama de flujo pequeño (el ejemplo de la web). |
| `ejemplos/flujo_validacion_referencia.txt` | Descripción que muestra la web para ese flujo. Sirve de modelo de descripción de referencia. |
| `ejemplos/compra_vivienda.json` | Un fichero Visio real (plantilla de Microsoft) tal y como lo convierte la plataforma. |
| `ejemplos/clases_pedidos.json` y `.puml` | El mismo diagrama de clases en el formato del módulo y en PlantUML. |
| `.env.example` | Configuración del LLM. |

## Puesta en marcha

Necesitas Python 3.10 o superior.

```bash
python -m venv .venv
source .venv/bin/activate          # en Windows: .venv\Scripts\activate
pip install -r requirements.txt

pytest                                               # pruebas
python diagrama_a_texto.py ejemplos/flujo_validacion.json   # un ejemplo por consola
uvicorn api:app --reload --port 8001                 # la API; pruébala en http://localhost:8001/docs
```

Sin clave de LLM todo funciona, pero solo devuelve el análisis del diagrama. Para obtener la descripción, copia `.env.example` como `.env` y pon una clave de [OpenRouter](https://openrouter.ai/keys). Los modelos acabados en `:free` no tienen coste, pero sin crédito OpenRouter permite unas 50 peticiones al día. Para usar otro proveedor, cambia en `llm_description()` la dirección (`base_url`), la clave y el modelo.

## Cómo funciona

1. **Entrada.** Un grafo con nodos y aristas. En la plataforma, el backend convierte el fichero Visio (`.vsdx`) en este grafo y lo envía al endpoint. Tú no necesitas esa parte.
2. **`analyse()`.** Detecta el tipo de diagrama comparando los tipos de nodo con `DIAGRAM_SIGNATURES`. Según el tipo, extrae:
   - diagrama de flujo: puntos de inicio, puntos finales y todas las rutas;
   - clases, casos de uso, componentes, entidad-relación: las relaciones (`A implements B`, `A is composed of B`…);
   - secuencia y estados: los nodos y las relaciones.
3. **`llm_description()`.** Envía ese análisis al LLM, con unas instrucciones distintas para cada tipo de diagrama (`SYSTEM_PROMPTS`).
4. **`describe_diagram()`.** Junta las dos cosas en la respuesta.

## Formato de entrada

Es lo que envía la plataforma (`ejemplos/clases_pedidos.json`, recortado):

```json
{
  "jobId": "ejemplo-clases",
  "graph": {
    "pages": [{
      "nodes": [
        {"id": "Order", "label": "Order", "type": "class"},
        {"id": "OrderLine", "label": "OrderLine", "type": "class"}
      ],
      "edges": [
        {"source": "Order", "target": "OrderLine", "type": "composition", "label": null}
      ]
    }]
  }
}
```

- **Nodo:** `id`, `label` (el texto que se ve) y `type`. Puede llevar `properties` (posición, tamaño…), pero el análisis no las usa.
- **Arista:** `source` y `target` (ids de nodo), `label` y, opcionalmente, `type`: `generalization`, `realization`, `composition`, `aggregation`, `association`, `dependency`, `extend`, `include`, `transition` o `message`.
- **Tipos de nodo que se reconocen:** ver `DIAGRAM_SIGNATURES` en `diagrama_a_texto.py` (`class`, `interface`, `lifeline`, `actor`, `state`, `process`, `decision`…).

## Formato de salida

```json
{
  "success": true,
  "artifact_type": "diagram-text",
  "content_json": "{\"diagram_type\": \"class\", \"analysis\": {...}}",
  "content_text": "The model describes an ordering system...",
  "logs": ["Graph loaded: 7 nodes, 6 edges", "..."]
}
```

- `content_text`: la descripción en lenguaje natural.
- `content_json`: el análisis. Ojo: es un texto con JSON dentro, no un objeto.
- `success: false` solo si el grafo no se puede analizar. Si falla el LLM, la respuesta sigue siendo `success: true` y lleva el análisis.

Hoy la plataforma llama a `POST /api/pipelines/diagram-to-text` con esa entrada y espera esa salida. Si mantienes este endpoint, la integración será directa.

## Limitaciones actuales

- Solo se analiza la primera página del diagrama.
- Desde Visio todo acaba siendo un diagrama de flujo. El backend deduce el tipo de cada forma buscando palabras en su texto, y solo distingue `start`, `end`, `decision`, `process` y `shape`. Además se equivoca: «lender» contiene «end» y se marca como final.
- En los diagramas de flujo, las etiquetas de las aristas (Yes/No) no llegan al LLM: las rutas solo llevan el texto de los nodos.
- En `compra_vivienda.json`, el título del diagrama y los conectores de página («A») aparecen como pasos sueltos.
- En los diagramas de clases no hay atributos, métodos ni multiplicidades: solo clases y relaciones.
- En los diagramas de secuencia no se guarda el orden de los mensajes.
- La descripción del LLM es texto libre. No hay salida estructurada ni evaluación.

## Por dónde empezar

1. Un lector que convierta PlantUML en este grafo. Por ejemplo, de `ejemplos/clases_pedidos.puml` a `ejemplos/clases_pedidos.json`. Así el resto del módulo te sirve tal cual desde el primer día.
2. Ampliar el grafo y `analyse()` con lo que hoy se pierde: atributos, métodos y multiplicidades en clases, y el orden de los mensajes en secuencia.
3. Pedir al LLM una salida estructurada y validarla con Pydantic.
4. Comparar las descripciones generadas con descripciones de referencia como `flujo_validacion_referencia.txt`.
