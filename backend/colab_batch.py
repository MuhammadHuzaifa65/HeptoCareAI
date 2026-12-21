"""Run a finite, resumable NIfTI batch inside an interactive Colab runtime."""

import argparse
import hashlib
import json
import os
from dataclasses import asdict
from pathlib import Path

from app.ml.inference.accelerator import inference_device
from app.ml.inference.image_inference import (
    TASK_CT_LIVER_SEG, TASK_MRI_LIVER_SEG, TASK_TUMOR, analyze_medical_volume,
)
from app.ml.model_registry import get_model_entry
from scripts.download_models import download_and_verify

MODELS = {
    TASK_TUMOR: ("ct_liver_tumor_segmentation", "CT"),
    TASK_CT_LIVER_SEG: ("ct_liver_segmentation", "CT"),
    TASK_MRI_LIVER_SEG: ("mri_liver_segmentation", "MR"),
}


def run_batch(folder: Path, task: str, accelerator: str):
    scans = sorted(p for p in folder.iterdir()
                   if p.is_file() and p.name.lower().endswith((".nii", ".nii.gz")))
    if not scans:
        raise ValueError("Add de-identified NIfTI scans to the selected Drive folder.")
    os.environ["HEPATOCARE_ACCELERATOR"] = accelerator
    device = inference_device()
    print(f"Selected {device} for {len(scans)} scans")
    model_id, modality = MODELS[task]
    entry = get_model_entry(model_id)
    output = folder / "results" / task
    output.mkdir(parents=True, exist_ok=True)
    ready = False
    for index, scan in enumerate(scans, 1):
        data = scan.read_bytes()
        signature = hashlib.sha256(data).hexdigest() + ":" + str(entry.checkpoint_sha256)
        target = output / (scan.name + ".json")
        if target.exists():
            try:
                saved = json.loads(target.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                saved = None
            if (isinstance(saved, dict) and saved.get("signature") == signature
                    and saved.get("analysis_status") in ("ANALYSIS_COMPLETED", "INCONCLUSIVE")):
                print(f"{index}/{len(scans)} already processed")
                continue
        if not ready:
            if download_and_verify([model_id]):
                raise RuntimeError("Model download or checksum verification failed.")
            ready = True
        result = analyze_medical_volume(
            [(scan.name, data)], requested_task=task, declared_modality=modality,
            progress_callback=lambda done, total, stage: print(stage, flush=True)
            if done in (0, total) or done % 10 == 0 else None,
        )
        record = dict(asdict(result), signature=signature, execution_location="colab_" + accelerator)
        temporary = target.with_suffix(".tmp")
        temporary.write_text(json.dumps(record, allow_nan=False), encoding="utf-8")
        temporary.replace(target)
        print(f"{index}/{len(scans)} {result.analysis_status}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("task", choices=MODELS)
    parser.add_argument("accelerator", choices=["gpu", "tpu"])
    run_batch(**vars(parser.parse_args()))
