"""Local, opt-in CT format comparison. Run from backend with python -m tests.check_lits_formats DATASET CASE [--infer dicom|nifti|gzip]."""
import argparse
import gc
import gzip
import io
import time
from pathlib import Path

import nibabel as nib
import numpy as np
import pydicom
from pydicom.uid import CTImageStorage, ExplicitVRLittleEndian, generate_uid

from app.ml.inference.image_inference import analyze_medical_volume
from app.ml.preprocessing.dicom_processor import load_dicom_series
from app.ml.preprocessing.nifti_processor import load_nifti_volume


def series(volume):
    # These two LiTS cases are axis-aligned, 1 mm isotropic, signed 16-bit HU.
    study, group = generate_uid(), generate_uid()
    result = []
    for z in range(volume.shape[2]):
        ds = pydicom.Dataset()
        ds.file_meta = pydicom.dataset.FileMetaDataset()
        ds.file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
        ds.SOPClassUID = CTImageStorage
        ds.SOPInstanceUID = generate_uid()
        ds.StudyInstanceUID, ds.SeriesInstanceUID = study, group
        ds.Modality = "CT"
        ds.Columns, ds.Rows = volume.shape[:2]
        ds.InstanceNumber = z + 1
        ds.ImageOrientationPatient = [1, 0, 0, 0, 1, 0]
        ds.ImagePositionPatient = [1 - ds.Columns, 1 - ds.Rows, z]
        ds.PixelSpacing = [1, 1]
        ds.SliceThickness = 1
        ds.SamplesPerPixel = 1
        ds.PhotometricInterpretation = "MONOCHROME2"
        ds.BitsStored = ds.BitsAllocated = 16
        ds.HighBit = 15
        ds.PixelRepresentation = 1
        ds.RescaleSlope, ds.RescaleIntercept = 1, 0
        ds.PixelData = volume[::-1, ::-1, z].T.astype("<i2").tobytes()
        buf = io.BytesIO()
        pydicom.dcmwrite(buf, ds, enforce_file_format=True)
        result.append((f"{z}.dcm", buf.getvalue()))
    return result[::-1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("case", type=int)
    parser.add_argument("--infer", choices=["dicom", "nifti", "gzip"])
    args = parser.parse_args()
    path = next(args.root.glob(f"volume_pt*/volume-{args.case}.nii"))
    img = nib.load(path)
    reference = nib.load(args.root / "segmentations" / f"segmentation-{args.case}.nii")
    assert img.shape == reference.shape and np.allclose(img.affine, reference.affine)
    assert np.array_equal(img.affine, np.eye(4))
    voxels = np.asanyarray(img.dataobj)
    assert voxels.dtype == np.int16
    print("Case", args.case, img.shape, "reference lesion voxels", np.count_nonzero(np.asanyarray(reference.dataobj) == 2))
    for fmt in ("nifti", "gzip", "dicom"):
        if fmt == "dicom":
            files = series(voxels)
            loaded = load_dicom_series(files)
        else:
            name, raw = path.name, path.read_bytes()
            if fmt == "gzip":
                name, raw = name + ".gz", gzip.compress(raw, compresslevel=1)
            files = [(name, raw)]
            loaded = load_nifti_volume(raw, name)
            del raw
        assert loaded.is_complete_3d and not loaded.errors and not loaded.has_slice_gaps
        assert loaded.modality == "CT" and loaded.spacing_mm == (1, 1, 1)
        assert np.array_equal(loaded.affine, img.affine) and np.array_equal(loaded.volume, voxels)
        print(fmt, "voxel and geometry match")
        if fmt == args.infer:
            selected = files
        del loaded, files
        gc.collect()
    if args.infer:
        start = time.monotonic()

        def progress(i, n, stage):
            if i % 4 == 0 or i == n:
                print(round(time.monotonic() - start), i, n, stage)

        out = analyze_medical_volume(selected, requested_task="auto", progress_callback=progress)
        print(args.infer, round(time.monotonic()-start), out.analysis_status, out.model_name, out.findings)
        print(out.prediction_or_segmentation_result)
        assert out.analysis_status == "ANALYSIS_COMPLETED"


if __name__ == "__main__":
    main()
