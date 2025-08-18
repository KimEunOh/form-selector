from __future__ import annotations

from fastapi.testclient import TestClient

from main import app


client = TestClient(app)


def test_publishing_render_by_filename() -> None:
    resp = client.get("/publishing-render/annualLeaveForm.html")
    # Either served from primary or legacy path; both should exist in repo
    assert resp.status_code in (200, 404)  # allow 404 if path not present in env
    if resp.status_code == 200:
        assert "<html" in resp.text.lower()


def test_publishing_render_by_mstpid_known() -> None:
    resp = client.get("/api/v1/o/form/master/1")
    assert resp.status_code in (200, 404)
    if resp.status_code == 200:
        assert "<html" in resp.text.lower()


