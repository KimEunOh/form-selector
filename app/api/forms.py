from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
import httpx
import logging
import os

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

    headers = {"Content-Type": "application/json"}
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            logger.info("외부 API 제출: PUT %s", submit_url)
            logger.info("Payload: %s", api_payload)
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
