# app/core/env_loader.py
import os

from dotenv import load_dotenv


def load_environment():
    """Load the appropriate .env file based on the ENVIRONMENT variable."""
    env = os.getenv("ENVIRONMENT", "dev").lower()

    if env == "prod":
        env_file = ".env.prod"
    elif env == "test":
        env_file = ".env.test"
    else:
        env_file = ".env.dev"

    print(f"Loading environment variables from {env_file}...")  # optional logging
    load_dotenv(dotenv_path=env_file, override=True)
