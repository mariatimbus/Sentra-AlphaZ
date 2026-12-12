"""Run the service: python -m sentra_ai"""
import sys

import uvicorn

from sentra_ai.api.app import create_app
from sentra_ai.config import ConfigError, Settings


def main() -> None:
    try:
        settings = Settings.from_env()
        app = create_app(settings)
    except ConfigError as error:
        sys.exit(f"Configuration error: {error}")
    uvicorn.run(app, host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
