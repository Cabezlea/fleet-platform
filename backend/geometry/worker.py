"""Private CAD service. This container has no database access or application secrets."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def application(env, respond):
    try:
        size = int(env.get("CONTENT_LENGTH") or 0)
        if (
            env.get("REQUEST_METHOD") != "POST"
            or env.get("PATH_INFO") != "/inspect"
            or not 0 < size <= 100 * 1024**2
        ):
            raise ValueError
        with TemporaryDirectory() as folder:
            part = Path(folder) / "input.step"
            with part.open("wb") as f:
                while size:
                    chunk = env["wsgi.input"].read(min(size, 65536))
                    if not chunk:
                        raise ValueError
                    size -= len(chunk)
                    f.write(chunk)
            raw = subprocess.run(
                [sys.executable, "-m", "backend.geometry.inspect_solids", str(part)],
                timeout=120,
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            report = json.loads(raw.stdout.splitlines()[-1])
            data = json.dumps(report, allow_nan=False).encode()
    except (ValueError, IndexError, subprocess.SubprocessError, OSError):
        respond("422 Unprocessable Entity", [])
        return [b"Invalid or excessively complex drawing"]
    respond("200 OK", [("Content-Type", "application/json")])
    return [data]
