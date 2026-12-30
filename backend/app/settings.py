import os
from pathlib import Path


def validate():
    required = {
        "APP_ENV": "local", "DATA_MODE": "synthetic", "AUTH_MODE": "local_test",
        "STORAGE_PROVIDER": "local", "REPOSITORY_PROVIDER": "sqlite",
        "JOB_PROVIDER": "local", "LLM_PROVIDER": "mock", "OCR_PROVIDER": "tesseract",
        "OCRIA_ENABLED": "false", "ZIA_FALLBACK_ENABLED": "false",
    }
    for key, expected in required.items():
        if os.environ.get(key) != expected:
            raise RuntimeError(f"Unsupported or missing {key}")
    if os.environ.get("ALLOWED_ORIGINS") != "http://localhost:3000":
        raise RuntimeError("Unsupported local browser origin")
    if not Path(os.environ["LOCAL_DB_PATH"]).is_absolute():
        raise RuntimeError("LOCAL_DB_PATH must be absolute")
