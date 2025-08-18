from __future__ import annotations

import os
from fastapi.testclient import TestClient

from main import app


client = TestClient(app)


def test_form_configs_external_urls() -> None:
    # Ensure FORM_TEMPLATE_BASE_URL is respected in configs
    from form_selector.form_configs import FORM_CONFIGS

    base = os.getenv("FORM_TEMPLATE_BASE_URL", "http://localhost:8080")
    for name, cfg in FORM_CONFIGS.items():
        assert cfg.is_external_template is True
        assert cfg.html_template_path.startswith(base + "/api/v1/o/form/master/")


