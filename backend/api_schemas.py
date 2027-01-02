"""Pydantic response schemas for risk analysis API results."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict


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
