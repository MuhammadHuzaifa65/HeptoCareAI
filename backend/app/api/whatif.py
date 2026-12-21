"""
What-If analysis API router.
POST / — fetch baseline record, apply modified inputs, compare predictions.
"""

import logging
from fastapi import APIRouter, HTTPException, Depends

from app.schemas.screening import WhatIfRequest, WhatIfResult, ScreeningResult
from app.ml.predictor import predict
from app.services.screening_service import get_record_by_id

from app.api.access import get_current_user_id, require_subscription

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/", response_model=WhatIfResult, dependencies=[Depends(require_subscription)])
async def what_if_analysis(
    body: WhatIfRequest,
    user_id: str = Depends(get_current_user_id),
):
    # Fetch baseline record (with owner check)
    baseline_record = get_record_by_id(
        record_id=body.baseline_record_id,
        user_id=user_id,
    )
    if baseline_record is None:
        raise HTTPException(status_code=404, detail="Baseline screening record not found")

    # Reconstruct baseline ScreeningResult from stored data
    baseline_result_data = baseline_record.get("result", {})
    baseline_result = ScreeningResult(**baseline_result_data)
    baseline_result.record_id = baseline_record["id"]

    # Run prediction on modified inputs
    try:
        scenario_result = predict(body.modified_inputs)
    except Exception as e:
        logger.error(f"What-if prediction failed: {e}")
        raise HTTPException(status_code=500, detail="Prediction failed")

    # Determine which fields changed
    baseline_input = baseline_record.get("input_data", {})
    modified_input = {}
    for k, v in body.modified_inputs.model_dump().items():
        if hasattr(v, "value"):
            modified_input[k] = v.value
        else:
            modified_input[k] = v

    changed_fields = [
        k for k in modified_input
        if str(modified_input.get(k)) != str(baseline_input.get(k))
    ]

    return WhatIfResult(
        baseline=baseline_result,
        scenario=scenario_result,
        changed_fields=changed_fields,
    )
