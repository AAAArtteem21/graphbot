from math import log1p

from app.services.schemas import NodeOut


def node_score(node: NodeOut) -> float:
    """Важность по числу языковых версий Википедии. Места это хабы, их вес меньше."""
    base = log1p(node.properties.get("sitelinks") or 0)
    if node.type in ("event", "person"):
        return base + 0.25 * log1p(node.degree)
    if node.type == "group":
        return 0.5 * base + 0.25 * log1p(node.degree)
    return 0.3 * log1p(node.degree)
