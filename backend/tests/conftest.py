import pytest


@pytest.fixture(autouse=True)
def local(tmp_path, monkeypatch):
    settings = {
        "APP_ENV": "local", "DATA_MODE": "synthetic", "AUTH_MODE": "local_test",
        "STORAGE_PROVIDER": "local", "REPOSITORY_PROVIDER": "sqlite", "JOB_PROVIDER": "local",
        "LLM_PROVIDER": "mock", "OCR_PROVIDER": "tesseract", "OCRIA_ENABLED": "false",
        "ZIA_FALLBACK_ENABLED": "false",
        "ALLOWED_ORIGINS": "http://localhost:3000",
    }
    for key, value in settings.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "fixture.sqlite"))
