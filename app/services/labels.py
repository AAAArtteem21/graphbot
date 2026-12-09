"""Подписи и тексты, которые зависят от домена. Берутся из app/domains/<домен>/labels.py;
если файла или записи нет, подставляется имя типа связи."""
from app.services.plugins import domain_module


def _table(domain: str, name: str) -> dict:
    mod = domain_module(domain, "labels")
    return getattr(mod, name, {}) if mod else {}


def relation_label(domain: str, type_: str, lang: str = "ru") -> str:
    entry = _table(domain, "RELATION_LABELS").get(type_) or {}
    return entry.get(lang) or type_.replace("_", " ")


def relation_heading(domain: str, type_: str, incoming: bool, lang: str) -> str:
    entry = _table(domain, "RELATION_HEADINGS").get((type_, incoming)) or {}
    if entry.get(lang):
        return entry[lang]
    name = type_.replace("_", " ")
    return f"← {name}" if incoming else name


def example_query(domain: str) -> str:
    mod = domain_module(domain, "labels")
    return getattr(mod, "EXAMPLE_QUERY", "") if mod else ""


def about(domain: str, lang: str) -> str:
    return _table(domain, "ABOUT").get(lang, "")

def domain_title(domain: str, lang: str = "ru") -> str:
    return _table(domain, "TITLE").get(lang) or domain
