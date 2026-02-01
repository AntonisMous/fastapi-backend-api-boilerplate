# app/core/settings_factory.py
import os
from functools import lru_cache

from app.core.config import DevSettings, ProdSettings, TestSettings


@lru_cache()
def get_settings():
    env = os.getenv("ENVIRONMENT", "dev").lower()

    if env == "prod":
        return ProdSettings()
    elif env == "test":
        return TestSettings()
    else:
        return DevSettings()
