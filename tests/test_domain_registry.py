from app.core.config import settings
from app.services import domains
from app.services.labels import domain_title


def test_enabled_domains_keeps_only_existing_ones(monkeypatch):
    monkeypatch.setattr(settings, "enabled_domains", "science, history ,nope,")
    assert domains.enabled_domains() == ["science", "history"]


def test_enabled_domains_is_never_empty(monkeypatch):
    monkeypatch.setattr(settings, "enabled_domains", "nope")
    monkeypatch.setattr(settings, "default_domain", "science")
    assert domains.enabled_domains() == ["science"]


def test_user_domain_falls_back_to_default(monkeypatch):
    monkeypatch.setattr(settings, "enabled_domains", "science,history")
    monkeypatch.setattr(settings, "default_domain", "history")
    assert domains.user_domain(None) == "history"
    assert domains.user_domain("science") == "science"
    assert domains.user_domain("deleted_domain") == "history"


def test_user_domain_when_default_is_not_enabled(monkeypatch):
    monkeypatch.setattr(settings, "enabled_domains", "science")
    monkeypatch.setattr(settings, "default_domain", "history")
    assert domains.user_domain(None) == "science"


def test_domain_title():
    assert domain_title("history") == "История"
    assert domain_title("science", "en") == "Science"
    assert domain_title("nope") == "nope"
