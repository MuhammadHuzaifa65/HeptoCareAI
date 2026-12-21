import io
import pytest
from PIL import Image
import pydicom
from pydicom.dataset import Dataset, FileMetaDataset

from app.validators.file_validator import (
    validate_medical_file,
    ValidationStatus,
)


def create_test_image(format: str, width: int = 200, height: int = 200) -> bytes:
    """Helper to generate a test image in memory."""
    img = Image.new("RGB", (width, height), color=(73, 109, 137))
    buf = io.BytesIO()
    img.save(buf, format=format)
    return buf.getvalue()


def create_test_dicom(modality: str = "CT", with_pixels: bool = True) -> bytes:
    """Helper to generate a minimal valid DICOM file in memory."""
    import numpy as np
    from pydicom.dataset import FileDataset, FileMetaDataset
    file_meta = FileMetaDataset()
    file_meta.MediaStorageSOPClassUID = "1.2.840.10008.5.1.4.1.1.2"
    file_meta.MediaStorageSOPInstanceUID = "1.2.3"
    file_meta.TransferSyntaxUID = pydicom.uid.ExplicitVRLittleEndian

    buf = io.BytesIO()
    ds = FileDataset(buf, {}, file_meta=file_meta, preamble=b"\x00" * 128)
    ds.Modality = modality
    ds.PatientName = "Test^Patient"
    ds.Rows = 64
    ds.Columns = 64
    ds.BitsAllocated = 16
    ds.BitsStored = 16
    ds.HighBit = 15
    ds.PixelRepresentation = 1
    ds.SamplesPerPixel = 1
    ds.PhotometricInterpretation = "MONOCHROME2"
    if with_pixels:
        arr = np.full((64, 64), -100, dtype=np.int16)
        ds.PixelData = arr.tobytes()

    pydicom.dcmwrite(buf, ds, enforce_file_format=True)
    return buf.getvalue()


def test_unsupported_extension_rejection():
    """Layer 1: Unsupported extensions must be rejected immediately."""
    result = validate_medical_file(b"MZ\x90\x00executable content", "malware.exe")
    assert result.status == ValidationStatus.unsupported
    assert "not supported" in result.message.lower()


def test_empty_file_rejection():
    """Empty files must be rejected as invalid."""
    result = validate_medical_file(b"", "report.pdf")
    assert result.status == ValidationStatus.invalid
    assert "empty" in result.message.lower()


def test_fake_pdf_rejection():
    """Text file renamed to .pdf must be rejected on magic byte failure."""
    fake_data = b"Hello, this is just plain text content renamed to PDF."
    result = validate_medical_file(fake_data, "fake_report.pdf")
    assert result.status == ValidationStatus.invalid
    assert "signature" in result.message.lower()


def test_valid_png_image():
    """Layer 2-4: Valid PNG image with standard dimensions passes validation."""
    data = create_test_image("PNG", width=250, height=250)
    result = validate_medical_file(data, "liver_scan.png")
    assert result.status == ValidationStatus.valid
    assert result.detected_type == "image/png"


def test_valid_jpeg_image():
    """Layer 2-4: Valid JPEG image with standard dimensions passes validation."""
    data = create_test_image("JPEG", width=300, height=300)
    result = validate_medical_file(data, "ultrasound.jpg")
    assert result.status == ValidationStatus.valid
    assert result.detected_type == "image/jpeg"


def test_small_personal_photo_flagged():
    """Images with tiny dimensions (<100x100) are flagged as not recognized medical content."""
    data = create_test_image("PNG", width=40, height=40)
    result = validate_medical_file(data, "avatar.png")
    assert result.status == ValidationStatus.not_recognized
    assert "dimensions too small" in result.message.lower()


def test_corrupted_image_rejection():
    """Corrupted image header must be flagged as invalid."""
    corrupted_data = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x0Dcorrupted_bytes_here"
    result = validate_medical_file(corrupted_data, "broken.png")
    assert result.status == ValidationStatus.invalid
    assert "corrupted" in result.message.lower()


def test_valid_dicom():
    """DICOM with modality tag and PixelData must be validated as Valid Medical File without leaking PHI."""
    data = create_test_dicom(modality="CT", with_pixels=True)
    result = validate_medical_file(data, "scan.dcm")
    assert result.status == ValidationStatus.valid
    assert "CT" in result.message
    assert "Test^Patient" not in result.message


def test_dicom_without_pixels_rejected():
    """DICOM metadata without PixelData must not be accepted as image evidence."""
    data = create_test_dicom(modality="CT", with_pixels=False)
    result = validate_medical_file(data, "metadata_only.dcm")
    assert result.status == ValidationStatus.not_recognized


def test_non_liver_colorful_photo_rejected():
    """Colorful non-medical photos must be rejected as not liver-related."""
    import numpy as np
    rng = np.random.default_rng(42)
    # High color spread (red/green/blue stripes/noise) simulating a non-medical photo
    arr = np.zeros((200, 200, 3), dtype=np.uint8)
    arr[:100, :, 0] = 240  # bright red top
    arr[100:, :, 1] = 220  # bright green bottom
    arr[:, 100:, 2] = 200  # bright blue right
    arr += rng.integers(0, 20, size=arr.shape, dtype=np.uint8)
    img = Image.fromarray(arr, mode="RGB")
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    result = validate_medical_file(buf.getvalue(), "photo.png")
    assert result.status == ValidationStatus.not_recognized
    assert "liver-related medical scan" in result.message.lower()


def test_non_liver_filename_rejected():
    """Images with unrelated organ/personal filenames (e.g. brain_mri.png, selfie.jpg) must be rejected."""
    data = create_test_image("PNG", width=250, height=250)
    result = validate_medical_file(data, "brain_mri.png")
    assert result.status == ValidationStatus.not_recognized
    assert "liver-related medical scan" in result.message.lower()
