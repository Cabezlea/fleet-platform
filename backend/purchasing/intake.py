import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError


def analyze(upload):
    if upload.size > settings.CAD_MAX_MIB * 1024**2:
        raise ValidationError(f"File exceeds the configured {settings.CAD_MAX_MIB} MiB limit.")
    with TemporaryDirectory() as folder:
        path = Path(folder) / "part.step"
        with path.open("wb") as target:
            for chunk in upload.chunks():
                target.write(chunk)
        name = "fleet-" + uuid4().hex
        if settings.CAD_WORKER == "service":
            from http.client import HTTPConnection, HTTPException
            client = HTTPConnection("cad", 8080, timeout=135)
            try:
                with path.open("rb") as source:
                    client.request("POST", "/inspect", source, {"Content-Length": str(upload.size)})
                    response = client.getresponse()
                    if response.status != 200:
                        raise ValueError
                    report = json.loads(response.read(16 * 1024**2))
                    if "collision" in report:
                        raise ValidationError("Overlapping solids. Check interference before costing.")
                    if not isinstance(report.get("bodies"), list) or not report["bodies"]:
                        raise ValueError
                    return report["bodies"], path.read_bytes()
            except (ValueError, OSError, HTTPException, AttributeError):
                raise ValidationError("CAD worker could not inspect the file. Check closed solids and service availability.")
            finally:
                client.close()
        if settings.CAD_WORKER == "local":
            command = [sys.executable, "-m", "backend.geometry.inspect_solids", str(path)]
        elif settings.CAD_WORKER == "docker":
            command = ["docker", "run", "--rm", "--name", name, "--network=none",
                       "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
                       "--memory=2g", "--cpus=2", "--pids-limit=96", "--user=65534:65534",
                       "--tmpfs=/tmp:rw,noexec,nosuid,size=64m",
                       "-v", f"{path}:/part.step:ro", "fleet-cad:1", "/part.step"]
        else:
            raise ValidationError("Unknown CAD worker configuration.")
        try:
            result = subprocess.run(command, cwd=Path(__file__).resolve().parents[2],
                check=True, timeout=settings.CAD_TIMEOUT, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL)
            report = json.loads(result.stdout.splitlines()[-1])
        except subprocess.TimeoutExpired:
            if settings.CAD_WORKER == "docker":
                subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=15)
            raise ValidationError("CAD processing timed out. Review assembly complexity or worker limits.")
        except (OSError, subprocess.CalledProcessError, ValueError, IndexError):
            raise ValidationError("CAD processing failed. Check the worker and export valid closed solids.")
        if "collision" in report:
            first, second = report["collision"]
            raise ValidationError(f"Bodies {first} and {second} overlap. Review assembly placement before costing.")
        return report["bodies"], path.read_bytes()
