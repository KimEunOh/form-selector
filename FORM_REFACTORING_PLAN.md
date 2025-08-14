## eform-form-selector 리팩토링 계획서

### 배경 및 목표

- **배경**: 외부 템플릿(iframe) 주입과 양식 변환/제출 흐름이 하나의 파일과 하드코딩에 의존. 테스트에서 기대하는 `/api/*` 접두 경로와 실제 구현이 불일치.
- **목표**:
  - 라우팅 접두(`/api`) 일원화로 테스트·호환성 확보
  - 외부 템플릿 렌더(`/external-form`)를 모듈화하여 설정 기반 주입(자산/부트스트랩)으로 전환
  - 설정 접근을 `get_settings()` 단일 소스로 통일, 하드코딩 제거
  - 변환/프로세서/승인 조회 책임 분리로 가독성·테스트 용이성 향상
  - 레거시 자산 완전 격리 및 스캐너/CI 게이트 유지

### 현재 상태 요약(핵심 이슈)

- **라우트 불일치**: 테스트는 `POST /api/convert-form-to-payload` 호출, 실제는 `POST /convert-form-to-payload` 구현
- **대형 모듈**: `form_selector/service.py` 1,600+ 라인, 중복 import 및 관심사 과다 포함
- **외부 템플릿 주입 하드코딩**: `/external-form`의 head 자산 경로가 코드에 고정, 설정화 필요
- **JS-서버 스키마 동기화**: `static/js/external/common/submit.js`의 PID 매핑·키 규약이 서버 변환과 중복
- **구성 누락**: `resignation_letter` PID(10)가 JS엔 있으나 `FORM_CONFIGS`에는 없음

### 변경 범위

- API 라우터 분리 및 접두 적용, 기존 비접두 경로는 일시 리다이렉트 또는 제거
- 외부 템플릿 렌더링 로직을 전용 모듈로 분리하고 자산/부트스트랩 주입을 설정화
- 설정 키 확장과 `os.getenv` 직접 사용 제거
- 서비스 계층을 하위 모듈로 세분화(분류/슬롯추출/채우기/변환/승인)
- `FORM_CONFIGS` 정합화(누락 양식 추가, `items_config` 검증)
- 테스트 보강 및 레거시 스캐너 유지

### 상세 설계

#### 1) API 라우팅 일관화 및 테스트 정합성

- `app/api/forms.py` 신규: `APIRouter(prefix="/api")`
  - POST `/api/convert-form-to-payload` → 기존 구현 이관
  - POST `/api/submit-form` → 기존 구현 이관
  - POST `/api/approver-info` → 기존 구현 이관
  - POST `/api/myLine` → 기존 구현 이관
- `main.py`는 라우터 include 및 정적 마운트/CORS만 유지
- 필요시 `/convert-form-to-payload` 등 기존 경로는 302 리다이렉트로 한시 호환

예시(요약):

```python
from fastapi import APIRouter, HTTPException, Depends
from form_selector.service import convert_form_data_to_api_payload
from form_selector.core.config import get_settings

router = APIRouter(prefix="/api")

@router.post("/convert-form-to-payload")
async def convert_form_to_payload(request: dict, settings=Depends(get_settings)):
    form_type = request.get("form_type")
    form_data = request.get("form_data")
    if not form_type or not form_data:
        raise HTTPException(status_code=400, detail={"error":"MISSING_DATA"})
    payload = convert_form_data_to_api_payload(form_type, form_data)
    return {"success": True, "form_type": form_type, "api_payload": payload}
```

#### 2) 외부 템플릿 렌더링 모듈화

- `app/api/external_form.py` 신규:
  - `_inject_base_href(html, base_href)`
  - `_build_head_assets(settings)`
  - `_build_fill_script(slots, approver_info)`
  - `POST /external-form` 구현(현 로직 이관, 예외/로깅 표준화)
- head 자산 경로는 설정으로 관리:
  - `PUBLISH_ASSETS_PREFIX`(기본 `/ui/publish`)
  - `EXTERNAL_ADAPTERS`(어댑터 스크립트 경로 배열)
- `window.__FORM_SUBMIT_BASE__`는 `get_settings().SUBMIT_API_BASE_URL`만 사용
- 폴백: 외부 fetch 실패 시 로컬 퍼블리싱 템플릿 사용 유지

#### 3) 설정 일원화 및 확장

- 모든 `os.getenv` 직접 호출 제거 → `get_settings()` 사용으로 통일
- `form_selector/core/config.py` 확장:
  - `PUBLISH_ASSETS_PREFIX: str = "/ui/publish"`
  - `EXTERNAL_ADAPTERS: List[str] = ["/ui/js/external/adapters/annual_leave.js", ...]`
- CORS 기본값/목록은 `.env` `ALLOWED_CORS_ORIGINS`을 단일 소스로

#### 4) 서비스 계층 분리

- `form_selector/service/` 하위로 세분화:
  - `classification.py`: LLM 분류 체인
  - `slot_extraction.py`: 슬롯 추출 체인
  - `rendering.py`: `fill_slots_in_template` 및 프로세서 연동
  - `conversion.py`: `convert_form_data_to_api_payload`
  - `approval.py`: `get_approval_info` 외부 호출
- 기존 `service.py`는 퍼사드로 얇게 유지 및 하위 모듈 호출

#### 5) `FORM_CONFIGS` 정합화

- `form_selector/form_configs.py`:
  - 누락 항목 추가: `"사직서"`(예: `mstPid=10`, `english_id="resignation_letter"`, `is_external_template=True`)
  - `html_template_path=build_rest_template_url(mstPid)` 일원화 확인
  - `items_config` 키(`list_key`, `date_key`) 점검 및 프론트 어댑터와 일치 검증

#### 6) 어댑터/부트스트랩 동기화

- 서버가 슬롯에 항상 `form_type`/`mstPid`를 주입 → 어댑터는 슬록 우선, 경로 히유리스틱은 보조
- `static/js/external/common/submit.js`의 PID→form_type 매핑은 폴백용으로만 유지

#### 7) 레거시 완전 격리 및 스캐너 유지

- 레거시 경로:
  - `templates/legacy/**`
  - `static/js/legacy/**`
- CI 스캐너(`tools/legacy_scanner.py`)로 레거시 외 사용 시 실패 처리
- README에 폴백 사용 가이드 및 비상 시나리오 명시

#### 8) 예외/로깅/보안

- 에러 응답 스키마 표준화: `{ error, message, details? }`
- `httpx` 타임아웃/재시도 파라미터 상수화, 중앙 설정으로 노출
- iframe `sandbox` 정책 재검토(현: `allow-scripts allow-same-origin allow-forms allow-modals`)

### API 변경 요약

- 신규 접두: 모든 내부 API는 `/api/*`
- 이관 대상:
  - `POST /convert-form-to-payload` → `POST /api/convert-form-to-payload`
  - `POST /submit-form` → `POST /api/submit-form`
  - `POST /approver-info` → `POST /api/approver-info`
  - `POST /myLine` → `POST /api/myLine`
- `/external-form`는 유지(동일 오리진 렌더 프록시)

### 테스트 전략

- 라우터
  - `/api/convert-form-to-payload`: 200 정상, 400 유효성 실패
  - `/api/submit-form`: 외부 API 모킹으로 200·502·503 케이스
- 외부 템플릿 렌더
  - 성공: head 자산/`window.__FORM_SUBMIT_BASE__`/어댑터 스크립트 포함 문자열 검증
  - 실패: 로컬 퍼블리싱 폴백 렌더 확인
- 변환
  - 각 폼 최소 입력 → 유효 페이로드 생성, `items_config`·문자열 JSON 배열 파싱 검증
- 승인 조회
  - 성공/실패/타임아웃 모킹 및 응답 스키마 검증
- 레거시 스캐너
  - 레거시 외 사용 검출 시 실패

### 환경 변수/설정 체크리스트

- `.env`
  - `FORM_TEMPLATE_BASE_URL` → 외부 템플릿 서버 베이스(예: `http://localhost:8080`)
  - `SUBMIT_API_BASE_URL` → 제출 API 베이스(예: `http://localhost:8000`)
  - `APPROVAL_API_BASE_URL` → 전자결재 API(예: `https://dev-api.ntoday.kr/api/v1/epaper`)
  - `ALLOWED_CORS_ORIGINS` → 외부 오리진 추가

### 타임라인(권장)

- 주차 1: 라우팅 이관(+테스트), 설정 일원화, 최소 위험 배포
- 주차 2: 외부 템플릿 모듈화, head 주입 설정화, 어댑터 동기화
- 주차 3: 서비스 계층 분리, 추가 테스트, 레거시 스캐너 CI 연동 강화

### 수용 기준(AC) / 완료 정의(DoD)

- 테스트 전부 통과(`tests/**` + 신규 테스트)
- `/api/*` 경로로 모든 내부 호출 정상 동작, 기존 비접두 경로 제거 또는 리다이렉트 동작 확인
- `/external-form`이 외부 HTML에 공통 자산/부트스트랩/`__FORM_SUBMIT_BASE__`를 주입
- `.env` 변경만으로 외부 템플릿 서버 전환 가능
- `FORM_CONFIGS`와 프론트 어댑터(`static/js/external/adapters/*`)의 `english_id` 매칭 확인
- 레거시 스캐너가 레거시 외 사용 시 빌드 실패 유발

### 위험 및 롤백

- 위험
  - 외부 템플릿 서버 장애 → iframe 로드 실패
  - CORS 누락 → 브라우저 차단
  - 어댑터/스키마 불일치 → 제출 실패
- 롤백
  - 레거시 폴더 활성화 및 로컬 경로 임시 사용
  - `.env`의 `FORM_TEMPLATE_BASE_URL` 이전값 복원
  - CI 스캐너 일시 예외 적용

### 참고

- 운영 가이드: `.cursor/rules/FORM_TEMPLATES_GUIDE.mdc`
- 설정: `form_selector/core/config.py`
- 폼 설정: `form_selector/form_configs.py`
- 외부 폼 어댑터: `static/js/external/adapters/*`


