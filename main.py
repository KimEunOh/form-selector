# requirements.txt에 다음 패키지 포함 필요:
# fastapi, uvicorn, langchain, langchain_openai, pydantic

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from form_selector.schema import UserInput
from form_selector.service import convert_form_data_to_api_payload, get_approval_info
import os
from dotenv import load_dotenv
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
import logging
import httpx
import json
from typing import Dict, Any, Optional, Literal, cast
from pydantic import BaseModel
from urllib.parse import urlparse, unquote

# schema와 service에서 추가된 모델/함수 임포트
from form_selector import schema as form_schema  # schema 전체를 form_schema로 임포트
from form_selector.service import (
    get_approval_info,
    convert_form_data_to_api_payload,
)  # 새로 추가한 서비스 함수
import form_selector.utils as fs_utils

# .env 파일 로드 (OPENAI_API_KEY 등을 환경변수로 로드)
load_dotenv()

# 기본 로깅 레벨 설정
logging.basicConfig(level=logging.INFO)

# 중앙 설정 로드
try:
    from form_selector.core.config import get_settings

    settings = get_settings()
except Exception:
    settings = None  # 설정 모듈이 없더라도 기존 동작 유지

# FastAPI 앱 생성
app = FastAPI()

# Include modular API routers (independent to avoid all-or-nothing failure)
try:
    from app.api.forms import router as forms_router

    app.include_router(forms_router)
except Exception:
    pass

try:
    from app.api.external_form import router as external_form_router

    app.include_router(external_form_router)
except Exception:
    pass

try:
    from app.api.attachments import router as attachments_router

    app.include_router(attachments_router)
except Exception:
    pass

# CORS 설정 (외부 템플릿 서버에서 메인 서버로 제출 가능하도록)
if settings and getattr(settings, "allowed_origins_list", None):
    _origins = settings.allowed_origins_list or ["*"]
else:
    ALLOWED_CORS_ORIGINS = os.getenv(
        "ALLOWED_CORS_ORIGINS",
        "https://dev-system.ntoday.kr, https://dev-eform.ntoday.kr, null",
    )
    _origins = [o.strip() for o in ALLOWED_CORS_ORIGINS.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins or ["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 정적 파일 마운트 (static 폴더를 /ui 경로로 접근 가능하게 함)
# HTML, CSS, JS 파일들을 static 폴더에 위치시킵니다.
app.mount(
    "/ui",
    StaticFiles(
        directory=os.path.abspath(os.path.join(os.path.dirname(__file__), "static"))
    ),
    name="static",
)

# 로컬 개발용 업로드 정적 경로 (/uploads)
try:
    _uploads_dir = os.path.abspath(
        os.getenv(
            "ATTACH_STORAGE_DIR",
            os.path.join(os.path.dirname(__file__), "var", "uploads"),
        )
    )
    os.makedirs(_uploads_dir, exist_ok=True)
    app.mount("/uploads", StaticFiles(directory=_uploads_dir), name="uploads")
except Exception:
    pass


# /ClientUI/chatbot/* 경로 호환 리다이렉트 → /ui/publish/*
@app.get("/ClientUI/chatbot/{resource_path:path}")
async def clientui_chatbot_redirect(resource_path: str, request: Request):
    query = ("?" + str(request.url.query)) if request.url.query else ""
    return RedirectResponse(url=f"/ui/publish/{resource_path}{query}", status_code=302)


# favicon 핸들러: 에셋 미제공 시 204로 응답하여 404 콘솔 소음을 줄임
@app.get("/favicon.ico")
async def favicon_handler():
    return HTMLResponse(status_code=204, content="")


# 폰트 404 소음 저감: Pretendard 폰트 경로를 CDN으로 리다이렉트(선택)
@app.get("/ui/publish/font/Pretendard/{filename}")
async def pretendard_redirect(filename: str):
    # CDN 경로는 파일명이 'Pretendard-*.woff2|woff' 기준
    cdn = f"https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard/{filename}"
    return RedirectResponse(url=cdn, status_code=302)


# 내부 퍼블리싱 경로 및 매핑은 사용 중단됨(외부 템플릿만 사용).


@app.get("/")
async def read_root():
    return RedirectResponse(url="/ui/ssoLogin.html")


# --- SSO 로그인 프록시 (동일 오리진) --- #
class _SSOLoginRequest(BaseModel):
    encryptKey: str


@app.post("/api/sso/login")
async def sso_login_proxy(payload: _SSOLoginRequest):
    target_url = (
        getattr(settings, "SSO_LOGIN_API_URL", None) if settings else None
    ) or os.getenv("SSO_LOGIN_API_URL", "https://dev-gw.ntoday.kr/api/v1/sso/login")

    try:
        # 방어 로직: 공백을 '+'로 복원하고, URL unquote 적용
        raw_key = payload.encryptKey or ""
        normalized_key = raw_key.strip()
        try:
            if " " in normalized_key:
                normalized_key = normalized_key.replace(" ", "+")
            normalized_key = unquote(normalized_key)
        except Exception:
            pass
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                target_url,
                json={"encryptKey": normalized_key},
                headers={"Content-Type": "application/json"},
            )
            # 그대로 상태/본문 전달
            content_text = resp.text
            try:
                data = resp.json()
                # 성공 케이스이면 세션 쿠키 설정 (기존 쿠키 제거 후 재설정)
                try:
                    if (
                        resp.status_code == 200
                        and data
                        and data.get("code") in ("00", 1)
                        and data.get("data")
                    ):
                        user = data.get("data") or {}
                        token = fs_utils.create_session_token(user)
                        response_obj = JSONResponse(
                            content=data, status_code=resp.status_code
                        )
                        try:
                            s = settings
                            cookie_name = (
                                s.SESSION_COOKIE_NAME if s else "eform_session"
                            )
                            cookie_domain = s.SESSION_COOKIE_DOMAIN if s else ""
                            # 1) 기존 호스트 전용 쿠키 제거
                            response_obj.delete_cookie(cookie_name, path="/")
                            # 2) 도메인 지정 쿠키 제거(있을 경우)
                            if cookie_domain:
                                response_obj.delete_cookie(
                                    cookie_name, path="/", domain=cookie_domain
                                )
                            # 3) 새 쿠키 설정
                            max_age = (
                                max(60, int(getattr(s, "SESSION_TTL_SECONDS", 86400)))
                                if s
                                else 86400
                            )
                            secure = (
                                bool(getattr(s, "SESSION_COOKIE_SECURE", False))
                                if s
                                else False
                            )
                            same_site = (
                                getattr(s, "SESSION_COOKIE_SAMESITE", "Lax").lower()
                                if s
                                else "lax"
                            )
                            domain = cookie_domain or None
                            # Narrow type for samesite to accepted Literal values
                            samesite_opt = None
                            try:
                                _v = same_site if isinstance(same_site, str) else ""
                                _v = _v.lower()
                                if _v in ("lax", "strict", "none"):
                                    samesite_opt = cast(
                                        Literal["lax", "strict", "none"], _v
                                    )
                            except Exception:
                                samesite_opt = None
                            response_obj.set_cookie(
                                key=cookie_name,
                                value=token,
                                max_age=max_age,
                                path="/",
                                httponly=True,
                                secure=secure,
                                samesite=samesite_opt,
                                domain=domain,
                            )
                        except Exception:
                            pass
                        return response_obj
                except Exception:
                    # 쿠키 설정 실패 시에도 원문 전달
                    pass
                return JSONResponse(content=data, status_code=resp.status_code)
            except Exception:
                # JSON 아님: 원문 전달
                return JSONResponse(
                    content={"message": content_text}, status_code=resp.status_code
                )
    except httpx.RequestError as e:
        raise HTTPException(
            status_code=502,
            detail={"error": "SSO_PROXY_FAILED", "message": str(e)},
        )


@app.post("/form-selector")
async def form_selector_endpoint(user_input: UserInput):
    try:
        # 지연 임포트: 테스트 수집 및 pydantic v2 호환성 문제 회피
        from form_selector.service import classify_and_extract_slots_for_template  # type: ignore

        result = classify_and_extract_slots_for_template(user_input)

        if "error" in result:
            error_type = result.get("error")
            if (
                error_type == "CLASSIFICATION_FAILED"
                or error_type == "TEMPLATE_NOT_FOUND"
                or error_type == "CLASSIFICATION_UNEXPECTED_ERROR"
            ):
                if error_type == "TEMPLATE_NOT_FOUND":
                    raise HTTPException(status_code=404, detail=result)
                return result
            elif error_type == "UNEXPECTED_PROCESSING_ERROR":
                raise HTTPException(status_code=500, detail=result)

        # 성공적인 결과 반환
        return result
    except HTTPException as http_exc:
        # 이미 HTTPException으로 처리된 경우 그대로 다시 발생
        raise http_exc
    except Exception as e:
        # 그 외 예측하지 못한 일반적인 서버 오류
        print(f"Unexpected server error: {e}")  # 서버 로그에 상세 오류 기록
        raise HTTPException(
            status_code=500,
            detail={
                "error": "INTERNAL_SERVER_ERROR",
                "message_to_user": "서버 내부 오류가 발생했습니다.",
            },
        )


# --- Session helpers --- #


def _extract_session_token_from_request(request: Request) -> Optional[str]:
    try:
        from form_selector.core.config import get_settings as _gs

        cookie_name = _gs().SESSION_COOKIE_NAME
        return request.cookies.get(cookie_name)
    except Exception:
        return None


@app.get("/api/session")
async def get_session(request: Request):
    token = _extract_session_token_from_request(request)
    if not token:
        return JSONResponse(
            status_code=401, content={"code": 0, "message": "NO_SESSION"}
        )
    ok, payload, err = fs_utils.verify_session_token(token)
    if not ok or not payload:
        status = 401 if err == "SESSION_EXPIRED" or err else 400
        return JSONResponse(
            status_code=status, content={"code": 0, "message": err or "INVALID"}
        )
    return {"code": 1, "message": "OK", "data": payload}


@app.api_route("/api/logout", methods=["POST", "GET"])
async def logout():
    headers = fs_utils.build_session_cookie_clear_headers()
    return JSONResponse(
        status_code=200, content={"code": 1, "message": "LOGOUT"}, headers=headers
    )


# --- 결재자 정보 조회 엔드포인트 --- #
@app.post("/approver-info", response_model=form_schema.ApproverInfoResponse)
async def approver_info_endpoint(request: form_schema.ApproverInfoRequest):
    try:
        result = get_approval_info(request)
        if result.code != 1:  # 실패 코드로 가정 (예: 0 또는 음수)
            # 서비스 함수 내부에서 HTTPException을 발생시키지 않는 경우, 여기서 처리
            # 여기서는 code=1이 성공이라고 가정하고, 그 외는 일반 오류로 처리하거나
            # service 함수가 구체적인 HTTPException을 발생시키도록 수정할 수 있음.
            # 지금은 간단히 500 오류로 처리.
            raise HTTPException(
                status_code=500,
                detail={
                    "error": "APPROVER_INFO_FAILED",
                    "message_to_user": result.message,
                    "details": result.data,  # 또는 result 전체
                },
            )
        return result
    except HTTPException as http_exc:
        raise http_exc
    except Exception as e:
        print(f"Unexpected server error in /approver-info: {e}")
        raise HTTPException(
            status_code=500,
            detail={
                "error": "INTERNAL_SERVER_ERROR",
                "message_to_user": "결재 정보를 가져오는 중 서버 내부 오류가 발생했습니다.",
            },
        )


# --- END 결재자 정보 조회 엔드포인트 --- #


# --- 외부 myLine API 직접 호출 엔드포인트 --- #
@app.post("/myLine", response_model=form_schema.ApproverInfoResponse)
async def fetch_my_line_endpoint(request: form_schema.ApproverInfoRequest):
    logging.info(
        f"외부 myLine API 직접 호출 요청: mstPid={request.mstPid}, drafterId={request.drafterId}"
    )

    api_base_url = (
        settings.APPROVAL_API_BASE_URL
        if settings and getattr(settings, "APPROVAL_API_BASE_URL", None)
        else os.getenv(
            "APPROVAL_API_BASE_URL", "https://dev-api.ntoday.kr/api/v1/epaper"
        )
    )
    endpoint = "myLine"
    url = f"{api_base_url}/{endpoint}"

    params = {"mstPid": request.mstPid, "drafterId": request.drafterId}
    headers = {"Content-Type": "application/json"}

    drafter_name = "정보 없음"  # API 응답에서 파싱하여 채울 예정
    drafter_department = "정보 없음"  # API 응답에서 파싱하여 채울 예정
    approvers_details = []
    response_message = "API 호출 중 오류 발생"
    response_code = 0  # 실패 시

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            logging.info(f"외부 myLine API 호출: POST {url} with params: {params}")
            api_response = await client.post(url, json=params, headers=headers)
            api_response.raise_for_status()  # HTTP 4xx/5xx 오류 발생 시 예외 발생

            api_response_json = api_response.json()
            logging.info(f"외부 myLine API 응답: {api_response_json}")

            # API 응답 구조에 따라 파싱 로직을 조정해야 합니다.
            # 예시: 응답이 {"code": 1, "message": "...", "data": {"drafterName": "...", "drafterDepartment": "...", "approvers": [...]}} 형태라고 가정
            if api_response_json.get("code") == 1 and "data" in api_response_json:
                api_data = api_response_json["data"]

                # 기안자 정보 파싱 (실제 API 응답 필드명으로 변경 필요)
                drafter_name = api_data.get("drafterName", drafter_name)
                drafter_department = api_data.get(
                    "drafterDepartment", drafter_department
                )

                # 결재자 목록 파싱 (실제 API 응답 필드명 및 구조로 변경 필요)
                raw_approvers = api_data.get("approvers", [])
                if isinstance(raw_approvers, list):
                    for approver_item in raw_approvers:
                        approvers_details.append(
                            form_schema.ApproverDetail(  # form_schema 사용
                                aprvPsId=approver_item.get("aprvPsId", "N/A"),
                                aprvPsNm=approver_item.get("aprvPsNm", "N/A"),
                                aprvDvTy=approver_item.get("aprvDvTy", "N/A"),
                                ordr=approver_item.get("ordr", 0),
                            )
                        )
                response_message = api_response_json.get(
                    "message", "결재 라인 조회 성공"
                )
                response_code = 1  # 성공
            else:
                response_message = api_response_json.get(
                    "message", "API에서 유효한 데이터를 반환하지 않았습니다."
                )
                logging.warning(
                    f"외부 myLine API 응답 코드 또는 데이터 형식 오류: {api_response_json}"
                )

    except httpx.HTTPStatusError as e:
        response_message = (
            f"외부 myLine API HTTP 오류: {e.response.status_code} - {e.response.text}"
        )
        logging.error(response_message)
    except httpx.RequestError as e:
        response_message = f"외부 myLine API 요청 오류: {e}"
        logging.error(response_message)
    except json.JSONDecodeError as e:  # json 임포트 필요
        response_message = f"외부 myLine API 응답 JSON 파싱 오류: {e}"
        logging.error(response_message)
    except Exception as e:
        response_message = f"외부 myLine API 처리 중 예외 발생: {str(e)}"
        logging.error(response_message, exc_info=True)

    final_data = form_schema.ApproverInfoData(
        drafterName=drafter_name,
        drafterDepartment=drafter_department,
        approvers=approvers_details,
    )

    return form_schema.ApproverInfoResponse(
        code=response_code, message=response_message, data=final_data
    )


# --- END 외부 myLine API 직접 호출 엔드포인트 --- #


# --- 2단계 변환/제출 엔드포인트는 app/api/forms.py로 이관 --- #


# FastAPI 엔트리포인트 및 라우터 정의 예정


# ================== 외부 양식 프록시 렌더링은 app/api/external_form.py로 이관 ==================
