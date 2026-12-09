from app.core.config import settings
from app.services.plugins import domain_module


def enabled_domains() -> list[str]:
    names = [d.strip() for d in settings.enabled_domains.split(",") if d.strip()]
    found = [d for d in names if domain_module(d, "labels") is not None]
    return found or [settings.default_domain]


def user_domain(chosen: str | None) -> str:
    domains = enabled_domains()
    if chosen in domains:
        return chosen
    return settings.default_domain if settings.default_domain in domains else domains[0]
