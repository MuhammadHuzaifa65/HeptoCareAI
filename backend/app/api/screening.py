"""
Screening API router.
POST /predict  — run risk prediction and persist result
GET  /history  — paginated history for authenticated user
GET  /{id}     — fetch single record
"""

import logging
from fastapi import APIRouter, HTTPException, Depends, Query

from app.schemas.screening import ScreeningInput, ScreeningResult, ScreeningRecord
from app.ml.predictor import predict, ModelUnavailableError
from app.ml.model_loader import MODEL_VERSION
from app.services.screening_service import save_prediction, get_history, get_record_by_id
from app.services.upload_service import get_analysis_by_id

from app.api.access import get_current_user_id, require_subscription

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/preview", response_model=ScreeningResult, dependencies=[Depends(require_subscription)])
def preview_risk(body: ScreeningInput, user_id: str = Depends(get_current_user_id)):
    """Clinical-only preview while imaging runs. Never create a history entry."""
    clinical = ScreeningInput.model_validate(body.model_dump(exclude={
        "uploaded_file_name", "file_prediction", "file_confidence", "file_findings",
        "imaging_analysis_id", "imaging_analysis",
    }))
    return predict(clinical)


@router.post("/predict", response_model=ScreeningResult, status_code=200, dependencies=[Depends(require_subscription)])
async def predict_risk(
    body: ScreeningInput,
    user_id: str = Depends(get_current_user_id),
):
    if body.imaging_analysis_id:
        analysis = get_analysis_by_id(body.imaging_analysis_id, user_id)
        if not analysis:
            raise HTTPException(status_code=404, detail="Scan analysis not found")
        body.imaging_analysis = analysis
        body.uploaded_file_name = analysis["uploaded_filename"]
        body.file_prediction = analysis["analysis_status"]
        body.file_findings = analysis.get("explanation")
        body.file_confidence = analysis.get("confidence")
    elif body.imaging_analysis is not None:
        raise HTTPException(status_code=422, detail="A saved scan analysis ID is required")
    elif body.file_prediction != "PDF_VALIDATED":
        body.uploaded_file_name = body.file_prediction = None
        body.file_confidence = body.file_findings = None

    try:
        result = predict(body)
    except ModelUnavailableError:
        # This path should not be reached since predictor falls back to rule-based
        raise HTTPException(status_code=503, detail="Prediction service unavailable")
    except Exception as e:
        logger.error(f"Prediction error: {e}")
        raise HTTPException(status_code=500, detail="Prediction failed")

    # Persist and attach record ID
    record_id = save_prediction(
        user_id=user_id,
        screening_input=body,
        result=result,
        model_version=result.model_version,
    )
    result.record_id = record_id
    return result


@router.get("/history", response_model=list[dict])
async def screening_history(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=50),
    user_id: str = Depends(get_current_user_id),
):
    records = get_history(user_id=user_id, page=page, page_size=page_size)
    return records


@router.get("/{record_id}")
async def get_screening_record(
    record_id: str,
    user_id: str = Depends(get_current_user_id),
):
    record = get_record_by_id(record_id=record_id, user_id=user_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Record not found")
    return record
