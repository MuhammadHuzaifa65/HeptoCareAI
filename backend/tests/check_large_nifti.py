"""Opt-in streaming upload smoke test. Run python -m tests.check_large_nifti from backend."""
import os
import socket
import tempfile
import threading
import time
from pathlib import Path

import httpx
import nibabel as nib
import numpy as np
import uvicorn


def main(directory):
    os.environ["HEPATOCARE_DB_PATH"] = str(directory / "temporary.db")
    os.environ["DATABASE_MODE"] = "sqlite"
    from app.api.access import require_subscription, get_current_user_id
    from app.main import app

    # Local isolated process, no accounts, external services or model inference.
    app.dependency_overrides[get_current_user_id] = lambda: "test"
    app.dependency_overrides[require_subscription] = lambda: None
    file = directory / "synthetic.nii"
    header = nib.Nifti1Header()
    header.set_data_shape((512, 512, 299))
    header.set_data_dtype(np.float32)
    header.set_sform(np.eye(4), code=1)
    header.set_data_offset(1024**2)
    with file.open("wb") as stream:
        header.write_to(stream)
        stream.seek(1024**2)
        plane = np.full((512, 512), -1000, dtype="<f4")
        plane[100:400, 100:400] = 40
        for _ in range(299):
            stream.write(plane.tobytes())
    assert file.stat().st_size == 300 * 1024**2
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    url = f"http://127.0.0.1:{sock.getsockname()[1]}/api/v1/uploads/validate"
    server = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_level="error"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        for _ in range(200):
            if server.started:
                break
            time.sleep(0.05)
        for expected in (200, 413):
            with file.open("rb") as stream:
                response = httpx.post(url, files={"files": (file.name, stream)}, timeout=180, trust_env=False)
            print(file.stat().st_size, response.status_code, response.json())
            assert response.status_code == expected
            if expected == 200:
                assert response.json()["valid"] and response.json()["volume_shape"] == [512, 512, 299]
                with file.open("ab") as stream:
                    stream.write(b"x")
    finally:
        server.should_exit = True
        thread.join(timeout=10)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        main(Path(temp))
