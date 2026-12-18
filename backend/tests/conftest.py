"""Test configuration: isolate the database and disable simulator autostart."""
import os
import tempfile

_tmpdir = tempfile.mkdtemp(prefix="sentinel_test_")
os.environ["SENTINEL_DB"] = os.path.join(_tmpdir, "test.db")
os.environ["SENTINEL_AUTOSTART"] = "0"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, SessionLocal, engine  # noqa: E402
import app.models  # noqa: E402,F401
from app.main import app  # noqa: E402
from app.services import pipeline  # noqa: E402
from app.services.bootstrap import migrate, seed_demo  # noqa: E402
from app.models import Service  # noqa: E402


@pytest.fixture(scope="session")
def client():
    Base.metadata.create_all(bind=engine)
    migrate()
    seed_demo()
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def demo_context(client):
    # login as seeded admin
    r = client.post("/api/auth/login", json={"email": "admin@sentinel.local", "password": "admin123"})
    assert r.status_code == 200, r.text
    auth = r.json()
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    orgs = client.get("/api/orgs", headers=headers).json()
    org_id = orgs[0]["id"]
    projects = client.get(f"/api/orgs/{org_id}/projects", headers=headers).json()
    project_id = projects[0]["id"]
    services = client.get(f"/api/projects/{project_id}/services", headers=headers).json()
    svc = next(s for s in services if s["name"] == "auth-api")
    # get demo api key (list shows prefix only; but we know deterministic key)
    return {
        "headers": headers,
        "token": auth["access_token"],
        "org_id": org_id,
        "project_id": project_id,
        "service_id": svc["id"],
        "service_name": svc["name"],
        "api_key": "sk_demo_local_dev_key_1234567890",
    }


@pytest.fixture
def clean_service(demo_context):
    created = []

    def make(name=None):
        # clear demo service by id
        sid = demo_context["service_id"] if name in (None, demo_context["service_name"]) else None
        if sid:
            pipeline.clear_service(demo_context["service_name"], service_id=sid)
            created.append((demo_context["service_name"], sid))
            return demo_context["service_name"]
        pipeline.clear_service(name)
        created.append((name, None))
        return name

    yield make
    for name, sid in created:
        pipeline.clear_service(name, service_id=sid)
