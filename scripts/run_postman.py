import subprocess
import time
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
NETWORK = "harbor-p2_default"


def docker(*args: str, **kwargs: object) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], cwd=ROOT, check=True, **kwargs)


def run_folder(mode: str) -> None:
    name = f"harbor-check-{uuid4().hex[:12]}"
    docker(
        "compose",
        "run",
        "--no-deps",
        "--detach",
        "--name",
        name,
        "-e",
        f"GATEWAY_MODE={mode}",
        "-e",
        "LOG_TARGET=stdout",
        "app",
    )
    try:
        probe = "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=2)"
        for _ in range(30):
            try:
                docker("exec", name, "python", "-c", probe, stderr=subprocess.DEVNULL)
                break
            except subprocess.CalledProcessError:
                time.sleep(1)
        else:
            raise RuntimeError(f"{mode} app did not become healthy")
        docker(
            "run",
            "--rm",
            "--network",
            NETWORK,
            "-v",
            f"{ROOT / 'postman'}:/etc/newman:ro",
            "postman/newman:alpine",
            "run",
            "lab.postman_collection.json",
            "-e",
            "local.postman_environment.json",
            "--env-var",
            f"baseUrl=http://{name}:8000",
            "--folder",
            mode,
            "--color",
            "off",
            "--bail",
        )
    finally:
        docker("rm", "-f", name)


if __name__ == "__main__":
    for gateway_mode in ("success", "decline", "timeout_after_charge"):
        run_folder(gateway_mode)
