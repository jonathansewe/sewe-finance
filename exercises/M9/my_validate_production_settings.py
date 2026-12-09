"""Your version of validate_production_settings. See README.md for the rules."""

from typing import Any

from app.config import DEV_DATA_ENCRYPTION_KEY, DEV_JWT_SECRET  # noqa: F401  (you'll need these)


def validate_production_settings(settings: Any) -> list[str]:
    raise NotImplementedError("Write me! See exercises/M9/README.md")
