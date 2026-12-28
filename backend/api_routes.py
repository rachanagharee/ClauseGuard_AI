"""API routes for contract risk analysis."""

from fastapi import APIRouter, HTTPException

from backend.api_schemas import RiskAnalysisResponse
from backend.risk_detector import analyze_contract_risks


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
