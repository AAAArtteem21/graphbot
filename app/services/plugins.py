import importlib
from functools import lru_cache


@lru_cache
def domain_module(domain: str, name: str):
    """app/domains/<domain>/<name>.py или None, если у домена такого модуля нет."""
    if not domain.isidentifier():
        return None
    module_name = f"app.domains.{domain}.{name}"
    try:
        return importlib.import_module(module_name)
    except ModuleNotFoundError as e:
        if e.name and module_name.startswith(e.name):
            return None
        raise
