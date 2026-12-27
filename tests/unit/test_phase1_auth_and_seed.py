import sys
import uuid
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.app.database.session import Base, engine
from backend.app.main import app
from scripts.seed_database import seed_database


@pytest.fixture(scope="module")
def client():
    Base.metadata.create_all(bind=engine)
    seed_database(create_tables=False)
    with TestClient(app) as c:
        yield c


def test_seed_counts_and_idempotency(client):
    summary = seed_database(create_tables=False)
    assert summary["total_restaurants"] == 120
    assert summary["total_dishes"] == 3000
    assert summary["inserted_restaurants"] == 0
    assert summary["inserted_dishes"] == 0


def test_register_login_and_profile(client):
    email = f"phase1_{uuid.uuid4().hex[:8]}@example.com"
    resp = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "name": "Tamil",
            "city": "Chennai",
            "diet": "veg",
            "allergens": ["peanuts", "Shellfish"],
            "default_budget": 450,
        },
    )
    if resp.status_code == 409:
        resp = client.post(
            "/api/auth/login",
            json={"email": email, "password": "StrongPassword123!"},
        )
    assert resp.status_code in (200, 201)
    data = resp.json()
    token = data["access_token"]
    assert data["profile"]["allergens"] == ["peanut", "shellfish"]
    assert data["profile"]["city"] == "Chennai"

    prof_resp = client.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
    assert prof_resp.status_code == 200
    assert prof_resp.json()["diet"] == "veg"

    patch_resp = client.patch(
        "/api/profile",
        headers={"Authorization": f"Bearer {token}"},
        json={"default_budget": 600, "city": "Bengaluru"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["default_budget"] == 600
    assert patch_resp.json()["city"] == "Bengaluru"


def test_eval_token_creates_isolated_users(client):
    r1 = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanut"], "city": "Chennai", "budget": 500},
    )
    r2 = client.post(
        "/api/eval/token",
        json={"diet": "jain", "allergens": ["tree_nut"], "city": "Mumbai", "budget": 350},
    )
    assert r1.status_code == 200
    assert r2.status_code == 200
    t1 = r1.json()["token"]
    t2 = r2.json()["token"]
    assert t1 != t2

    p1 = client.get("/api/profile", headers={"Authorization": f"Bearer {t1}"}).json()
    p2 = client.get("/api/profile", headers={"Authorization": f"Bearer {t2}"}).json()
    assert p1["user_id"] != p2["user_id"]
    assert p1["diet"] == "veg"
    assert p2["diet"] == "jain"
    assert p1["default_budget"] == 500
    assert p2["default_budget"] == 350


def test_eval_token_rejects_invalid_diet(client):
    r = client.post(
        "/api/eval/token",
        json={"diet": "keto", "allergens": [], "city": "Chennai", "budget": 500},
    )
    assert r.status_code == 422
