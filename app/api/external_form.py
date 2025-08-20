from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Dict, Optional
from urllib.parse import urlparse

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from form_selector.core.config import get_settings
from form_selector.form_configs import FORM_CONFIGS


logger = logging.getLogger(__name__)
router = APIRouter()


class ExternalFormRequest(BaseModel):
    form_type: str
    slots: Dict[str, Any] = {}
    approver_info: Optional[Dict[str, Any]] = None
    drafter_id: Optional[str] = None


_PUB_FILENAME_BY_EN_ID = {
    "annual_leave": "annualLeaveForm.html",
    "dinner_expense": "overTimeDinnerForm.html",
    "transportation_expense": "transPortFeeForm.html",
    "dispatch_businesstrip_report": "dispatchForm.html",
    "inventory_purchase_report": "purchaseEquipForm.html",
    "purchase_approval_form": "purchaseRequestForm.html",
    "personal_expense_report": "personalExpenseForm.html",
    "corporate_card_statement": "corCreditCardForm.html",
}

MSTPID_TO_PUBLISHING_FILENAME = {
    int(cfg.mstPid): _PUB_FILENAME_BY_EN_ID[cfg.english_id]
    for cfg in FORM_CONFIGS.values()
    if cfg.english_id in _PUB_FILENAME_BY_EN_ID
}


def _inject_base_href(html: str, base_href: str) -> str:
    try:
        lower = html.lower()
        idx = lower.find("<head")
        if idx != -1:
            close_idx = lower.find(">", idx)
            if close_idx != -1:
                return (
                    html[: close_idx + 1]
                    + f'\n<base href="{base_href}">'
                    + html[close_idx + 1 :]
                )
        return f'<base href="{base_href}">' + html
    except Exception:
        return html


def _build_fill_script(
    slots: Dict[str, Any], approver_info: Optional[Dict[str, Any]] = None
) -> str:
    slots_json = json.dumps(slots, ensure_ascii=False).replace(
        "</script>", "<\\/script>"
    )
    approver_json = json.dumps(approver_info or {}, ensure_ascii=False).replace(
        "</script>", "<\\/script>"
    )
    script = """
<script>
(function(){
  window.__FORM_SLOTS__ = __SLOTS_JSON__;
  window.__APPROVER_INFO__ = __APPROVER_JSON__;

  function getEnglishFormType(){
    try{
      if(window.__FORM_SLOTS__ && window.__FORM_SLOTS__.form_type){ return String(window.__FORM_SLOTS__.form_type); }
    }catch(e){}
    try{
      var path = (window.location.pathname||'').toLowerCase();
      if(/master\/1\b/.test(path)) return 'annual_leave';
      if(/master\/3\b/.test(path)) return 'dinner_expense';
      if(/master\/4\b/.test(path)) return 'transportation_expense';
      if(/master\/5\b/.test(path)) return 'dispatch_businesstrip_report';
      if(/master\/6\b/.test(path)) return 'inventory_purchase_report';
      if(/master\/7\b/.test(path)) return 'purchase_approval_form';
      if(/master\/8\b/.test(path)) return 'personal_expense_report';
      if(/master\/9\b/.test(path)) return 'corporate_card_statement';
    }catch(e){}
    return null;
  }

  function tryBootstrap(){
    try{
      if (window.UIReinit && window.UIReinit.schedule){ try{ window.UIReinit.schedule(); }catch(_e){} }
      var ft = getEnglishFormType();
      if (ft === 'annual_leave' && window.AnnualLeaveAdapter && typeof window.AnnualLeaveAdapter.bootstrap === 'function'){
        window.AnnualLeaveAdapter.bootstrap(window.__FORM_SLOTS__ || {}, window.__APPROVER_INFO__ || {});
        return true;
      }
      if (ft === 'dinner_expense' && window.DinnerExpenseAdapter && typeof window.DinnerExpenseAdapter.bootstrap === 'function'){
        window.DinnerExpenseAdapter.bootstrap(window.__FORM_SLOTS__ || {}, window.__APPROVER_INFO__ || {});
        return true;
      }
      if (ft === 'transportation_expense' && window.TransportationExpenseAdapter && typeof window.TransportationExpenseAdapter.bootstrap === 'function'){
        window.TransportationExpenseAdapter.bootstrap(window.__FORM_SLOTS__ || {}, window.__APPROVER_INFO__ || {});
        return true;
      }
      return false;
    }catch(e){ return false; }
  }

  function startAttempts(){
    var attempts = 0;
    var timer = setInterval(function(){
      attempts++;
      if (tryBootstrap() || attempts > 20){ clearInterval(timer); }
    }, 150);
  }

  if(document.readyState === 'loading'){
    document.addEventListener('DOMContentLoaded', startAttempts);
  } else {
    startAttempts();
  }
})();
</script>
"""
    return script.replace("__SLOTS_JSON__", slots_json).replace(
        "__APPROVER_JSON__", approver_json
    )


@router.post("/external-form", response_class=HTMLResponse)
async def render_external_form(req: ExternalFormRequest, request: Request):
    try:
        settings = get_settings()

        form_type = req.form_type
        config = FORM_CONFIGS.get(form_type)
        if not config:
            raise HTTPException(
                status_code=400,
                detail={"error": "UNKNOWN_FORM_TYPE", "message": form_type},
            )
        template_url = config.html_template_path
        if not (
            isinstance(template_url, str)
            and template_url.startswith(("http://", "https://"))
        ):
            raise HTTPException(
                status_code=400, detail={"error": "NOT_EXTERNAL_TEMPLATE"}
            )

        # 외부 템플릿 가져오기 (실패 시 로컬 퍼블리싱 템플릿으로 폴백)
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.get(template_url)
                resp.raise_for_status()
                html = resp.text
        except httpx.RequestError:
            try:
                filename = MSTPID_TO_PUBLISHING_FILENAME.get(config.mstPid)
                if not filename:
                    raise HTTPException(
                        status_code=502,
                        detail={
                            "error": "TEMPLATE_FETCH_FAILED",
                            "message": f"External fetch failed and no local filename for mstPid {config.mstPid}",
                        },
                    )
                base_dir_primary = os.path.abspath(
                    os.path.join(
                        os.path.dirname(__file__), "..", "..", "templates", "publishing"
                    )
                )
                base_dir_legacy = os.path.abspath(
                    os.path.join(
                        os.path.dirname(__file__),
                        "..",
                        "..",
                        "templates",
                        "legacy",
                        "publishing",
                    )
                )
                base_dir = (
                    base_dir_primary
                    if os.path.isdir(base_dir_primary)
                    else base_dir_legacy
                )
                target_path = os.path.abspath(os.path.join(base_dir, filename))
                if not (os.path.exists(target_path) and os.path.isfile(target_path)):
                    raise HTTPException(
                        status_code=502,
                        detail={
                            "error": "TEMPLATE_FETCH_FAILED",
                            "message": f"External fetch failed and local file not found: {filename}",
                        },
                    )
                with open(target_path, "r", encoding="utf-8") as f:
                    html = f.read()
            except HTTPException:
                raise
            except Exception as _e:
                raise HTTPException(
                    status_code=502,
                    detail={
                        "error": "TEMPLATE_FETCH_FAILED",
                        "message": f"External fetch failed and local fallback errored: {_e}",
                    },
                )

        parsed = urlparse(template_url)
        base_href = f"{parsed.scheme}://{parsed.netloc}/"

        # 1) 외부 호스트 기준 base href 유지 (원본 상대경로 보존)
        html_with_base = _inject_base_href(html, base_href)

        # 2) 필요한 head 자산 주입 (동일 오리진 /ui 자산 사용)
        submit_base = (
            settings.SUBMIT_API_BASE_URL
            if settings and getattr(settings, "SUBMIT_API_BASE_URL", None)
            else os.getenv("SUBMIT_API_BASE_URL", "")
        )
        # 동일 오리진 강제 정규화: 비어있거나 localhost/127.0.0.1 또는 프로토콜 누락이면 요청 오리진 사용
        try:
            base_origin = str(request.base_url).rstrip("/")
            if (
                (not submit_base)
                or ("localhost" in submit_base)
                or ("127.0.0.1" in submit_base)
                or (
                    submit_base
                    and not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:\/\/", submit_base)
                )
            ):
                submit_base = base_origin
        except Exception:
            pass
        # 메인 서버 절대 오리진 (예: http://192.168.10.92:8000)
        ui_origin = str(request.base_url).rstrip("/") + "/ui"

        # 캐시 버스터 버전
        asset_ver = "20250820"
        head_assets = "\n".join(
            [
                f'<link rel="stylesheet" href="{ui_origin}/publish/plugins/jquery/jquery-ui-1.14.1.min.css">',
                f'<link rel="stylesheet" href="{ui_origin}/publish/plugins/datetimepicker/jquery.datetimepicker.min.css">',
                f'<link rel="stylesheet" href="{ui_origin}/publish/plugins/dropzone/dropzone.min.css">',
                f'<link rel="stylesheet" href="{ui_origin}/publish/scss/style.min.css">',
                f'<link rel="stylesheet" href="{ui_origin}/publish/scss/style.css">',
                # nice-select CSS 주입 제거(기존 style.css 유지). 필요한 최소 보정만 적용
                "<style>\n"
                ".detail_area,.detail_area .box,.detail_area .box_body,.detail_area .row,.detail_area dl,.detail_area dd{overflow:visible!important;}\n"
                ".nice-select .current + .list{max-height:280px!important;overflow-y:auto!important;overflow-x:hidden;z-index:10001!important;}\n"
                ".nice-select.open .list{display:block!important;}\n"
                "</style>",
                # 폰트 CDN(로컬 Pretendard 미존재 시 404 방지). 로컬 CSS 이후에 로드하여 CDN 선언이 우선되도록 함
                '<link rel="preconnect" href="https://cdn.jsdelivr.net">',
                '<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/pretendard.min.css">',
                f'<script src="{ui_origin}/publish/plugins/jquery/jquery-3.7.1.min.js"></script>',
                f'<script src="{ui_origin}/publish/plugins/jquery/jquery-ui-1.14.1.min.js"></script>',
                f'<script src="{ui_origin}/publish/plugins/jquery.nice-select.min.js"></script>',
                f'<script src="{ui_origin}/publish/plugins/datetimepicker/jquery.datetimepicker.full.min.js"></script>',
                f'<script src="{ui_origin}/publish/plugins/dropzone/dropzone.min.js"></script>',
                f'<script src="{ui_origin}/publish/plugins/jquery.inputmask.bundle.js"></script>',
                f'<script src="{ui_origin}/publish/js/dropzone.js"></script>',
                f'<script src="{ui_origin}/publish/js/style.js?v={asset_ver}"></script>',
                f'<script>window.__FORM_SUBMIT_BASE__="{submit_base}";</script>',
                f'<script src="{ui_origin}/js/external/common/slots.js"></script>',
                f'<script src="{ui_origin}/js/external/common/approver.js"></script>',
                f'<script src="{ui_origin}/js/external/common/ui_reinit.js?v={asset_ver}"></script>',
                f'<script src="{ui_origin}/js/external/common/submit.js?v={asset_ver}"></script>',
                f'<script src="{ui_origin}/js/external/adapters/annual_leave.js?v={asset_ver}"></script>',
                f'<script src="{ui_origin}/js/external/adapters/dinner_expense.js?v={asset_ver}"></script>',
                f'<script src="{ui_origin}/js/external/adapters/transportation_expense.js?v={asset_ver}"></script>',
                f'<script src="{ui_origin}/js/external/adapters/dispatch_businesstrip_report.js?v={asset_ver}"></script>',
                f'<script src="{ui_origin}/js/external/adapters/inventory_purchase_report.js?v={asset_ver}"></script>',
                f'<script src="{ui_origin}/js/external/adapters/purchase_approval_form.js?v={asset_ver}"></script>',
                f'<script src="{ui_origin}/js/external/adapters/personal_expense_report.js?v={asset_ver}"></script>',
                f'<script src="{ui_origin}/js/external/adapters/corporate_card_statement.js?v={asset_ver}"></script>',
                f'<script src="{ui_origin}/js/external/adapters/adapter_bootstrap.js?v={asset_ver}"></script>',
                '<script>document.addEventListener("DOMContentLoaded",function(){try{if(typeof inputActive==="function"){inputActive("body");}}catch(e){} try{ if(window.UIReinit){ window.UIReinit.schedule(); } }catch(e){} });</script>',
            ]
        )

        html_augmented = html_with_base
        if "</head>" in html_augmented:
            html_augmented = html_augmented.replace(
                "</head>", f"\n{head_assets}\n</head>"
            )
        else:
            html_augmented = head_assets + html_augmented

        # 3) 데이터 전역 주입 및 어댑터 부트스트랩
        effective_slots = dict(req.slots or {})
        try:
            effective_slots.setdefault("mstPid", config.mstPid)
            effective_slots.setdefault("mst_pid", config.mstPid)
            effective_slots.setdefault("form_type", config.english_id)
            if req.approver_info and isinstance(req.approver_info, dict):
                di = req.approver_info.get("drafterId") or req.approver_info.get(
                    "drafter_id"
                )
                if di:
                    effective_slots.setdefault("drafterId", di)
                    effective_slots.setdefault("drafter_id", di)
            if req.drafter_id:
                effective_slots["drafterId"] = req.drafter_id
                effective_slots["drafter_id"] = req.drafter_id
        except Exception:
            pass

        lower = html_augmented.lower()
        if "</body>" in lower:
            idx = lower.rfind("</body>")
            html_filled = (
                html_augmented[:idx]
                + _build_fill_script(effective_slots, req.approver_info)
                + html_augmented[idx:]
            )
        else:
            html_filled = html_augmented + _build_fill_script(
                effective_slots, req.approver_info
            )

        return HTMLResponse(content=html_filled)
    except httpx.HTTPStatusError as e:
        raise HTTPException(
            status_code=e.response.status_code,
            detail={"error": "FETCH_FAILED", "message": e.response.text},
        )
    except Exception as e:
        logger.exception("External form render failed")
        raise HTTPException(
            status_code=500, detail={"error": "RENDER_FAILED", "message": str(e)}
        )
