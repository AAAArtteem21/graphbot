from math import log1p

from app.services.schemas import NodeOut


def node_score(node: NodeOut) -> float:
    """Статьи ранжируются по цитированиям. Темы это хабы, их степень весит меньше."""
    if node.type == "paper":
        cited = node.properties.get("citied_by_count") or 0
        return log1p(cited) + 0.25 * log1p(node.degree)
    if node.type == "topic":
        return 0.3 * log1p(node.degree)
    return log1p(node.degree)