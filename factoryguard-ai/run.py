"""Start the local FactoryGuard API and Streamlit UI."""

import json
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable
from urllib.error import URLError
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parent
API_URL = "http://127.0.0.1:8000"
UI_URL = "http://127.0.0.1:8501"
STARTUP_TIMEOUT_SECONDS = 30


def _port_is_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


def _api_is_ready() -> bool:
    try:
        with urlopen(f"{API_URL}/health", timeout=2) as response:
            return (
                response.status == 200
                and json.load(response).get("status") == "ok"
            )
    except (OSError, URLError, TimeoutError, json.JSONDecodeError):
        return False


def _ui_is_ready() -> bool:
    try:
        with urlopen(f"{UI_URL}/_stcore/health", timeout=2) as response:
            return response.status == 200 and response.read().decode().strip() == "ok"
    except (OSError, URLError, TimeoutError):
        return False


def _has_runtime_dependencies(python_executable: str) -> bool:
    result = subprocess.run(
        [python_executable, "-c", "import streamlit, uvicorn"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return result.returncode == 0


def _choose_python() -> str:
    candidates = [
        ROOT / ".venv" / "Scripts" / "python.exe",
        Path(sys.executable),
    ]
    for candidate in candidates:
        if candidate.is_file() and _has_runtime_dependencies(str(candidate)):
            return str(candidate)
    raise SystemExit(
        "Dependencies are missing. Install them with: "
        "python -m pip install -r requirements.txt"
    )


def _start_service(
    python_executable: str,
    arguments: list[str],
) -> subprocess.Popen:
    return subprocess.Popen(
        [python_executable, *arguments],
        cwd=ROOT,
        creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
    )


def _wait_for_service(
    process: subprocess.Popen,
    is_ready: Callable[[], bool],
    service_name: str,
) -> None:
    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(
                f"{service_name} exited during startup. Check its console for errors."
            )
        if is_ready():
            return
        time.sleep(1)
    raise TimeoutError(
        f"{service_name} did not become ready within "
        f"{STARTUP_TIMEOUT_SECONDS} seconds. Check its console for errors."
    )


def main() -> None:
    if not (ROOT / ".env").is_file():
        raise SystemExit(
            "Missing .env. Create it from .env.example and set the demo login first."
        )

    python_executable = _choose_python()
    api_process = None
    if _api_is_ready():
        print(f"Backend already running: {API_URL}")
    elif _port_is_open(8000):
        raise SystemExit(
            "Port 8000 is occupied by another service. Stop it, then run this command again."
        )
    else:
        api_process = _start_service(
            python_executable,
            [
                "-m",
                "uvicorn",
                "backend.main:app",
                "--reload",
                "--host",
                "127.0.0.1",
                "--port",
                "8000",
            ]
        )
        _wait_for_service(api_process, _api_is_ready, "Backend")
        print(f"Backend started: {API_URL}")

    if _ui_is_ready():
        print(f"Frontend already running: {UI_URL}")
    elif _port_is_open(8501):
        raise SystemExit(
            "Port 8501 is occupied by another service. Stop it, then run this command again."
        )
    else:
        ui_process = _start_service(
            python_executable,
            [
                "-m",
                "streamlit",
                "run",
                "frontend/app.py",
                "--server.address",
                "127.0.0.1",
                "--server.port",
                "8501",
                "--server.headless",
                "true",
                "--browser.gatherUsageStats",
                "false",
            ]
        )
        _wait_for_service(ui_process, _ui_is_ready, "Frontend")
        print(f"Frontend started: {UI_URL}")

    print(f"\nOpen the app: {UI_URL}/")
    print(f"API documentation: {API_URL}/docs")


if __name__ == "__main__":
    main()
