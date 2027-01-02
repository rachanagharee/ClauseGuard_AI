"""Pydantic response schemas for risk analysis API results."""

from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, field_validator, model_validator


class RiskFindingResponse(BaseModel):
    """One risk finding returned by the API."""

    # Pydantic v2 reads fields directly from SQLAlchemy model attributes.
    model_config = ConfigDict(from_attributes=True)

    id: int
    contract_id: int
    clause_id: Optional[int]
    risk_category: str
    severity: str
    risk_title: str
    risk_description: str
    evidence: Optional[str]
    reason: str
    suggested_action: Optional[str]
    confidence: Optional[float]
    status: str
    created_at: datetime


class RiskAnalysisResponse(BaseModel):
    """Summary and findings returned after analyzing a contract."""

    contract_id: int
    total_risks: int
    findings: list[RiskFindingResponse]


class RiskListResponse(BaseModel):
    """Summary and saved findings returned when listing contract risks."""

    contract_id: int
    total_risks: int
    findings: list[RiskFindingResponse]


class RiskUpdateRequest(BaseModel):
    """Fields users may update on a saved risk finding."""

    model_config = ConfigDict(extra="forbid")

    status: Optional[Literal["Open", "Accepted", "Resolved"]] = None
    suggested_action: Optional[str] = None

    @model_validator(mode="after")
    def validate_update_fields(self) -> "RiskUpdateRequest":
        """Require at least one editable field and reject null status."""
        if not self.model_fields_set:
            raise ValueError("At least one update field must be provided.")
        if "status" in self.model_fields_set and self.status is None:
            raise ValueError("Status cannot be null.")
        return self


class RiskFindingHistoryResponse(BaseModel):
    """One saved audit entry for a risk finding."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    risk_id: int
    previous_status: str
    new_status: str
    previous_suggested_action: Optional[str]
    new_suggested_action: Optional[str]
    actor_id: str
    changed_at: datetime

    @field_validator("changed_at")
    @classmethod
    def normalize_changed_at_to_utc(cls, value: datetime) -> datetime:
        """Restore UTC tzinfo lost by SQLite's timezone-naive datetime storage."""
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class RiskHistoryResponse(BaseModel):
    """Chronological audit history for one risk finding."""

    risk_id: int
    total_changes: int
    history: list[RiskFindingHistoryResponse]
