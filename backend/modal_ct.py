"""Deploy the SwinUNETR research endpoint from the backend directory on Modal."""
from pathlib import Path

import modal
from fastapi import File, HTTPException, UploadFile

BACKEND = Path(__file__).resolve().parent
image = (
    modal.Image.debian_slim(python_version="3.11")
    .pip_install_from_requirements(str(BACKEND / "requirements.txt"))
    .add_local_dir(str(BACKEND / "app"), remote_path="/root/app", copy=True)
    .add_local_file(
        str(BACKEND / "scripts" / "download_models.py"),
        remote_path="/root/scripts/download_models.py",
        copy=True,
    )
    .run_commands("python /root/scripts/download_models.py --models ct_liver_tumor_segmentation")
)
app = modal.App("hepatocare-ct")


@app.function(image=image, gpu="L4", cpu=2, memory=4096, max_containers=1, scaledown_window=15, timeout=90)
@modal.fastapi_endpoint(method="POST", requires_proxy_auth=True)
def analyze_ct(file: UploadFile = File(...)):
    from dataclasses import asdict

    import torch

    from app.ml.inference.image_inference import TASK_TUMOR, analyze_medical_volume

    if not torch.cuda.is_available():
        raise HTTPException(503, "CT GPU is unavailable")
    filename = file.filename or ""
    if filename not in ("scan.nii", "scan.nii.gz"):
        raise HTTPException(415, "Expected one de-identified NIfTI CT scan")
    limit = 200 * 1024 * 1024
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, "CT exceeds the upload limit")
    return asdict(analyze_medical_volume([(filename, data)], requested_task=TASK_TUMOR, declared_modality="CT"))
