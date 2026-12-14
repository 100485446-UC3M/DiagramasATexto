"""API del módulo, con el mismo contrato que usa la plataforma.

Arrancar:  uvicorn api:app --reload --port 8001
Probar:    http://localhost:8001/docs
"""
from fastapi import FastAPI
from pydantic import BaseModel

from diagrama_a_texto import describe_diagram

app = FastAPI(title="Diagramas a lenguaje natural")


class Page(BaseModel):
    nodes: list[dict] = []
    edges: list[dict] = []


class Graph(BaseModel):
    pages: list[Page]


class DiagramToTextRequest(BaseModel):
    jobId: str
    graph: Graph


@app.post("/api/pipelines/diagram-to-text")
def diagram_to_text(request: DiagramToTextRequest) -> dict:
    return describe_diagram(request.graph.model_dump())
