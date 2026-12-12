"""Application factory."""
import logging
from collections.abc import Callable
from datetime import datetime, timezone

from fastapi import FastAPI

from sentra_ai.api.auth import install_auth
from sentra_ai.api.errors import install_error_handlers
from sentra_ai.api.limits import RequestLimits
from sentra_ai.api.routes import router
from sentra_ai.config import Settings
from sentra_ai.dispatch.policy import load_policy
from sentra_ai.nlp.classifier import Classifier, ModelUnavailable, load_classifier


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


logger = logging.getLogger("uvicorn.error")


def _load_model(settings: Settings) -> Classifier | None:
    if settings.mode == "rules":
        logger.info("Rules mode: selected by configuration.")
        return None
    try:
        classifier = load_classifier(
            settings.model_dir, settings.data_dir, settings.activation_path)
    except ModelUnavailable as reason:
        logger.warning("Rules mode: %s.", reason)
        return None
    logger.info("ML mode: %s.", classifier.model_version)
    return classifier


def create_app(
    settings: Settings,
    clock: Callable[[], datetime] = _utc_now,
    classifier: Classifier | None = None,
) -> FastAPI:
    """`classifier` replaces loading from disk (used by tests)."""
    # The interactive docs load assets from a CDN, so they are disabled.
    # shared/api/ai.openapi.yaml is the API description.
    app = FastAPI(title="SENTRA AI", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.policy = load_policy(settings.policy_path)
    app.state.clock = clock
    app.state.classifier = classifier or _load_model(settings)
    install_error_handlers(app)
    app.add_middleware(RequestLimits, settings=settings)
    install_auth(app, settings.token)
    app.include_router(router)
    return app
