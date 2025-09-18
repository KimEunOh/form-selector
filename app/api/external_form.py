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
from form_selector.processors.annual_leave_processor import (
    AnnualLeaveProcessor,
)


logger = logging.getLogger(__name__)
router = APIRouter()


class ExternalFormRequest(BaseModel):
    form_type: str
    slots: Dict[str, Any] = {}
    approver_info: Optional[Dict[str, Any]] = None
    drafter_id: Optional[str] = None


# 내부 퍼블리싱 폴백은 제거되었습니다. 외부 템플릿만 사용합니다.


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
    """전역 데이터만 주입하고, 실제 부트스트랩은 adapter_bootstrap.js에 위임한다.

    과거에는 여기서 폼별 어댑터를 직접 호출/재시도했지만, 중복 및 재진입 리스크로 제거.
    """
    slots_json = json.dumps(slots, ensure_ascii=False).replace(
        "</script>", "<\\/script>"
    )
    approver_json = json.dumps(approver_info or {}, ensure_ascii=False).replace(
        "</script>", "<\\/script>"
    )
    script = """
<script>
(function(){
  try { window.__FORM_SLOTS__ = __SLOTS_JSON__; } catch(_e){}
  try { window.__APPROVER_INFO__ = __APPROVER_JSON__; } catch(_e){}
  try { if (window.UIReinit && window.UIReinit.schedule) { window.UIReinit.schedule(); } } catch(_e){}
  try { document.dispatchEvent(new CustomEvent('formSlotsReady', { detail: { slots: window.__FORM_SLOTS__, approver: window.__APPROVER_INFO__ } })); } catch(_e){}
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

        # 외부 템플릿 가져오기 (실패 시 에러 반환; 로컬 폴백 제거)
        try:
            # 운영 환경에서 인증서 미설정 등으로 인한 SSL 오류 대응을 위한 임시 플래그
            # ALLOW_INSECURE_TEMPLATE_FETCH=true 또는 HTTPX_VERIFY=false 인 경우 검증 비활성화
            verify_ssl = True
            try:
                if (
                    os.getenv("ALLOW_INSECURE_TEMPLATE_FETCH", "false").lower()
                    == "true"
                ):
                    verify_ssl = False
                if os.getenv("HTTPX_VERIFY", "").lower() == "false":
                    verify_ssl = False
            except Exception:
                pass

            async def _fetch_once(url: str) -> str:
                async with httpx.AsyncClient(timeout=20.0, verify=verify_ssl) as client:
                    resp = await client.get(url)
                    resp.raise_for_status()
                    return resp.text

            try:
                html = await _fetch_once(template_url)
            except httpx.ConnectError as ce:
                # 로컬 개발 환경에서 HTTPS 핸드셰이크 오류(WRONG_VERSION_NUMBER) 발생 시 HTTP로 재시도
                # 단, 호스트가 localhost/127.0.0.1 또는 환경변수 FORCE_TEMPLATE_DOWNGRADE_HTTP=true 일 때만
                msg = str(ce)
                parsed = urlparse(template_url)
                is_local_host = parsed.hostname in ("localhost", "127.0.0.1")
                force_downgrade = (
                    os.getenv("FORCE_TEMPLATE_DOWNGRADE_HTTP", "false").lower()
                    == "true"
                )
                if (
                    "WRONG_VERSION_NUMBER" in msg
                    and parsed.scheme == "https"
                    and (is_local_host or force_downgrade)
                ):
                    downgraded = template_url.replace("https://", "http://", 1)
                    try:
                        html = await _fetch_once(downgraded)
                        template_url = downgraded  # base href 계산에 반영
                    except Exception as e2:  # pragma: no cover - 드문 경로
                        raise HTTPException(
                            status_code=502,
                            detail={
                                "error": "TEMPLATE_FETCH_FAILED",
                                "message": f"{msg}; downgrade failed: {e2}",
                            },
                        )
                else:
                    raise HTTPException(
                        status_code=502,
                        detail={
                            "error": "TEMPLATE_FETCH_FAILED",
                            "message": msg,
                        },
                    )
            except httpx.RequestError as err:
                raise HTTPException(
                    status_code=502,
                    detail={
                        "error": "TEMPLATE_FETCH_FAILED",
                        "message": str(err),
                    },
                )
        except Exception as outer_err:
            # 최상위 예외 가드 (안전망)
            raise HTTPException(
                status_code=502,
                detail={
                    "error": "TEMPLATE_FETCH_FAILED",
                    "message": str(outer_err),
                },
            )
        finally:
            # 명시적 finally 블록으로 린터 경고 방지 및 자원 정리 포인트 보존
            pass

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
        # 메인 서버 절대 오리진 (프록시 환경 고려: X-Forwarded-Proto/Host 우선)
        try:
            forwarded_proto = (
                request.headers.get("x-forwarded-proto", "").split(",")[0].strip()
            )
            forwarded_host = request.headers.get(
                "x-forwarded-host"
            ) or request.headers.get("host")
            # RFC 7239 Forwarded 헤더 처리(proto, host)
            forwarded_header = request.headers.get("forwarded", "")
            f_proto = ""
            f_host = ""
            if forwarded_header:
                try:
                    parts = [p.strip() for p in forwarded_header.split(";")]
                    for p in parts:
                        if p.lower().startswith("proto="):
                            f_proto = p.split("=", 1)[1].strip().strip('"')
                        elif p.lower().startswith("host="):
                            f_host = p.split("=", 1)[1].strip().strip('"')
                except Exception:
                    pass

            # 최종 host 추출
            host = forwarded_host or f_host
            if not host:
                try:
                    from urllib.parse import urlparse as _urlparse

                    host = _urlparse(str(request.base_url)).netloc
                except Exception:
                    host = ""

            # HTTPS 여부 판정
            is_https = False
            try:
                if forwarded_proto.lower() == "https":
                    is_https = True
                elif f_proto.lower() == "https":
                    is_https = True
                elif request.headers.get("x-forwarded-ssl", "").lower() == "on":
                    is_https = True
                elif str(getattr(request.url, "scheme", "")).lower() == "https":
                    is_https = True
                # SUBMIT_BASE 가 https 이고 동일 호스트라면 https 선호
                else:
                    try:
                        from urllib.parse import urlparse as _urlparse

                        sb = str(submit_base)
                        pu = _urlparse(sb)
                        if (
                            pu.scheme.lower() == "https"
                            and pu.netloc
                            and host
                            and (pu.netloc == host)
                        ):
                            is_https = True
                    except Exception:
                        pass
            except Exception:
                pass

            # 혼합콘텐츠 방지: 프로토콜 상대 URL 사용(//host/ui). 브라우저가 현재 컨텍스트의 스킴을 상속.
            if host:
                ui_origin = f"//{host}/ui"
                # 필요 시 절대 스킴 강제(테스트나 특정 환경용). https 선호.
                if os.getenv("FORCE_UI_ORIGIN_ABSOLUTE", "false").lower() == "true":
                    ui_origin = f"{'https' if is_https else 'http'}://{host}/ui"
            else:
                ui_origin = str(request.base_url).rstrip("/") + "/ui"
        except Exception:
            ui_origin = str(request.base_url).rstrip("/") + "/ui"

        # 캐시 버스터 버전
        asset_ver = "20250827"
        head_assets = "\n".join(
            [
                f'<link rel="stylesheet" href="{ui_origin}/publish/plugins/jquery/jquery-ui-1.14.1.min.css">',
                f'<link rel="stylesheet" href="{ui_origin}/publish/plugins/datetimepicker/jquery.datetimepicker.min.css">',
                f'<link rel="stylesheet" href="{ui_origin}/publish/plugins/dropzone/dropzone.min.css">',
                f'<link rel="stylesheet" href="{ui_origin}/publish/scss/style.min.css">',
                f'<link rel="stylesheet" href="{ui_origin}/publish/scss/style.css">',
                # nice-select/datepicker 가시성 보정: 오버플로우/레이어 순서
                "<style>\n"
                ".detail_area,.detail_area .box,.detail_area .box_body,.detail_area .row,.detail_area dl,.detail_area dd{overflow:visible!important;}\n"
                ".contents,.form_area,.form,.row,.col,.term_form,.input{overflow:visible!important;}\n"
                ".nice-select .current + .list{max-height:280px!important;overflow-y:auto!important;overflow-x:hidden;z-index:10001!important;}\n"
                ".nice-select.open .list{display:block!important;}\n"
                ".xdsoft_datetimepicker,.ui-datepicker{z-index:10010!important;}\n"
                ".xdsoft_datetimepicker{position:absolute!important;}\n"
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
                f'<script src="{ui_origin}/js/external/common/attachments_bridge.js?v={asset_ver}"></script>',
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
            # 잔여 연차(remainderCnt) 주입: APPROVAL_API_BASE_URL 기반 API에서 조회
            try:
                drafter_id = (
                    effective_slots.get("drafterId")
                    or effective_slots.get("drafter_id")
                    or req.drafter_id
                )
                if drafter_id:
                    # .env의 APPROVAL_API_BASE_URL을 재사용 (예: https://dev-api.ntoday.kr/api/v1/epaper)
                    approval_base = (
                        settings.APPROVAL_API_BASE_URL
                        if settings and getattr(settings, "APPROVAL_API_BASE_URL", None)
                        else os.getenv(
                            "APPROVAL_API_BASE_URL",
                            "https://dev-api.ntoday.kr/api/v1/epaper",
                        )
                    )
                    try:
                        # 트레일링 슬래시 제거
                        approval_base = str(approval_base).rstrip("/")
                    except Exception:
                        pass
                    remainder_url = f"{approval_base}/remainder"
                    headers = {"Content-Type": "application/json"}
                    try:
                        logger.info(
                            "[external-form] Fetching remainderCnt: url=%s, drafterId=%s",
                            remainder_url,
                            drafter_id,
                        )
                    except Exception:
                        pass
                    async with httpx.AsyncClient(timeout=5.0) as client:
                        r = await client.post(
                            remainder_url,
                            headers=headers,
                            json={"drafterId": str(drafter_id)},
                        )
                        if r.status_code == 200:
                            try:
                                j = r.json()
                                if isinstance(j, dict):
                                    # 응답 예시 호환: { code, message, data: { totalCnt, remainderCnt } }
                                    data_obj = (
                                        j.get("data")
                                        if isinstance(j.get("data"), dict)
                                        else None
                                    )
                                    rc = None
                                    if data_obj and ("remainderCnt" in data_obj):
                                        rc = data_obj.get("remainderCnt")
                                    elif "remainderCnt" in j:
                                        rc = j.get("remainderCnt")
                                    # 디버그 로그 제거
                                    if rc is not None:
                                        effective_slots["remainderCnt"] = rc
                            except Exception:
                                pass
            except Exception:
                # 조회 실패는 무시(폼 렌더에는 영향 없음)
                pass
        except Exception:
            pass

        # 3-a) 백엔드 계산 재사용: 연차 폼은 Processor 후처리를 통해 leave_days/end_date 보강
        try:
            if str(config.english_id) == "annual_leave":
                try:
                    proc = AnnualLeaveProcessor(form_config=config.dict())
                    enriched = proc.postprocess_slots(dict(effective_slots))
                    if isinstance(enriched, dict):
                        # 기존 슬롯에 계산 결과 병합 (leave_days, end_date 등)
                        for k, v in enriched.items():
                            effective_slots[k] = v
                except Exception:
                    pass
        except Exception:
            pass

        # 3-b) 기안자 표시 이름 오버라이드: 외부 폼에서도 "이름 (사번)" 형식으로 보이도록 보정
        try:
            client_name = str(
                (
                    effective_slots.get("drafterName")
                    or effective_slots.get("drafter_name")
                    or ""
                )
            ).strip()
        except Exception:
            client_name = ""
        try:
            sid = str(
                (
                    effective_slots.get("drafterId")
                    or effective_slots.get("drafter_id")
                    or req.drafter_id
                    or ""
                )
            ).strip()
        except Exception:
            sid = ""
        display_name = (
            f"{client_name} ({sid})" if client_name and sid else (client_name or None)
        )
        final_approver_info = dict(req.approver_info or {})
        if display_name:
            try:
                final_approver_info["drafterName"] = display_name
            except Exception:
                pass

        lower = html_augmented.lower()
        if "</body>" in lower:
            idx = lower.rfind("</body>")
            html_filled = (
                html_augmented[:idx]
                + _build_fill_script(effective_slots, final_approver_info)
                + html_augmented[idx:]
            )
        else:
            html_filled = html_augmented + _build_fill_script(
                effective_slots, final_approver_info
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
