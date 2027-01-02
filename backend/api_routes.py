"""API routes for contract risk analysis."""

from typing import Literal, Optional

from fastapi import APIRouter, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from backend.api_schemas import (
    RiskAnalysisResponse,
    RiskFindingResponse,
    RiskHistoryResponse,
    RiskListResponse,
    RiskUpdateRequest,
)
from backend.risk_detector import analyze_contract_risks
from database.db import SessionLocal
from database.models import Contract, RiskFinding, RiskFindingHistory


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
    actor_id: str = Header(default="anonymous", alias="X-Actor-ID"),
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

        previous_status = finding.status
        previous_suggested_action = finding.suggested_action
        new_status = (
            updates.status if updates.status is not None else previous_status
        )
        new_suggested_action = (
            updates.suggested_action
            if "suggested_action" in updates.model_fields_set
            else previous_suggested_action
        )

        if (
            new_status != previous_status
            or new_suggested_action != previous_suggested_action
        ):
            finding.status = new_status
            finding.suggested_action = new_suggested_action
            session.add(
                RiskFindingHistory(
                    risk_id=finding.id,
                    previous_status=previous_status,
                    new_status=new_status,
                    previous_suggested_action=previous_suggested_action,
                    new_suggested_action=new_suggested_action,
                    actor_id=actor_id,
                )
            )
            try:
                session.commit()
            except SQLAlchemyError:
                session.rollback()
                raise
            session.refresh(finding)

        return RiskFindingResponse.model_validate(finding)
    finally:
        session.close()


@router.get(
    "/api/risks/{risk_id}/history",
    response_model=RiskHistoryResponse,
)
def list_risk_history(risk_id: int) -> RiskHistoryResponse:
    """Return all audit entries for a risk in chronological order."""
    session = SessionLocal()
    try:
        if session.get(RiskFinding, risk_id) is None:
            raise HTTPException(
                status_code=404,
                detail=f"Risk finding with ID {risk_id} does not exist.",
            )

        statement = (
            select(RiskFindingHistory)
            .where(RiskFindingHistory.risk_id == risk_id)
            .order_by(
                RiskFindingHistory.changed_at.asc(),
                RiskFindingHistory.id.asc(),
            )
        )
        history = session.scalars(statement).all()
        return RiskHistoryResponse(
            risk_id=risk_id,
            total_changes=len(history),
            history=history,
        )
    finally:
        session.close()
