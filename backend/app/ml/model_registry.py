"""
Central Medical Imaging Model Registry for HepatoCare AI.

Maintains an auditable registry of pretrained 3D medical imaging models and
explicitly marks unsupported disease/modality combinations so the system never
fabricates diagnoses or runs unvalidated synthetic classifiers.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Optional

PRETRAINED_DIR = Path(
    os.environ.get(
        "PRETRAINED_MODELS_DIR",
        str(Path(__file__).parent.parent.parent / "model_artifacts" / "pretrained"),
    )
)


@dataclass(frozen=True)
class ModelRegistryEntry:
    model_id: str
    disease_name: str
    task_type: str  # "anatomical_segmentation" | "lesion_segmentation" | "disease_classification"
    supported_modality: str  # "CT" | "MRI" | "CT/MRI"
    architecture: str
    source_url: str
    checkpoint_filename: Optional[str]
    checkpoint_sha256: Optional[str]
    hf_repo_id: Optional[str]
    hf_filename: Optional[str]
    dataset: str
    published_metrics: dict[str, Any]
    license: str
    version: str
    preprocessing_requirements: str
    supported_input_formats: list[str]
    validation_status: str  # "validated_pretrained" | "unsupported_no_checkpoint"
    limitations: str

    @property
    def checkpoint_path(self) -> Optional[Path]:
        if not self.checkpoint_filename:
            return None
        return PRETRAINED_DIR / self.checkpoint_filename

    def is_downloaded(self) -> bool:
        path = self.checkpoint_path
        return bool(path and path.is_file() and path.stat().st_size > 0)

    def verify_checksum(self) -> bool:
        path = self.checkpoint_path
        if not path or not path.is_file():
            return False
        if not self.checkpoint_sha256:
            return False
        digest = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest().lower() == self.checkpoint_sha256.lower()

    def to_public_dict(self, verify_hash: bool = False) -> dict[str, Any]:
        downloaded = self.is_downloaded()
        checksum_ok = self.verify_checksum() if (verify_hash and downloaded) else None
        data = asdict(self)
        data["checkpoint_location"] = str(self.checkpoint_path) if self.checkpoint_path else None
        data["available"] = downloaded and (checksum_ok if checksum_ok is not None else True) and (
            self.validation_status == "validated_pretrained"
        )
        data["checkpoint_downloaded"] = downloaded
        data["checksum_verified"] = checksum_ok
        # Do not expose internal hashes unnecessarily or keep for transparency
        return data


MODEL_REGISTRY: dict[str, ModelRegistryEntry] = {
    "ct_liver_segmentation": ModelRegistryEntry(
        model_id="ct_liver_segmentation",
        disease_name="Whole-Liver Anatomical Segmentation (CT)",
        task_type="anatomical_segmentation",
        supported_modality="CT",
        architecture="MONAI SegResNet (3D, 105 output channels; Label 5 = Liver)",
        source_url="https://huggingface.co/MONAI/wholeBody_ct_segmentation",
        checkpoint_filename="wholeBody_ct_segmentation/model_lowres.pt",
        checkpoint_sha256="c3ab55eb979785fdcb30690872c210bbeee73d79a170c32fdaa1eca117779f90",
        hf_repo_id="MONAI/wholeBody_ct_segmentation",
        hf_filename="models/model_lowres.pt",
        dataset="TotalSegmentator (1,204 clinical CT scans, 104 anatomical structures)",
        published_metrics={
            "mean_dice_all_104_structures": 0.80,
            "source": "MONAI Model Zoo configs/metadata.json",
        },
        license="Apache-2.0",
        version="0.2.7",
        preprocessing_requirements=(
            "CT Hounsfield Units; RAS orientation; 3.0x3.0x3.0 mm isotropic spacing; "
            "nonzero NormalizeIntensityd followed by ScaleIntensityd to [-1.0, 1.0]; "
            "sliding window ROI 96x96x96."
        ),
        supported_input_formats=["DICOM_SERIES", "NIFTI"],
        validation_status="validated_pretrained",
        limitations=(
            "Performs whole-liver anatomical region segmentation only. Does NOT diagnose "
            "fatty liver, cirrhosis, or cancer."
        ),
    ),
    "ct_liver_tumor_segmentation": ModelRegistryEntry(
        model_id="ct_liver_tumor_segmentation",
        disease_name="Liver Tumors / Suspected Hepatic Lesions (CT)",
        task_type="lesion_segmentation",
        supported_modality="CT",
        architecture="MONAI SwinUNETR (3D, feature_size=48, 3 classes: background/liver/tumor)",
        source_url="https://huggingface.co/Wafaamidouni/swinunetr-liver-tumor",
        checkpoint_filename="swinunetr_liver_tumor/swin_best_model_v4.pt",
        checkpoint_sha256="bc92dedd4c4d8b033f82028d23db53db87a8ee5e152bbb3404e92f6dfa945c9b",
        hf_repo_id="Wafaamidouni/swinunetr-liver-tumor",
        hf_filename="swin_best_model_v4.pt",
        dataset="LiTS 2017 / MSD Task03 contrast-enhanced abdominal CT (27 held-out validation cases)",
        published_metrics={
            "liver_dice": 0.916,
            "tumor_aggregated_dice": 0.561,
            "tumor_per_case_dice": "0.503 +/- 0.344",
            "lesion_detection_cases_dice_gt_0": "20 / 27",
        },
        license="MIT",
        version="v4",
        preprocessing_requirements=(
            "Contrast-enhanced CT in Hounsfield Units; spacing (1.5, 1.5, 2.0) mm; "
            "ScaleIntensityRanged [-200, 250] HU -> [0, 1] clipped; CropForegroundd; "
            "sliding window ROI (96, 96, 64), overlap=0.25, gaussian."
        ),
        supported_input_formats=["DICOM_SERIES", "NIFTI"],
        validation_status="validated_pretrained",
        limitations=(
            "Segments suspected hepatic tumor/lesion regions on contrast-enhanced CT only. "
            "Does NOT establish malignancy or cancer diagnosis; absence of segmented lesion "
            "does not certify a healthy liver."
        ),
    ),
    "mri_liver_segmentation": ModelRegistryEntry(
        model_id="mri_liver_segmentation",
        disease_name="Whole-Liver Anatomical Segmentation (T1/T2 MRI)",
        task_type="anatomical_segmentation",
        supported_modality="MRI",
        architecture="nnU-Net v2 3D PlainConvUNet (6 stages, InstanceNorm3d, LeakyReLU, safetensors)",
        source_url="https://huggingface.co/MIC-DKFZ/nnUNet_cirrmri600",
        checkpoint_filename="nnunet_cirrmri600/checkpoint_final.safetensors",
        checkpoint_sha256="810bf7f87cee591fff9c250c8f99588060a85dfe2e9538c77c5ef5601ba46adb",
        hf_repo_id="MIC-DKFZ/nnUNet_cirrmri600",
        hf_filename="Dataset197_LiverCirrMRI/nnUNetTrainer__nnUNetPlans__3d_fullres/fold_all/checkpoint_final.safetensors",
        dataset="CirrMRI600+ (676 clinical T1- and T2-weighted MRI scans: cirrhotic patients and healthy controls)",
        published_metrics={
            "cv_dice_5fold_pooled": 0.9585,
            "source": "MIC-DKFZ/nnUNet_cirrmri600 model_info.json",
        },
        license="CC-BY-4.0",
        version="Dataset197_LiverCirrMRI_3d_fullres_fold_all",
        preprocessing_requirements=(
            "3D T1-weighted or T2-weighted abdominal MRI volume; spacing [2.20, 1.125, 1.125] mm; "
            "per-volume Z-score normalization; sliding window ROI [80, 160, 192]."
        ),
        supported_input_formats=["DICOM_SERIES", "NIFTI"],
        validation_status="validated_pretrained",
        limitations=(
            "Segments the liver parenchyma in T1/T2 MRI (including cirrhotic livers). "
            "It does NOT classify cirrhosis, fibrosis stage, fatty liver, or tumors."
        ),
    ),
    "fatty_liver_classifier": ModelRegistryEntry(
        model_id="fatty_liver_classifier",
        disease_name="Fatty Liver (Hepatic Steatosis)",
        task_type="disease_classification",
        supported_modality="CT/MRI",
        architecture="None (No verified open pretrained checkpoint available)",
        source_url="N/A",
        checkpoint_filename=None,
        checkpoint_sha256=None,
        hf_repo_id=None,
        hf_filename=None,
        dataset="Not available",
        published_metrics={},
        license="N/A",
        version="unavailable",
        preprocessing_requirements="N/A",
        supported_input_formats=[],
        validation_status="unsupported_no_checkpoint",
        limitations=(
            "Unsupported: No verified pretrained CT or MRI fatty liver disease classifier "
            "with documented validation metrics and weights is available. Returns Not Analyzed."
        ),
    ),
    "cirrhosis_classifier": ModelRegistryEntry(
        model_id="cirrhosis_classifier",
        disease_name="Liver Cirrhosis Classification",
        task_type="disease_classification",
        supported_modality="CT/MRI",
        architecture="None (No verified open pretrained classifier checkpoint available)",
        source_url="N/A",
        checkpoint_filename=None,
        checkpoint_sha256=None,
        hf_repo_id=None,
        hf_filename=None,
        dataset="Not available",
        published_metrics={},
        license="N/A",
        version="unavailable",
        preprocessing_requirements="N/A",
        supported_input_formats=[],
        validation_status="unsupported_no_checkpoint",
        limitations=(
            "Unsupported: Cirrhosis classification requires a validated disease-staging model. "
            "MRI segmentation (CirrMRI600+) delineates liver anatomy only and does not classify cirrhosis."
        ),
    ),
    "mri_liver_tumor_model": ModelRegistryEntry(
        model_id="mri_liver_tumor_model",
        disease_name="Liver Tumors / Possible Liver Cancer (MRI)",
        task_type="lesion_segmentation",
        supported_modality="MRI",
        architecture="None (No verified open pretrained MRI liver tumor checkpoint available)",
        source_url="N/A",
        checkpoint_filename=None,
        checkpoint_sha256=None,
        hf_repo_id=None,
        hf_filename=None,
        dataset="Not available",
        published_metrics={},
        license="N/A",
        version="unavailable",
        preprocessing_requirements="N/A",
        supported_input_formats=[],
        validation_status="unsupported_no_checkpoint",
        limitations=(
            "Unsupported: No verified pretrained 3D MRI liver tumor model with published validation "
            "metrics and downloadable weights is configured. Returns Not Analyzed."
        ),
    ),
}


def get_model_entry(model_id: str) -> Optional[ModelRegistryEntry]:
    return MODEL_REGISTRY.get(model_id)


def list_registry_status(verify_hashes: bool = False) -> list[dict[str, Any]]:
    return [entry.to_public_dict(verify_hash=verify_hashes) for entry in MODEL_REGISTRY.values()]
