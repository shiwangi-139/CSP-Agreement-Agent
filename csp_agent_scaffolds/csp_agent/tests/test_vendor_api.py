"""The outside AI-calling vendor's pull API (/api/vendor/calls).
Off by default; on only with VENDOR_CALLS_ENABLED + a key; returns the nine
agreed fields and a scenario per CSP/DC/RM, never a document file."""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app import auth
from app.api import vendor as vendor_api
from app.db import get_db
from app.main import app
from app.models import CSP, InternalUser


@pytest.fixture()
def client(test_engine):
    TestSession = sessionmaker(bind=test_engine)

    def _db():
        s = TestSession()
        try:
            yield s
        finally:
            s.close()
    app.dependency_overrides[get_db] = _db
    yield TestClient(app), TestSession
    app.dependency_overrides.clear()


def _enable(monkeypatch, key="vendor-secret"):
    # require_vendor reads these names from the auth module.
    monkeypatch.setattr(auth, "VENDOR_CALLS_ENABLED", True)
    monkeypatch.setattr(auth, "VENDOR_API_KEY", key)
    monkeypatch.setattr(auth, "VENDOR_IP_ALLOWLIST", ())


def _working_csp_missing_everything(Session):
    s = Session()
    tag = uuid.uuid4().hex[:6]
    code = f"8Y{int(tag, 16) % 1000000:06d}"
    rm = InternalUser(name=f"RM {tag}", role="RM", phone="9000000011")
    dc = InternalUser(name=f"DC {tag}", role="DC", phone="9000000022")
    s.add_all([rm, dc])
    s.flush()
    c = CSP(name=f"Vendor CSP {tag}", current_code=code, lookup_code=code, phone="9876500000",
            whatsapp_number="9876500000", rm_id=rm.id, dc_id=dc.id, is_active_in_calling_sheet=True)
    s.add(c)
    s.commit()
    s.close()
    return code


def test_vendor_calls_off_by_default(client):
    c, _ = client
    assert c.get("/api/vendor/calls").status_code == 503


def test_vendor_calls_wrong_key_is_rejected(client, monkeypatch):
    _enable(monkeypatch)
    c, _ = client
    assert c.get("/api/vendor/calls").status_code == 401
    assert c.get("/api/vendor/calls", headers={"X-Vendor-Key": "nope"}).status_code == 401


def test_vendor_calls_returns_the_nine_fields_and_scenario(client, monkeypatch):
    _enable(monkeypatch)
    c, Session = client
    code = _working_csp_missing_everything(Session)
    r = c.get("/api/vendor/calls?role=CSP", headers={"X-Vendor-Key": "vendor-secret"})
    assert r.status_code == 200
    body = r.json()
    mine = [x for x in body["calls"] if x.get("csp_code") == code]
    assert mine, body
    e = mine[0]
    # a CSP with nothing on file -> all three pending
    assert e["scenario"] == "CSP_ALL_PENDING"
    assert e["to_number"] == "+919876500000"
    assert {d["type"] for d in e["documents"]} == {"AGREEMENT", "POLICE_VERIFICATION", "IIBF_CERTIFICATE"}
    assert all(d["status"] == "MISSING" for d in e["documents"])
    for field in ("csp_name", "dc_name", "dc_number", "rm_number", "upload_deadline"):
        assert field in e
    # no document file is ever included
    assert "file" not in e and "storage_path" not in e


def test_vendor_calls_include_dc_and_rm_followups(client, monkeypatch):
    _enable(monkeypatch)
    c, Session = client
    _working_csp_missing_everything(Session)
    body = c.get("/api/vendor/calls", headers={"X-Vendor-Key": "vendor-secret"}).json()
    roles = {x["role"] for x in body["calls"]}
    assert {"CSP", "DC", "RM"} <= roles
    dc = next(x for x in body["calls"] if x["role"] == "DC")
    assert dc["scenario"] == "DC_FOLLOWUP" and dc["csps"]
