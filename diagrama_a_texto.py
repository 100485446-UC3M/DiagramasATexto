"""Diagrama a lenguaje natural.

Entrada: el grafo de un diagrama, {"pages": [{"nodes": [...], "edges": [...]}]}.
Salida:  un dict con la descripción en texto y el análisis en JSON (ver README.md).

Pasos:
  1. analyse(): análisis determinista del grafo (tipo de diagrama, rutas, relaciones).
  2. llm_description(): un LLM redacta la descripción a partir de ese análisis.
  3. describe_diagram(): junta las dos cosas en la respuesta que espera la plataforma.

Uso desde la línea de comandos:
  python diagrama_a_texto.py ejemplos/flujo_validacion.json
"""
import json
import os
import sys

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()  # lee OPENROUTER_API_KEY y OPENROUTER_MODEL de un fichero .env si existe

# Tipos de nodo que caracterizan cada tipo de diagrama.
DIAGRAM_SIGNATURES = {
    "flowchart": {"process", "decision", "start", "end", "terminator", "connector"},
    "class": {"class", "interface", "abstract", "enum", "datatype"},
    "sequence": {"lifeline", "actor", "message", "fragment", "combined"},
    "usecase": {"actor", "usecase", "system"},
    "state": {"state", "pseudostate", "finalstate", "choice", "fork", "join"},
    "component": {"component", "port", "interface", "connector"},
    "er": {"entity", "attribute", "relationship", "weak_entity"},
}

# Cómo se lee cada tipo de arista.
RELATIONS = {
    "generalization": "inherits from", "realization": "implements",
    "composition": "is composed of", "aggregation": "aggregates",
    "association": "is associated with", "dependency": "depends on",
    "extend": "extends", "include": "includes",
    "transition": "transitions to", "message": "sends message to",
}

# Instrucciones al LLM según el tipo de diagrama.
SYSTEM_PROMPTS = {
    "flowchart": (
        "You are an expert at explaining processes to people who cannot see diagrams. "
        "Describe the process as a senior engineer would explain it: start with one sentence "
        "summarising what the process achieves. Group steps into logical phases. For decisions, "
        "explain the business meaning of each branch. Use causal language. "
        "Never use graph vocabulary: node, edge, entry point. Say: step, stage, the process starts with, finally."
    ),
    "class": (
        "You are an expert at explaining software architecture. Describe the class model as in a code review: "
        "start with the main responsibility, group classes by domain, explain inheritance as "
        "'X specialises Y', composition as 'an X owns several Y'. Never use graph vocabulary."
    ),
    "sequence": (
        "You are an expert at explaining system interactions. Narrate the message exchange in order. "
        "State who the participants are and their roles. Group messages into logical phases. "
        "Never use graph vocabulary."
    ),
    "usecase": (
        "You are an expert at explaining system features. Start with the system's overall purpose. "
        "For each actor, explain their role and actions. Explain <<extend>> as optional behaviour, "
        "<<include>> as a mandatory sub-process. Never use graph vocabulary."
    ),
    "state": (
        "You are an expert at explaining lifecycles. State what object goes through these states. "
        "Describe the initial state and what triggers the first transition. Narrate the main path, "
        "then alternative paths. Never use graph vocabulary."
    ),
    "component": (
        "You are an expert at explaining software component architecture. Start with the system's "
        "overall purpose and main components. For each component, explain its responsibility and what "
        "it exposes or consumes. Describe the dependency flow. Never use graph vocabulary."
    ),
    "default": (
        "You are an expert at explaining technical diagrams to people who cannot see them. "
        "Identify what the diagram represents and its overall purpose. Explain the main elements "
        "and how they relate. Use plain, accessible language."
    ),
}

MAX_PATHS = 100  # rutas como máximo en un diagrama de flujo
MAX_STEPS = 100  # pasos como máximo en cada ruta


# ── 1. Análisis del grafo ─────────────────────────────────────────────────────

def detect_diagram_type(nodes):
    """Devuelve (tipo, confianza, recuento de tipos de nodo). Sin coincidencias: 'flowchart'."""
    type_counts = {}
    for node in nodes:
        t = (node.get("type") or "").lower()
        type_counts[t] = type_counts.get(t, 0) + 1

    best, best_score = "flowchart", 0.0
    for diagram, signature in DIAGRAM_SIGNATURES.items():
        score = len(set(type_counts) & signature) / len(signature)
        if score > best_score:
            best, best_score = diagram, score
    return best, best_score, type_counts


def flowchart_paths(nodes, edges):
    """Todas las rutas desde cada nodo inicial (sin aristas de entrada) hasta un nodo final."""
    labels = {n.get("id"): n.get("label") or "(no label)" for n in nodes}
    children = {}
    for e in edges:
        children.setdefault(e.get("source"), []).append(e.get("target"))
    targets = {e.get("target") for e in edges}
    entries = [n.get("id") for n in nodes if n.get("id") not in targets]

    paths = []

    def walk(node_id, path, visited):
        if len(paths) >= MAX_PATHS:
            return
        if len(path) >= MAX_STEPS:
            paths.append(path + ["[path truncated]"])
            return
        if node_id in visited:
            paths.append(path + ["⚠ cycle detected"])
            return
        path = path + [labels.get(node_id, "(unknown)")]
        next_ids = children.get(node_id, [])
        if not next_ids:  # nodo final
            paths.append(path)
            return
        for child in next_ids:
            walk(child, path, visited | {node_id})

    for entry in entries:
        walk(entry, [], set())
    return [" → ".join(path) for path in paths]


def relationships(nodes, edges):
    """Cada arista como (origen, relación, destino), con la relación en palabras."""
    labels = {n.get("id"): n.get("label") or "(no label)" for n in nodes}
    result = []
    for e in edges:
        raw = (e.get("type") or e.get("label") or "").lower().strip()
        result.append({
            "source_label": labels.get(e.get("source"), ""),
            "relation": RELATIONS.get(raw, raw or "links to"),
            "target_label": labels.get(e.get("target"), ""),
        })
    return result


def analyse(nodes, edges):
    """Resumen estructurado del diagrama; es lo que recibe el LLM."""
    diagram_type, score, type_counts = detect_diagram_type(nodes)
    analysis = {
        "diagram_type": diagram_type,
        "confidence": round(score, 2),
        "node_type_counts": type_counts,
        "total_nodes": len(nodes),
        "total_edges": len(edges),
    }

    if diagram_type == "flowchart":
        sources = {e.get("source") for e in edges}
        targets = {e.get("target") for e in edges}
        analysis["entry_points"] = [{"label": n.get("label") or ""} for n in nodes if n.get("id") not in targets]
        analysis["exit_points"] = [{"label": n.get("label") or ""} for n in nodes if n.get("id") not in sources]
        analysis["all_paths"] = flowchart_paths(nodes, edges)
    elif diagram_type in {"class", "usecase", "component", "er"}:
        analysis["relationships"] = relationships(nodes, edges)
    else:  # sequence, state
        analysis["nodes"] = [{"label": n.get("label") or "", "type": n.get("type") or ""} for n in nodes]
        analysis["relationships"] = relationships(nodes, edges)
    return analysis


# ── 2. Descripción con el LLM ─────────────────────────────────────────────────

def llm_description(analysis):
    """Pide al LLM la descripción. Devuelve None si no hay clave de API configurada."""
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        return None

    # OpenRouter usa la API de OpenAI: para otro proveedor, cambia base_url, la clave y el modelo.
    client = OpenAI(api_key=api_key, base_url="https://openrouter.ai/api/v1")
    response = client.chat.completions.create(
        model=os.getenv("OPENROUTER_MODEL", "google/gemma-4-31b-it:free"),
        temperature=0,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPTS.get(analysis["diagram_type"], SYSTEM_PROMPTS["default"])},
            {"role": "user", "content": (
                "Here is the complete data extracted from the diagram:\n\n"
                f"{json.dumps(analysis, indent=2, ensure_ascii=False)}\n\n"
                "Write a clear, semantic description. Do not mention JSON structure or field names. "
                "Do not list items mechanically. Explain what the diagram means, as you would out loud."
            )},
        ],
    )
    return (response.choices[0].message.content or "").strip()


# ── 3. Función principal ──────────────────────────────────────────────────────

def describe_diagram(graph):
    """Describe la primera página del grafo y devuelve la respuesta que espera la plataforma."""
    page = graph["pages"][0] if graph.get("pages") else {}
    nodes, edges = page.get("nodes", []), page.get("edges", [])

    try:
        analysis = analyse(nodes, edges)
    except (AttributeError, KeyError, TypeError, ValueError):
        return {
            "success": False,
            "artifact_type": "diagram-text",
            "content_json": "{}",
            "content_text": "Graph analysis failed.",
            "logs": ["Invalid diagram graph."],
        }

    # El LLM es opcional: si falla, se devuelve igualmente el análisis.
    try:
        description = llm_description(analysis)
        if description is None:
            description, llm_log = "[LLM unavailable: no API key configured]", "LLM not configured"
        else:
            llm_log = "LLM description generated successfully"
    except Exception as exc:
        description, llm_log = f"[Model description unavailable: {exc}]", f"LLM call failed: {exc}"

    return {
        "success": True,
        "artifact_type": "diagram-text",
        "content_json": json.dumps({"diagram_type": analysis["diagram_type"], "analysis": analysis}),
        "content_text": description,
        "logs": [
            f"Graph loaded: {analysis['total_nodes']} nodes, {analysis['total_edges']} edges",
            f"Diagram type detected: {analysis['diagram_type']} (confidence {analysis['confidence']})",
            llm_log,
        ],
    }


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Uso: python diagrama_a_texto.py <fichero.json>")
    with open(sys.argv[1], encoding="utf-8") as f:
        data = json.load(f)
    result = describe_diagram(data.get("graph", data))  # acepta la petición completa o solo el grafo
    print(json.dumps(json.loads(result["content_json"]), indent=2, ensure_ascii=False))
    print()
    print(result["content_text"])
