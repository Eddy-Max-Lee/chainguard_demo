import pytest


@pytest.fixture(autouse=True)
def no_live_configuration(monkeypatch):
    monkeypatch.setattr("sentinel.main.settings", lambda: {})
