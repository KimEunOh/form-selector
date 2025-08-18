## 코드베이스 평가 보고서 (2025-08-18)

### 개요
- 본 문서는 현 코드베이스의 구조/품질을 점검하고, 운영 가이드(외부 템플릿 + FORM_CONFIGS) 준수 여부와 기술 부채 개선 방향을 제시합니다.
- 평가 기준: 아키텍처 일관성, 유지보수성, 테스트 커버리지, 배포 안정성, 보안/운영성.

### 아키텍처 적합성 (외부 URL + FORM_CONFIGS)
- 외부 템플릿 서버(`/api/v1/o/form/master/{mstPid}`)를 iframe 형태로 로딩하고, `<head>`에 공통 CSS/JS와 `window.__FORM_SUBMIT_BASE__`를 주입하는 흐름이 구현되어 있습니다.
- `form_selector/form_configs.py`에서 `FormConfig` + `build_rest_template_url()`로 모든 양식 URL을 환경변수 `FORM_TEMPLATE_BASE_URL` 기반으로 일원화하였고, `mstPid`/`english_id`/`items_config`도 중앙 관리합니다.
- `app/api/external_form.py`는 외부 문서 페치 실패 시 `templates/publishing`(또는 `templates/legacy/publishing`) 폴백을 수행하고, 어댑터/공통 스크립트/스타일을 `<head>`에 주입합니다.
- CORS/정적 자원(`/ui`) 마운트와 폰트 CDN 리다이렉트 등 운영 편의를 위한 세부 설정이 반영되어 있습니다.

### 핵심 강점
- 설정 일원화: `core/config.py` + `FORM_CONFIGS` 설계로 무코드 운영 전환이 수월합니다.
- 폴백 전략: 외부 템플릿 장애 시 로컬 퍼블리싱 HTML로 안전하게 폴백하여 UX 저하를 최소화합니다.
- 레거시 가시성: `tools/legacy_scanner.py` + 테스트로 레거시 잔존을 탐지·보고할 수 있습니다.
- 주입 자산 표준화: 공통 CSS/JS, `__FORM_SUBMIT_BASE__`, 어댑터 로딩 순서가 일정합니다.

### 주요 개선 필요
1) 중복/이원화
   - `external-form` 렌더링 로직이 `main.py`와 `app/api/external_form.py` 양쪽에 존재. 장기적으로 단일 라우터로 수렴하고, 유틸(베이스/자산/데이터 주입)만 공용 모듈로 분리 필요.
   - `MSTPID_TO_PUBLISHING_FILENAME` 매핑이 파일별로 분산. 공용 상수/헬퍼 모듈로 일원화 필요.

2) 서비스 모듈 품질
   - `form_selector/service.py`가 대형(1600+ 라인)이며 중복 임포트와 유틸 중복 정의가 존재. 프로세서 계층으로 위임 후 서비스 층을 슬림하게 정리 필요.

3) 어댑터 부트스트랩 일관성
   - `_build_fill_script()`가 일부 폼만 직접 핸들. 실제 부트스트랩은 `static/js/external/adapters/adapter_bootstrap.js`를 단일 진입점으로 삼고, 서버 측 스크립트는 완전 위임하거나 전체 폼 케이스를 포괄하도록 확장 필요.

4) HTML 주입 견고성
   - `<head>`/`</body>` 문자열 탐지 기반 삽입은 변형된 마크업에서 엣지 케이스. 정규식 보강 또는 HTML 파서(`selectolax`/`lxml`) 도입 검토.

5) 테스트 공백
   - 미커버: `/api/submit-form` 성공/에러, `/approver-info`/`/myLine`, 퍼블리싱 렌더(`/publishing`/`/publishing-render`), 모든 어댑터의 데이터 주입/제출 플로우, 프로세서별 슬롯 변환 로직.

6) 버전 고정/호환성
   - `requirements.txt` 다수 미고정. LangChain/Pydantic/Starlette/HTTPX 호환성 이슈 위험.

7) 보안/운영 헤더
   - CSP/Referrer-Policy/프레임 정책 등 보안 헤더 도입 필요. 현재는 기본값 중심.

### 권장 개선 순서 (Actionable)
1. 중복 제거/모듈화
   - `external-form` 라우팅: `app/api/external_form.py`만 유지 → `main.py` 동명 엔드포인트 제거.
   - 퍼블리싱 파일명 매핑/주입 유틸: `form_selector/utils_html.py`(신규)로 이전하여 라우터 간 공유.

2. 버전 핀 및 CI 게이트
   - FastAPI/Starlette/Pydantic/HTTPX/LangChain 세트를 호환 매트릭스로 핀.
   - CI에 `pytest -q` + 레거시 스캐너 실행. 레거시 잔존(폴백 디렉토리 외) 시 실패.

3. 테스트 보강
   - 외부 제출(`/api/submit-form`)의 200/4xx/5xx 경로를 httpx 모킹으로 검증.
   - 결재 정보(`/approver-info`, `/myLine`) 정상/실패 응답 파싱 테스트.
   - 폼별 어댑터 부트스트랩: `window.__FORM_SLOTS__`/`__APPROVER_INFO__` 주입 후 동작 확인.
   - 프로세서 단위: 입력 → 슬롯 변환 → 템플릿 치환 핵심 케이스.

4. 서비스 레이어 슬림화
   - `service.py`의 중복 임포트/내부 유틸 제거, 프로세서·컨버터로 위임, 공용 변환은 `converters/`로 이동.

5. HTML 주입 유틸 고도화
   - `<base>` 삽입/헤드 자산 주입/데이터 삽입을 함수 단위로 재사용화. 파서 도입 시 안전성 확보.

6. 보안 헤더 도입
   - 최소 CSP(스크립트/스타일 self + 필요한 CDN 호스트), Referrer-Policy, `frame-ancestors` 설정.

### 테스트 보강 계획 (샘플)
- API
  - `/api/convert-form-to-payload`: 정상/에러 입력 검증.
  - `/api/submit-form`: 200(정상), 4xx/5xx(상세 메시지 매핑) 케이스 모킹.
  - `/approver-info`, `/myLine`: 파싱/필드 매핑/에러 경계 테스트.
- 렌더/주입
  - `/external-form`: 외부 성공/네트워크 실패 폴백, `<base>`/헤드 자산/전역 슬롯/부트스트랩 삽입 검증.
  - `/publishing-render`, `/api/v1/o/form/master/{pid}`: 파일 존재/비존재, 주입 결과 테스트.
- 프로세서
  - 각 폼 타입의 변환 로직(날짜/목록 키/케이스 변환)과 템플릿 치환.

### 버전 고정 및 CI 권장 스펙
- 예시(실 환경에 맞춰 조정):
  - fastapi==0.115.x, starlette==0.38.x, pydantic==2.8.x, httpx==0.27.x
  - langchain==0.2.x, langchain-openai==0.1.x, langchain-community==0.2.x
  - pytest>=8.2, python-dotenv>=1.0, python-dateutil>=2.9
- CI 단계: 설치 → 린트(선택) → 테스트 → 레거시 스캐너 → 빌드/패키징.

### 보안·운영 고려사항
- CORS: 개발 편의의 `null` 오리진 허용은 운영에서 제거 권장, 허용 오리진을 환경별 화이트리스트로 제한.
- CSP: 외부 CDN(예: jsDelivr) 사용을 명시하고 인라인 스크립트 최소화.
- 로깅: 외부 API 요청/응답(민감정보 제외)과 폴백 경로를 구조화 로그로 수집.

### 리스크와 롤백 전략
- 리스크
  - 버전 드리프트로 LangChain/Pydantic/Starlette 호환성 붕괴 가능.
  - 외부 폼 렌더 중복 구현으로 불일치 회귀 버그 가능.
  - 문자열 기반 주입에서 마크업 변형 시 깨짐 가능.
- 롤백
  - 레거시 폴더 활성화 및 로컬 퍼블리싱 라우트 임시 사용.
  - `FORM_TEMPLATE_BASE_URL` 원복.
  - CI 스캐너 임시 예외 적용(한시적).

### 작업 체크리스트
- [ ] `external-form` 라우트 단일화(`app/api/external_form.py` 유지, `main.py` 제거)
- [ ] 퍼블리싱 파일명 매핑/주입 유틸 공용화(`form_selector/utils_html.py` 신설)
- [ ] `service.py` 슬림화(중복 임포트/유틸 제거, 위임 강화)
- [ ] 버전 핀 업데이트 및 `requirements.txt` 정리
- [ ] 테스트 보강(상기 API/렌더/프로세서 유닛·통합)
- [ ] 보안 헤더 추가 및 CORS 운영 설정 강화
- [ ] CI 파이프라인: 레거시 스캐너 + 테스트 연동

### 변경 영향 및 기대 효과
- 중복 제거로 회귀 리스크와 유지보수 비용이 감소합니다.
- 버전 고정과 테스트 보강으로 배포 안정성이 향상됩니다.
- 보안 헤더/CORS 강화로 운영 환경의 보안 수준이 개선됩니다.

### 부록: 참조 경로
- 설정: `form_selector/core/config.py`, `form_selector/form_configs.py`
- 외부 렌더: `app/api/external_form.py`
- 엔트리포인트: `main.py`
- 서비스: `form_selector/service.py`
- 정적/어댑터: `static/js/external/**`
- 퍼블리싱: `templates/publishing/**`, `templates/legacy/publishing/**`
- 레거시 스캐너: `tools/legacy_scanner.py`
- 테스트: `tests/**`


