"""Centralized paths and environment-backed application settings."""

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
MODEL_DIR = PROJECT_ROOT / "models"
load_dotenv(PROJECT_ROOT / ".env")

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
if not DATABASE_URL:
    DATABASE_URL = f"sqlite:///{(DATA_DIR / 'factoryguard.db').as_posix()}"

AUTH_SECRET_KEY = os.getenv("AUTH_SECRET_KEY", "").strip()
try:
    ACCESS_TOKEN_MINUTES = int(os.getenv("ACCESS_TOKEN_MINUTES", "60"))
except ValueError as exc:
    raise RuntimeError("ACCESS_TOKEN_MINUTES must be an integer.") from exc
if ACCESS_TOKEN_MINUTES < 1:
    raise RuntimeError("ACCESS_TOKEN_MINUTES must be greater than zero.")
DEMO_USERNAME = os.getenv("DEMO_USERNAME", "").strip()
DEMO_PASSWORD = os.getenv("DEMO_PASSWORD", "")
DEMO_ROLE = os.getenv("DEMO_ROLE", "plant_manager").strip()
APP_ENV = os.getenv("APP_ENV", "development").strip().lower()

ALLOWED_ROLES = {
    "ceo",
    "executive",
    "plant_manager",
    "supervisor",
    "maintenance_supervisor",
    "maintenance",
    "planner",
    "admin",
}
