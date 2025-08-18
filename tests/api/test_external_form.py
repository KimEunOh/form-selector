from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from main import app


client = TestClient(app)


class _DummyResp:
    status_code = 200
    text = "<html><head></head><body><div id='content'>ok</div></body></html>"

    def raise_for_status(self) -> None:  # pragma: no cover
        return None


class _DummyAsyncClient:
    def __init__(self, *args: Any, **kwargs: Any) -> None:  # pragma: no cover
        pass

    async def __aenter__(self) -> "_DummyAsyncClient":  # pragma: no cover
        return self

    async def __aexit__(self, exc_type, exc, tb) -> bool:  # pragma: no cover
        return False

    async def get(self, url: str) -> _DummyResp:  # pragma: no cover
        return _DummyResp()


class _ErrorAsyncClient(_DummyAsyncClient):
    async def get(self, url: str) -> _DummyResp:  # pragma: no cover
        raise httpx.RequestError("network error")


def test_external_form_success(monkeypatch: pytest.MonkeyPatch) -> None:
    # Mock external fetch to avoid real network dependency
    monkeypatch.setattr(httpx, "AsyncClient", _DummyAsyncClient)

    payload = {
        "form_type": "연차 신청서",
        "slots": {"title": "t"},
        "approver_info": {"drafterId": "01180001"},
    }
    resp = client.post("/external-form", json=payload)
    assert resp.status_code == 200
    html = resp.text

    # head assets injected
    assert "/ui/publish/plugins/jquery/jquery-3.7.1.min.js" in html
    # submit base injected
    assert "window.__FORM_SUBMIT_BASE__" in html
    # data injection
    assert "window.__FORM_SLOTS__" in html
    # base href should be set to external host
    assert '<base href="http://localhost:8080/">' in html


def test_external_form_fallback_to_local(monkeypatch: pytest.MonkeyPatch) -> None:
    # Force fetch failure to trigger local publishing fallback
    monkeypatch.setattr(httpx, "AsyncClient", _ErrorAsyncClient)

    payload = {"form_type": "연차 신청서", "slots": {}}
    resp = client.post("/external-form", json=payload)
    assert resp.status_code == 200
    html = resp.text

    # Ensure head assets are present even with fallback
    assert "/ui/publish/plugins/datetimepicker/jquery.datetimepicker.min.css" in html
    assert "window.__FORM_SUBMIT_BASE__" in html
    # Ensure local publishing file content likely present
    assert "</body>" in html


