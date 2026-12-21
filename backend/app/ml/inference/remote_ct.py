"""Client for a private GPU deployment of the app's CT lesion model."""

import logging
from urllib.parse import urlsplit

import httpx

from app.core.config import settings
from app.ml.model_registry import get_model_entry
from app.schemas.upload import MedicalScanAnalysisResponse

logger = logging.getLogger(__name__)
MAX_REMOTE_RESPONSE = 2 * 1024 * 1024


def gpu_endpoint_configured() -> bool:
    try:
        url = urlsplit(settings.CT_GPU_ENDPOINT)
        port = url.port
    except ValueError:
        return False
    token = settings.CT_GPU_PROXY_TOKEN
    return bool(url.scheme == "https" and url.hostname and not url.username
                and not url.password and not url.fragment and not url.query
                and (port is None or port > 0)
                and token and token.get_secret_value())


def try_gpu_ct(file: tuple[str, bytes]) -> MedicalScanAnalysisResponse | None:
    if not gpu_endpoint_configured():
        return None

    name, content = file
    suffix = ".nii.gz" if name.lower().endswith(".nii.gz") else ".nii"
    token = settings.CT_GPU_PROXY_TOKEN.get_secret_value()
    try:
        timeout = httpx.Timeout(settings.CT_GPU_TIMEOUT_SECONDS, connect=5)
        with httpx.stream(
            "POST", settings.CT_GPU_ENDPOINT,
            headers={"Authorization": f"Bearer {token}"},
            files={"file": ("scan" + suffix, content, "application/octet-stream")},
            timeout=timeout, follow_redirects=False,
        ) as response:
            response.raise_for_status()
            payload = bytearray()
            for chunk in response.iter_bytes():
                payload.extend(chunk)
                if len(payload) > MAX_REMOTE_RESPONSE:
                    raise ValueError("Oversized CT response")
        result = MedicalScanAnalysisResponse.model_validate_json(payload)
        entry = get_model_entry("ct_liver_tumor_segmentation")
        if (
            result.imaging_modality != "CT" or result.scan_format != "NIFTI"
            or result.model_name != "SwinUNETR (LiTS 2017)" or result.model_version != entry.version
            or result.detected_disease_task != entry.disease_name
            or result.analysis_status not in ("ANALYSIS_COMPLETED", "INCONCLUSIVE")
        ):
            raise ValueError("Incompatible CT response")
        if result.analysis_status == "ANALYSIS_COMPLETED":
            volume = result.findings.get("estimated_liver_volume_ml")
            lesions = result.findings.get("suspected_lesion_regions_count")
            if (type(volume) not in (int, float) or not 150 <= volume <= 6000
                    or type(lesions) is not int or lesions < 0):
                raise ValueError("Invalid CT findings")
        return result
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
        logger.info("Hosted CT analysis unavailable (%s). Using the local model.", type(exc).__name__)
        return None
