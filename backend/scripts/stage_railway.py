"""Stage only deployable files, using V8 weights on the Railway volume, outside Git."""
import hashlib
import shutil
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[2]
stage = root / "dist/railway-release"
stage.mkdir(parents=True, exist_ok=True)
paths = subprocess.check_output(
    ["git", "ls-files", "frontend", "backend/app", "backend/model_artifacts",
     "backend/scripts/download_models.py", "backend/requirements*.txt", "railway.toml"],
    cwd=root, text=True,
).splitlines()
paths += ["backend/app/ml/inference/accelerator.py", "backend/verify_release.py"]
v8 = Path("backend/model_artifacts/hepatocare_v8")
weights = [v8 / ("hepatocare_" + name) for name in (
    "resnet50.keras", "densenet121.keras", "efficientnetb0.keras", "v8_model.pkl", "v8_metadata.json"
)]
allowed = set(map(Path, paths))
generated = {Path("Dockerfile"), Path("backend/v8.sha256")}
for item in stage.rglob("*"):
    if item.is_file() and item.relative_to(stage) not in allowed | generated:
        raise RuntimeError(f"Unexpected file in staging directory: {item}")
for path in allowed:
    if path.name.startswith(".env") or path.suffix in {".db", ".sqlite", ".dcm", ".nii", ".gz"}:
        raise ValueError(path)
    (stage / path).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(root / path, stage / path)
with (stage / "backend/v8.sha256").open("w", newline="\n") as manifest:
    for path in weights:
        digest = hashlib.sha256((root / path).read_bytes()).hexdigest()
        print(digest, path.relative_to("backend").as_posix(), sep="  ", file=manifest)
docker = (root / "Dockerfile").read_text(encoding="utf-8")
docker = docker.replace("ARG INCLUDE_V8=false", "ENV V8_SKLEARN_PATH=/opt/v8\nARG INCLUDE_V8=true")
(stage / "Dockerfile").write_text(docker, encoding="utf-8", newline="\n")
print(stage)
