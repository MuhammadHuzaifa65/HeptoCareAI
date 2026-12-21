"""Build a portable Colab notebook from the imaging source in this checkout."""
import base64
import io
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
cells = []


def cell(source, markdown=False):
    item = {"cell_type": "markdown" if markdown else "code", "metadata": {},
            "source": source.strip().splitlines(keepends=True)}
    if not markdown:
        item.update(outputs=[], execution_count=None)
    cells.append(item)


files = [ROOT / name for name in ("colab_batch.py", "scripts/download_models.py", "app/__init__.py")]
files.extend(p for p in sorted((ROOT / "app/ml").rglob("*.py"))
             if p.name not in {"predictor.py", "remote_ct.py", "file_classifier.py"})
buffer = io.BytesIO()
with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
    for path in files:
        archive.writestr(path.relative_to(ROOT).as_posix(), path.read_bytes())
payload = base64.b64encode(buffer.getvalue()).decode("ascii")

cell("""
# HepatoCare AI · 3D research scans
Use only de-identified research data approved for Google Drive and Colab. Results include
filenames and may include overlays. Keep the folder private. This is not a diagnostic tool.

1. Choose **Runtime → Change runtime type** and select a GPU or TPU. Match the selection below.
2. Place one type of scan in the selected My Drive folder. Use .nii or .nii.gz and include
T1 or T2 in MRI filenames.
3. Run all cells and approve Drive access. The first run installs dependencies and verifies weights.

Results go to **results / task** inside the input folder. If disconnected, reconnect with
an available accelerator and rerun all cells. The interrupted scan starts over.
TPU support is experimental. Use GPU if a model operation fails on XLA.
""", True)

cell("""
#@title Select a batch
accelerator = "gpu" #@param ["gpu", "tpu"]
task = "liver_tumors" #@param ["liver_tumors", "liver_segmentation", "mri_liver_segmentation"]
folder = "HepatoCare/CT" #@param {type:"string"}
# liver_tumors = CT lesions, liver_segmentation = CT anatomy, mri_liver_segmentation = MRI anatomy
""")

cell("""
#@title Unpack the bundled HepatoCare imaging source
import base64, io, zipfile
from pathlib import Path
work = Path("/content/hepatocare")
with zipfile.ZipFile(io.BytesIO(base64.b64decode("PAYLOAD"))) as source:
    source.extractall(work)
""".replace("PAYLOAD", payload))

cell("""
#@title Prepare the accelerator
import os, subprocess, sys
python = sys.executable
env = os.environ.copy()
def install(*packages):
    subprocess.run([python, "-m", "pip", "install", "-q", *packages], check=True)

if accelerator == "tpu":
    # Isolate the matched PyTorch/XLA wheels from Colab's preinstalled CUDA libraries.
    install("virtualenv")
    subprocess.run([sys.executable, "-m", "virtualenv", "/content/xla-env"], check=True)
    python = "/content/xla-env/bin/python"
    env["PJRT_DEVICE"] = "TPU"
    install("torch==2.8.0", "--index-url", "https://download.pytorch.org/whl/cpu")
    install("torch_xla[tpu]==2.8.0", "monai==1.5.1")
else:
    install("monai>=1.5", "--no-deps")

install("numpy", "scipy", "pillow", "pydicom>=3", "nibabel", "SimpleITK", "safetensors",
        "dynamic-network-architectures>=0.3.1", "huggingface-hub", "einops")
""")

cell("""
#@title Run the batch and save each result
from google.colab import drive
drive.mount("/content/drive")
input_dir = Path("/content/drive/MyDrive") / folder
subprocess.run([python, "-u", "colab_batch.py", str(input_dir), task, accelerator],
               cwd=work, env=env, check=True)
print("Results saved in", input_dir / "results" / task)
""")

output = ROOT.parent / "dist/HepatoCare.ipynb"
output.parent.mkdir(exist_ok=True)
output.write_text(json.dumps({
    "cells": cells, "nbformat": 4, "nbformat_minor": 0,
    "metadata": {"accelerator": "GPU", "kernelspec": {"name": "python3", "display_name": "Python 3"}},
}, indent=1), encoding="utf-8")
print(output)
