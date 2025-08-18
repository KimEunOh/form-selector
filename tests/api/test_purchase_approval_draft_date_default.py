from __future__ import annotations

import json
from datetime import datetime

from fastapi.testclient import TestClient

from main import app


client = TestClient(app)


def test_purchase_approval_draft_date_defaults_to_today_when_missing():
    today_iso = datetime.now().date().isoformat()

    resp = client.post(
        "/api/convert-form-to-payload",
        json={
            "form_type": "purchase_approval_form",
            "form_data": {},  # 기안일 미입력
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    payload = data.get("api_payload")
    assert isinstance(payload, dict)
    apd_info_str = payload.get("apdInfo")
    assert isinstance(apd_info_str, str)
    apd = json.loads(apd_info_str)
    assert apd.get("draftDate") == today_iso


def test_purchase_approval_respects_explicit_draft_date():
    explicit = "2025-01-02"
    resp = client.post(
        "/api/convert-form-to-payload",
        json={
            "form_type": "purchase_approval_form",
            "form_data": {"draft_date": explicit},
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    payload = data.get("api_payload")
    apd = json.loads(payload.get("apdInfo"))
    assert apd.get("draftDate") == explicit


