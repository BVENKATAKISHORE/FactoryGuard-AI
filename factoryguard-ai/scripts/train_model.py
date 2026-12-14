"""Train, chronologically evaluate, and save the synthetic disruption model."""

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.model_training import train_and_save


if __name__ == "__main__":
    report = train_and_save()
    print(json.dumps(report, indent=2))
