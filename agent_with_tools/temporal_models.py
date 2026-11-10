"""Validated evidence and time contracts; no clients or database work."""

import calendar
import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, model_validator


class EvidenceModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Span(EvidenceModel):
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    quote: str = Field(min_length=1, max_length=16000)

    def validate_text(self, text):
        if (
            self.end <= self.start
            or self.end > len(text)
            or text[self.start : self.end] != self.quote
        ):
            raise ValueError("Evidence span does not match original text and offsets")


class TemporalValue(EvidenceModel):
    lower: datetime | None = None
    upper: datetime | None = None
    precision: Literal["instant", "day", "month", "year", "interval", "unknown"] = (
        "unknown"
    )
    timezone: str = "Asia/Bangkok"
    original: str = ""
    origin: Literal["sidecar", "explicit_text", "inferred", "unknown"] = "unknown"
    evidence: list[Span] = Field(default_factory=list)

    @model_validator(mode="after")
    def bounds(self):
        ZoneInfo(self.timezone)
        if self.precision == "unknown":
            if self.lower is not None or self.upper is not None:
                raise ValueError("Unknown time cannot have bounds")
        else:
            if self.lower is None or self.upper is None:
                raise ValueError("Known time requires both bounds")
            if self.lower.tzinfo is None or self.upper.tzinfo is None:
                raise ValueError("Time bounds require offsets")
            if self.upper < self.lower or (
                self.upper == self.lower and self.precision != "instant"
            ):
                raise ValueError("Reversed or empty temporal interval")
            object.__setattr__(self, "lower", self.lower.astimezone(UTC))
            object.__setattr__(self, "upper", self.upper.astimezone(UTC))
        return self


def parse_time(value, zone="Asia/Bangkok", origin="explicit_text", evidence=()):
    """ISO calendar precision and explicit Thai Buddhist Era dates only.

    Partial periods have exclusive upper bounds. Instants have equal bounds.
    Relative/slash dates intentionally fail rather than acquire false precision.
    """
    tz = ZoneInfo(zone)
    original = value
    value = value.translate(str.maketrans("๐๑๒๓๔๕๖๗๘๙", "0123456789"))
    months = [
        "มกราคม",
        "กุมภาพันธ์",
        "มีนาคม",
        "เมษายน",
        "พฤษภาคม",
        "มิถุนายน",
        "กรกฎาคม",
        "สิงหาคม",
        "กันยายน",
        "ตุลาคม",
        "พฤศจิกายน",
        "ธันวาคม",
    ]
    thai = re.fullmatch(r"(\d{1,2})\s+(\S+)\s+พ\.?ศ\.?\s*(\d{4})", value)
    if thai and thai[2] in months:
        value = f"{int(thai[3]) - 543:04d}-{months.index(thai[2]) + 1:02d}-{int(thai[1]):02d}"
    if re.fullmatch(r"\d{4}(-\d{2}){0,2}", value):
        parts = [int(x) for x in value.split("-")]
        year, month, day = (parts + [1, 1])[:3]
        lower = datetime(year, month, day, tzinfo=tz)
        if len(parts) == 1:
            upper, precision = datetime(year + 1, 1, 1, tzinfo=tz), "year"
        elif len(parts) == 2:
            upper, precision = (
                lower + timedelta(days=calendar.monthrange(year, month)[1]),
                "month",
            )
        else:
            upper, precision = lower + timedelta(days=1), "day"
    else:
        lower = datetime.fromisoformat(value)
        if lower.tzinfo is None:
            raise ValueError("Timestamps require an explicit UTC offset")
        upper, precision = lower, "instant"
    return TemporalValue(
        lower=lower.astimezone(UTC),
        upper=upper.astimezone(UTC),
        precision=precision,
        timezone=zone,
        original=original,
        origin=origin,
        evidence=list(evidence),
    )


def explicit_date_candidates(text):
    """Supported normalization forms for checking extracted dates against quotes."""
    text = text.translate(str.maketrans("๐๑๒๓๔๕๖๗๘๙", "0123456789"))
    candidates = re.findall(
        r"(?<!\d)\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2}))?(?!\d)",
        text,
    )
    month_names = {calendar.month_name[i].lower(): i for i in range(1, 13)}
    for match in re.finditer(
        r"\b(" + "|".join(month_names) + r")\s+(\d{1,2}),?\s+(\d{4})\b",
        text,
        re.IGNORECASE,
    ):
        candidates.append(
            f"{int(match[3]):04d}-{month_names[match[1].lower()]:02d}-{int(match[2]):02d}"
        )
    candidates.extend(re.findall(r"\d{1,2}\s+\S+\s+พ\.?ศ\.?\s*\d{4}", text))
    result = []
    for candidate in candidates:
        try:
            parse_time(candidate)
            result.append(candidate)
        except (ValueError, OverflowError):
            pass
    return result


class Sidecar(EvidenceModel):
    title: str | None = Field(default=None, max_length=500)
    published_time: str | None = Field(default=None, max_length=100)
    updated_time: str | None = Field(default=None, max_length=100)
    timezone: str | None = Field(default=None, max_length=100)
    source_url: str | None = Field(default=None, max_length=2000)
    document_kind: Literal[
        "report", "update", "retrospective", "release_note", "policy", "other"
    ] = "other"
    event_hints: list[Annotated[str, Field(max_length=500)]] = Field(
        default_factory=list, max_length=20
    )


class MentionExtraction(EvidenceModel):
    description: str = Field(min_length=1, max_length=500)
    kind: str = Field(min_length=1, max_length=100)
    location: str = Field(max_length=200)
    subject: str = Field(max_length=200)
    scope: str = Field(
        max_length=200,
        description="Only explicit release version/branch or policy jurisdiction; otherwise empty. Do not use changing observations, counts or dates as scope.",
    )
    incident_date: str = Field(max_length=100)
    observation_date: str = Field(max_length=100)
    evidence_id: int = Field(
        ge=0,
        description="Index of an exact supporting span in evidence_windows; never calculate source offsets.",
    )
    evidence_ids: list[Annotated[int, Field(ge=0)]] = Field(
        default_factory=list,
        max_length=8,
        description="Additional supporting span IDs, e.g. a separate date/header. The primary evidence_id describes the incident.",
    )
    valid_from: str | None = None
    valid_until: str | None = None
    assertion_kind: Literal["observation", "state", "proposed", "unknown"] = "unknown"


class WindowExtraction(EvidenceModel):
    published_time: str | None
    publication_evidence_id: int | None
    mentions: list[MentionExtraction] = Field(max_length=20)


class DocumentExtraction(WindowExtraction):
    """One graph source section, independently of passage retrieval chunks."""

    title: str = Field(min_length=1, max_length=500)
    description: str = Field(min_length=1, max_length=1000)
    topics: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(
        max_length=20
    )
    entities: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(
        max_length=20
    )
    document_kind: Literal[
        "report", "update", "retrospective", "release_note", "policy", "other"
    ]


RELATION_KINDS = {
    "APP_RELATED_SUBJECT",
    "APP_SAME_INCIDENT",
    "APP_ELABORATES",
    "APP_UPDATES",
    "APP_CORRECTS",
    "APP_CONTRADICTS",
    "APP_SUMMARIZES",
}


class DocumentRelation(EvidenceModel):
    kind: Literal[
        "APP_RELATED_SUBJECT",
        "APP_SAME_INCIDENT",
        "APP_ELABORATES",
        "APP_UPDATES",
        "APP_CORRECTS",
        "APP_CONTRADICTS",
    ]
    source: Literal["left", "right"]
    certainty: Literal["accepted", "uncertain"]
    explanation: str = Field(min_length=1, max_length=500)
    left_evidence_id: int = Field(ge=0)
    right_evidence_id: int = Field(ge=0)


class RelationshipExtraction(EvidenceModel):
    relationships: list[DocumentRelation] = Field(max_length=6)


class MatchDecision(EvidenceModel):
    decision: Literal["same_event", "different_event", "uncertain"]
    left_mention_id: str = Field(max_length=100)
    right_mention_id: str = Field(max_length=100)
    explanation: str = Field(max_length=500)
