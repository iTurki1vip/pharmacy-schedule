import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture
def profile():
    p = yaml.safe_load((ROOT / "config" / "profile.example.yaml").read_text(encoding="utf-8"))
    p["personal"].update(first_name="Sara", last_name="Ali", email="sara@example.com", phone="+966500000000")
    p["cv"]["experience"][0]["bullets"] = [
        {"id": "b1", "text": "Verified and dispensed around 300 prescriptions per day in a busy hospital outpatient pharmacy"},
        {"id": "b2", "text": "Counselled patients on anticoagulant therapy and inhaler technique"},
    ]
    return p


@pytest.fixture
def search():
    return yaml.safe_load((ROOT / "config" / "search.example.yaml").read_text(encoding="utf-8"))
