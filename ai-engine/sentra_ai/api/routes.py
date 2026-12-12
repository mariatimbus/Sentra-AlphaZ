"""HTTP routes. The service is stateless and only returns proposals."""
import logging

from fastapi import APIRouter, Request

from sentra_ai.api.errors import ApiError
from sentra_ai.dispatch.eligibility import suggest_dispatch
from sentra_ai.nlp.fusion import analyze_with_model
from sentra_ai.nlp.rules import MODEL_VERSION, analyze_message
from sentra_ai.advanced_schemas import (
    CrowdAssessment, CrowdRequest, SimulateRequest, SimulationOutcome, SituationSummary, SummaryRequest,
)
from sentra_ai.schemas import AiAnalysis, AnalyzeRequest, Dispatch, DispatchRequest

router = APIRouter()
logger = logging.getLogger("uvicorn.error")


def _authorize_event(request: Request, event_id: str) -> None:
    allowed = request.app.state.settings.event_ids
    if allowed is not None and event_id.lower() not in allowed:
        raise ApiError(403, "forbidden_event", "This service is not configured for the event.")


def _now(request: Request) -> str:
    return request.app.state.clock().strftime("%Y-%m-%dT%H:%M:%SZ")


@router.get("/health")
async def health(request: Request) -> dict[str, str]:
    classifier = request.app.state.classifier
    if classifier is None:
        return {"status": "ok", "mode": "rules", "model_version": MODEL_VERSION}
    return {"status": "ok", "mode": "ml", "model_version": classifier.model_version}


@router.post("/analyze")
def analyze(payload: AnalyzeRequest, request: Request) -> AiAnalysis:
    _authorize_event(request, payload.message.event_id)
    message, state, now = payload.message, request.app.state, _now(request)
    if state.classifier is None:
        return analyze_message(message, state.policy, now)
    try:
        prediction = state.classifier.predict([message.body])[0]
        return analyze_with_model(
            message, prediction, state.classifier.thresholds, state.policy, now,
            state.classifier.model_version, state.classifier.options)
    except Exception as error:  # the message text is deliberately not logged
        logger.error("Model failed on a request: %s", type(error).__name__)
        result = analyze_message(message, state.policy, now)
        result.explanation += " MODEL_FAILED: this result comes from deterministic rules only."
        return result


@router.post("/dispatch")
def dispatch(payload: DispatchRequest, request: Request) -> Dispatch:
    _authorize_event(request, payload.incident.event_id)
    if len(payload.staff) > request.app.state.settings.max_responders:
        raise ApiError(413, "too_many_responders", "The dispatch responder limit was exceeded.")
    return suggest_dispatch(
        payload.incident, payload.staff, request.app.state.policy, request.app.state.clock()
    )


# The advanced operations (contract 0.3.0) load their engines on first use, so a service that never
# receives these requests keeps the rules-only import footprint.

@router.post("/summary")
def summary(payload: SummaryRequest, request: Request) -> SituationSummary:
    _authorize_event(request, payload.event_id)
    from sentra_ai import advanced
    return advanced.situation_summary(payload, request.app.state.clock())


@router.post("/simulate")
def simulate(payload: SimulateRequest, request: Request) -> SimulationOutcome:
    _authorize_event(request, payload.event_id)
    from sentra_ai import advanced
    return advanced.simulate(payload, request.app.state.clock())


@router.post("/crowd")
def crowd(payload: CrowdRequest, request: Request) -> CrowdAssessment:
    _authorize_event(request, payload.event_id)
    from sentra_ai import advanced
    return advanced.crowd_assessment(payload, request.app.state.clock())
