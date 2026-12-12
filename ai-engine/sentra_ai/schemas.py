"""Strict mirrors of the shared v0.1 contracts used by the AI API.

The files in shared/ are authoritative; tests/test_contracts.py checks parity.
UUIDs and timestamps stay strings so that identifiers are echoed unchanged.
"""
import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

_UUID = re.compile(r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}")
_UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?Z")


def _uuid(value: str) -> str:
    if not _UUID.fullmatch(value):
        raise ValueError("expected a UUID")
    return value


def _utc(value: str) -> str:
    if not _UTC.fullmatch(value):
        raise ValueError("expected a UTC timestamp ending in Z")
    datetime.fromisoformat(value)  # rejects impossible dates and times
    return value


def _text(value: str) -> str:
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("text is not valid Unicode") from None
    return value


Uuid = Annotated[str, AfterValidator(_uuid)]
UtcTimestamp = Annotated[str, AfterValidator(_utc)]
Text = Annotated[str, Field(min_length=1), AfterValidator(_text)]

Category = Literal[
    "medical", "security", "fire_safety", "crowd", "infrastructure", "logistics", "other"
]
Priority = Literal["critical", "urgent", "normal", "low"]
IncidentStatus = Literal[
    "reported", "reviewed", "assigned", "acknowledged",
    "in_progress", "escalated", "resolved", "cancelled",
]
StaffStatus = Literal["available", "busy", "offline_unknown", "off_duty"]
Role = Literal[
    "staff", "medical_responder", "security_responder", "fire_safety",
    "logistics", "supervisor", "commander", "administrator",
    "stage_manager", "sound_engineer", "lighting_operator", "screen_operator", "safety_officer", "security_chief",
]
DeliveryState = Literal["queued", "relayed", "delivered", "read", "expired", "failed"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Coordinates(Contract):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class Location(Contract):
    zone_id: Uuid | None
    coordinates: Coordinates | None
    observed_at: UtcTimestamp
    accuracy_m: float | None = Field(ge=0)
    source: Literal["gps", "manual", "unknown"]


class Message(Contract):
    id: Uuid
    event_id: Uuid
    sender_id: Uuid
    channel_id: Uuid | None
    recipient_id: Uuid | None
    body: Text = Field(max_length=2000)
    priority: Priority
    created_at: UtcTimestamp
    expires_at: UtcTimestamp
    delivery_state: DeliveryState

    @model_validator(mode="after")
    def exactly_one_destination(self):
        if (self.channel_id is None) == (self.recipient_id is None):
            raise ValueError("exactly one of channel_id and recipient_id is required")
        return self


class Incident(Contract):
    id: Uuid
    event_id: Uuid
    category: Category
    priority: Priority
    description: Text
    location: Location
    status: IncidentStatus
    reporter_id: Uuid
    assignee_id: Uuid | None
    source_message_id: Uuid | None
    created_at: UtcTimestamp
    updated_at: UtcTimestamp
    version: int = Field(ge=1)


class Staff(Contract):
    id: Uuid
    event_id: Uuid
    display_name: Text
    roles: list[Role]
    qualifications: list[Text]
    status: StaffStatus
    location: Location | None
    version: int = Field(ge=1)


class AnalyzeRequest(Contract):
    message: Message


class DispatchRequest(Contract):
    incident: Incident
    staff: list[Staff]

    @model_validator(mode="after")
    def unique_staff(self):
        ids = [member.id.lower() for member in self.staff]
        if len(ids) != len(set(ids)):
            raise ValueError("staff ids must be unique")
        return self


class AiAnalysis(Contract):
    id: Uuid
    event_id: Uuid
    source_message_id: Uuid
    is_incident: bool
    category: Category | None
    priority_suggestion: Priority | None
    reported_location: str | None
    recommended_department: str | None
    missing_fields: list[Text]
    explanation: Text
    confidence: float | None = Field(ge=0, le=1)
    requires_human_review: Literal[True]
    model_version: Text
    created_at: UtcTimestamp


class Candidate(Contract):
    staff_id: Uuid
    rank: int = Field(ge=1)
    reasons: list[Text]


class Exclusion(Contract):
    staff_id: Uuid
    reasons: list[Text]


class Dispatch(Contract):
    event_id: Uuid
    incident_id: Uuid
    candidates: list[Candidate]
    excluded: list[Exclusion]
    requires_human_review: Literal[True]
    generated_at: UtcTimestamp
