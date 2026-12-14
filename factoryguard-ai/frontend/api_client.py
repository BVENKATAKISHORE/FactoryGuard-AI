"""HTTP-only Streamlit client for FactoryGuard APIs."""

import os
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
API_BASE_URL = os.getenv("FACTORYGUARD_API_URL", "http://127.0.0.1:8000").rstrip("/")
TIMEOUT_SECONDS = 20


class ApiError(RuntimeError):
    """A user-displayable API error with an HTTP status when available."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


def _error_detail(response: requests.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text[:500] or response.reason
    return str(body.get("detail", body))[:500]


def request_json(
    method: str,
    path: str,
    token: str | None = None,
    **kwargs: Any,
) -> Any:
    headers = dict(kwargs.pop("headers", {}))
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        response = requests.request(
            method,
            f"{API_BASE_URL}{path}",
            headers=headers,
            timeout=TIMEOUT_SECONDS,
            **kwargs,
        )
    except requests.RequestException as exc:
        raise ApiError(
            f"Cannot reach the FactoryGuard API at {API_BASE_URL}. "
            "Start the backend and retry."
        ) from exc
    if not response.ok:
        raise ApiError(_error_detail(response), response.status_code)
    if response.status_code == 204:
        return None
    try:
        return response.json()
    except ValueError as exc:
        raise ApiError("The API returned an invalid JSON response.", response.status_code) from exc


def request_csv(path: str, token: str) -> tuple[str, str]:
    try:
        response = requests.get(
            f"{API_BASE_URL}{path}",
            headers={"Authorization": f"Bearer {token}"},
            timeout=TIMEOUT_SECONDS,
        )
    except requests.RequestException as exc:
        raise ApiError("Could not reach the FactoryGuard API.") from exc
    if not response.ok:
        raise ApiError(_error_detail(response), response.status_code)
    disposition = response.headers.get("Content-Disposition", "")
    filename = "factoryguard-report.csv"
    if "filename=" in disposition:
        filename = disposition.split("filename=", 1)[1].strip().strip('"')
    return response.text, filename


def login(username: str, password: str) -> dict[str, Any]:
    return request_json(
        "POST",
        "/auth/login",
        json={"username": username, "password": password},
    )


def backend_health() -> dict[str, Any]:
    return request_json("GET", "/health")
