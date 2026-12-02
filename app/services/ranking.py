"""Хук ранжирования. Ядро не знает про домены: оно спрашивает плагин домена
(app/domains/<name>/ranking.py::node_score), а если его нет, берёт общий вариант."""
import importlib
from functools import lru_cache
from math import log1p

from app.services.schemas import NodeOut


def default_node_score(node: NodeOut) -> float:
    return log1p(node.degree)


@lru_cache
def _domain_ranker(domain: str):
    if not domain.isidentifier():
        return default_node_score
    module_name = f"app.domains.{domain}.ranking"
    try:
        module = importlib.import_module(module_name)
    except ModuleNotFoundError as e:
        if e.name in {"app.domains", f"app.domains{domain}", module_name}:
            return default_node_score
        raise
    return getattr(module, "node_score", default_node_score)


def node_score(node: NodeOut) -> float:
    return _domain_ranker(node.domain)(node)


def edge_score(confidence: float, a: NodeOut, b: NodeOut) -> float:
    return confidence * (a.score + b.score)
