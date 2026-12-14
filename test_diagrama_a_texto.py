"""Pruebas. Ejecutar con:  pytest"""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import app
from diagrama_a_texto import analyse, describe_diagram, detect_diagram_type

EJEMPLOS = Path(__file__).parent / "ejemplos"


@pytest.fixture(autouse=True)
def without_llm(monkeypatch):
    # Las pruebas no llaman al LLM aunque haya una clave en .env.
    monkeypatch.setenv("OPENROUTER_API_KEY", "")


def load_request(name):
    return json.loads((EJEMPLOS / name).read_text(encoding="utf-8"))


def load_graph(name):
    return load_request(name)["graph"]


def test_detects_flowchart():
    nodes = [{"id": "1", "type": "process"}, {"id": "2", "type": "decision"}, {"id": "3", "type": "end"}]
    assert detect_diagram_type(nodes)[0] == "flowchart"


def test_detects_class_diagram():
    nodes = [{"id": "1", "type": "class"}, {"id": "2", "type": "interface"}]
    assert detect_diagram_type(nodes)[0] == "class"


def test_unknown_types_default_to_flowchart():
    assert detect_diagram_type([{"id": "1", "type": "zorgon"}]) == ("flowchart", 0.0, {"zorgon": 1})


def test_flowchart_lists_both_branches_of_the_decision():
    page = load_graph("flujo_validacion.json")["pages"][0]
    analysis = analyse(page["nodes"], page["edges"])

    assert analysis["entry_points"] == [{"label": "Start"}]
    assert analysis["exit_points"] == [{"label": "End"}]
    assert analysis["all_paths"] == [
        "Start → Read Input → Validate → Is Valid? → Process Data → Store Result → End",
        "Start → Read Input → Validate → Is Valid? → Show Error → End",
    ]


def test_class_diagram_reads_relationships():
    page = load_graph("clases_pedidos.json")["pages"][0]
    analysis = analyse(page["nodes"], page["edges"])

    assert analysis["diagram_type"] == "class"
    assert {"source_label": "Order", "relation": "is composed of", "target_label": "OrderLine"} in analysis["relationships"]
    assert {"source_label": "CardPayment", "relation": "implements", "target_label": "PaymentMethod"} in analysis["relationships"]


def test_cycles_are_reported_instead_of_looping():
    nodes = [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}, {"id": "s", "label": "S"}]
    edges = [{"source": "s", "target": "a"}, {"source": "a", "target": "b"}, {"source": "b", "target": "a"}]
    assert analyse(nodes, edges)["all_paths"] == ["S → A → B → ⚠ cycle detected"]


def test_without_api_key_returns_the_analysis_only():
    result = describe_diagram(load_graph("compra_vivienda.json"))

    assert result["success"] is True
    assert result["content_text"] == "[LLM unavailable: no API key configured]"
    assert json.loads(result["content_json"])["analysis"]["total_nodes"] == 16


def test_api_endpoint():
    response = TestClient(app).post("/api/pipelines/diagram-to-text", json=load_request("flujo_validacion.json"))

    assert response.status_code == 200
    body = response.json()
    assert body["artifact_type"] == "diagram-text"
    assert json.loads(body["content_json"])["diagram_type"] == "flowchart"


def test_api_rejects_a_request_without_graph():
    response = TestClient(app).post("/api/pipelines/diagram-to-text", json={"jobId": "1"})
    assert response.status_code == 422
