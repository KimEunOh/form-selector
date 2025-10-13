from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
import httpx
import logging
import os
import json as _json
from urllib.parse import urlparse

from form_selector.core.config import get_settings
from form_selector.service import convert_form_data_to_api_payload


logger = logging.getLogger(__name__)


router = APIRouter(prefix="/api")


@router.post("/convert-form-to-payload")
async def convert_form_to_payload(request: dict, settings=Depends(get_settings)):
    form_type = request.get("form_type")
    form_data = request.get("form_data")

    if not form_type:
        raise HTTPException(
            status_code=400,
            detail={"error": "MISSING_FORM_TYPE", "message": "form_type이 필요합니다."},
        )

    if not form_data:
        raise HTTPException(
            status_code=400,
            detail={"error": "MISSING_FORM_DATA", "message": "form_data가 필요합니다."},
        )

    try:
        api_payload = convert_form_data_to_api_payload(form_type, form_data)
        return {"success": True, "form_type": form_type, "api_payload": api_payload}
    except ValueError as ve:
        raise HTTPException(
            status_code=400, detail={"error": "INVALID_FORM_TYPE", "message": str(ve)}
        )
    except Exception as e:
        logger.exception("폼 데이터 변환 중 오류 발생")
        raise HTTPException(
            status_code=500,
            detail={
                "error": "CONVERSION_ERROR",
                "message": "폼 데이터를 API Payload로 변환하는 중 오류가 발생했습니다.",
                "details": str(e),
            },
        )


@router.post("/submit-form")
async def submit_form(request: dict, settings=Depends(get_settings)):
    form_type = request.get("form_type")
    form_data = request.get("form_data")

    if not form_type or not form_data:
        raise HTTPException(
            status_code=400,
            detail={
                "error": "MISSING_DATA",
                "message": "form_type과 form_data가 필요합니다.",
            },
        )

    # 1) 변환
    api_payload = convert_form_data_to_api_payload(form_type, form_data)

    # 2) 제출 API 호출
    api_base_url = (
        settings.APPROVAL_API_BASE_URL
        if settings and getattr(settings, "APPROVAL_API_BASE_URL", None)
        else os.getenv(
            "APPROVAL_API_BASE_URL", "https://dev-api.ntoday.kr/api/v1/epaper"
        )
    )
    submit_url = f"{api_base_url}/register"

    # 멀티파트 전송 시 Content-Type 헤더는 httpx가 boundary 포함하여 자동 설정하므로 강제 지정하지 않음
    headers = {}
    try:
        # 첨부파일 멀티파트 전송 필요 시 분기
        attachments = []
        try:
            # 기본 키명은 'attachments'로 가정
            if isinstance(form_data, dict):
                raw = form_data.get("attachments")
                if isinstance(raw, list):
                    attachments = raw
        except Exception:
            attachments = []

        async with httpx.AsyncClient(timeout=60.0) as client:
            logger.info("외부 API 제출: PUT %s", submit_url)

            attachments_sent: list[str] = []
            # 멀티파트 전송: 서버 스펙에 맞춰 'form' 파트에 JSON, 선택적으로 'file' 한 건 첨부
            if True:

                def _uploads_root() -> str:
                    return os.path.abspath(
                        os.getenv(
                            "ATTACH_STORAGE_DIR",
                            os.path.join(
                                os.path.dirname(__file__), "..", "..", "var", "uploads"
                            ),
                        )
                    )

                def _url_to_local_path(url: str) -> str | None:
                    try:
                        parsed = urlparse(str(url))
                        p = parsed.path or ""
                        # 기대 경로: /uploads/YYYY/MM/filename
                        if "/uploads/" in p:
                            idx = p.rfind("/uploads/")
                            sub = p[idx + len("/uploads/") :]
                            # 보안상 상대 경로만 허용
                            sub = sub.lstrip("/\\")
                            return os.path.join(_uploads_root(), sub)
                        return None
                    except Exception:
                        return None

                files = []
                files_debug_names: list[str] = []
                opened_files: list = []
                # 서버 요구: @RequestPart("form") JSON, @RequestPart("files") MultipartFile(s)
                for att in attachments:
                    try:
                        name = (
                            att.get("name") if isinstance(att, dict) else None
                        ) or "files"
                        mime = (
                            att.get("mime") if isinstance(att, dict) else None
                        ) or "application/octet-stream"
                        url = (att.get("url") if isinstance(att, dict) else None) or ""
                        fpath = _url_to_local_path(url) if url else None
                        if fpath and os.path.isfile(fpath):
                            fobj = open(fpath, "rb")
                            opened_files.append(fobj)
                            files.append(("files", (name, fobj, mime)))
                            files_debug_names.append(str(name))
                        elif url:
                            r = await client.get(url, timeout=30.0)
                            r.raise_for_status()
                            files.append(("files", (name, r.content, mime)))
                            files_debug_names.append(str(name))
                    except Exception as _e:  # pragma: no cover
                        logger.warning("첨부 로드 실패: %s", _e)
                        continue

                # 멀티파트: 'form' 파트에 JSON을 application/json으로, 파일은 'files'로 전송
                multipart_files = []
                multipart_files.append(
                    (
                        "form",
                        (
                            "form",
                            _json.dumps(api_payload, ensure_ascii=False),
                            "application/json",
                        ),
                    )
                )
                if files:
                    multipart_files.extend(files)
                else:
                    # 서버가 'files' 파트를 필수로 요구하는 경우를 대비하여 0바이트 더미 첨부
                    multipart_files.append(
                        ("files", ("empty.txt", b"", "application/octet-stream"))
                    )
                try:
                    resp = await client.put(submit_url, files=multipart_files)
                finally:
                    for f in opened_files:
                        try:
                            f.close()
                        except Exception:
                            pass
                attachments_sent = files_debug_names
            else:
                resp = await client.put(submit_url, json=api_payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
            return {
                "success": True,
                "form_type": form_type,
                "api_response": data,
                "submitted_payload": api_payload,
            }
    except httpx.HTTPStatusError as e:
        try:
            details = e.response.json()
        except Exception:
            details = e.response.text
        logger.error("외부 API 오류: %s", details)
        raise HTTPException(
            status_code=502,
            detail={
                "error": "EXTERNAL_API_ERROR",
                "message": "외부 API 호출 중 오류가 발생했습니다.",
                "details": details,
            },
        )
    except httpx.RequestError as e:
        logger.error("외부 API 요청 오류: %s", e)
        raise HTTPException(
            status_code=503,
            detail={
                "error": "API_REQUEST_ERROR",
                "message": "외부 API 연결 중 오류가 발생했습니다.",
            },
        )
    except Exception as e:
        logger.exception("양식 제출 중 오류 발생")
        raise HTTPException(
            status_code=500,
            detail={
                "error": "SUBMISSION_ERROR",
                "message": "양식 제출 중 오류가 발생했습니다.",
                "details": str(e),
            },
        )
