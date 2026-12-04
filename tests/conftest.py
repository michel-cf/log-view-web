import pytest


@pytest.fixture(autouse=True)
def isolated_settings_database(tmp_path, monkeypatch):
    monkeypatch.setenv("LOG_VIEW_WEB_DATABASE", str(tmp_path / "settings.sqlite3"))
