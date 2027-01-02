"""API routes for contract risk analysis."""

from typing import Literal, Optional

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from backend.api_schemas import (
    RiskAnalysisResponse,
    RiskFindingResponse,
    RiskListResponse,
    RiskUpdateRequest,
)
from backend.risk_detector import analyze_contract_risks
from database.db import SessionLocal
from database.models import Contract, RiskFinding


router = APIRouter()


@router.post(
    "/api/contracts/{contract_id}/analyze",
    response_model=RiskAnalysisResponse,
)
def analyze_contract_endpoint(contract_id: int) -> RiskAnalysisResponse:
    """Analyze a contract and return its detected risk findings."""
    try:
        findings = analyze_contract_risks(contract_id)
    except ValueError as error:
        # A missing contract is reported to the API caller as a 404 response.
        raise HTTPException(status_code=404, detail=str(error)) from error

    return RiskAnalysisResponse(
        contract_id=contract_id,
        total_risks=len(findings),
        findings=findings,
    )


@router.get(
    "/api/contracts/{contract_id}/risks",
    response_model=RiskListResponse,
)
def list_contract_risks(
    contract_id: int,
    severity: Optional[Literal["Critical", "High", "Medium", "Low"]] = None,
    status: Optional[Literal["Open", "Accepted", "Resolved"]] = None,
) -> RiskListResponse:
    """Return saved risk findings for a contract, optionally filtered."""
    session = SessionLocal()
    try:
        if session.get(Contract, contract_id) is None:
            raise HTTPException(
                status_code=404,
                detail=f"Contract with ID {contract_id} does not exist.",
            )

        statement = select(RiskFinding).where(
            RiskFinding.contract_id == contract_id
        )
        if severity is not None:
            statement = statement.where(RiskFinding.severity == severity)
        if status is not None:
            statement = statement.where(RiskFinding.status == status)
        statement = statement.order_by(
            RiskFinding.created_at.desc(),
            RiskFinding.id.desc(),
        )
        findings = session.scalars(statement).all()

        return RiskListResponse(
            contract_id=contract_id,
            total_risks=len(findings),
            findings=findings,
        )
    finally:
        session.close()


@router.patch(
    "/api/risks/{risk_id}",
    response_model=RiskFindingResponse,
)
def update_risk(
    risk_id: int,
    updates: RiskUpdateRequest,
) -> RiskFindingResponse:
    """Update a finding's status and/or suggested action."""
    session = SessionLocal()
    try:
        finding = session.get(RiskFinding, risk_id)
        if finding is None:
            raise HTTPException(
                status_code=404,
                detail=f"Risk finding with ID {risk_id} does not exist.",
            )

        if updates.status is not None:
            finding.status = updates.status
        if "suggested_action" in updates.model_fields_set:
            finding.suggested_action = updates.suggested_action

        session.commit()
        session.refresh(finding)
        return RiskFindingResponse.model_validate(finding)
    finally:
        session.close()
