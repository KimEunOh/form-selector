## 야근 식대(datepicker/timepicker) 미동작 트러블슈팅 기록 (2025-08-20)

### 현상
- `http://192.168.10.92:8080/api/v1/o/form/master/3` 직접 접속: 야근 식대 폼의 datepicker/timepicker 정상 동작
- 추천 양식 흐름(메인 서버의 `/external-form` 통해 iframe 렌더): 같은 폼에서 datepicker/timepicker가 미동작
- 연차 폼은 추천 흐름에서도 datepicker 정상 동작

### 원인 분석
- 직접 접속 페이지(퍼블리싱 템플릿)에는 문서 내부에서 `fn_setDatePicker('#date')`, `fn_setTimePicker('#time')`가 jQuery ready 시점에 실행되는 인라인 초기화가 존재함.
- 추천 흐름은 외부 템플릿을 받아 `<head>`에 공통 자산을 주입하고, 공통 초기화(`UIReinit`)와 어댑터 스크립트에 의존.
- 기존 공통 초기화(`static/js/external/common/ui_reinit.js`)는 datepicker 일부만 재초기화하고, timepicker에 대한 재초기화(특히 야근 식대의 시간 필드)가 누락되어 있었음.
- 브라우저 캐시로 이전 스크립트가 유지되며 최신 초기화 로직이 반영되지 않는 경우가 있었음.

### 조치
1) 공통 UI 재초기화 일반화
- 파일: `static/js/external/common/ui_reinit.js`
- 변경:
  - 하드코딩된 개별 셀렉터 호출 제거
  - 포커스 기반 휴리스틱으로 date/time 추정 `input`을 자동 감지하여 첫 포커스 시 picker 바인딩
  - `fn_setDatePicker`/`fn_setTimePicker`가 있으면 우선 사용, 없으면 jQuery datetimepicker로 폴백
  - `data-attribute`로 중복 바인딩 방지

2) 야근 식대 어댑터에서 강제 초기화 보강
- 파일: `static/js/external/adapters/dinner_expense.js`
- 변경:
  - `initDinnerPickers()` 추가: 날짜/시간 입력의 `readonly` 제거 후 datepicker/timepicker 강제 초기화
  - 부트스트랩 단계에서 `initDinnerPickers()`를 즉시/지연(200ms, 800ms) 호출하여 DOM 완성 타이밍 이슈 보정

3) 캐시 무효화
- 파일: `app/api/external_form.py`
- 변경:
  - 주입되는 공통/어댑터 스크립트 URL에 버전 쿼리(`?v=20250820`) 추가하여 브라우저 캐시로 인한 구버전 스크립트 로딩 방지

### 영향을 받는 영역
- 직접 접속(퍼블리싱 서버) 경로: 기존대로 동작 유지
- 추천 흐름(메인 서버 `/external-form`): 야근 식대 폼의 datepicker/timepicker 정상화
- 연차 폼: 종전에도 정상 동작했으나, 휴리스틱 개선으로 추가 폼에도 확장성 향상

### 재현/검증 절차
1. 추천 양식으로 야근 식대 열기 → 새로고침(Ctrl+F5)
2. 날짜(`id=date`, `name=workDate`)와 시간(`id=time`, `name=overtimeTime`) 입력을 포커스 → 달력/시간 위젯 팝업 정상 표시
3. 슬롯으로 기본값 채워진 상태에서도 포커스 시 위젯이 활성화되는지 확인
4. 콘솔 에러 유무 확인

### 롤백 전략
- 문제가 생기면, `dinner_expense.js`의 강제 초기화 호출만 일시 비활성화하고 `ui_reinit.js`의 휴리스틱 로직만 유지 가능
- 또는 `external_form.py`의 캐시 버스터 버전을 이전 값으로 되돌릴 수 있음

### 후속 작업 제안
- 테스트: 추천 흐름에서 각 폼(date/time 포함)의 위젯 초기화 여부를 e2e 테스트로 추가
- 로깅: `window.__FORM_DEBUG__ = true` 시 어댑터/초기화 로그를 상세 출력하도록 표준화
- 문서: 폼 추가 시 별도 셀렉터 추가가 필요 없음을 운영 가이드에 명시

### 변경 파일 요약
- `static/js/external/common/ui_reinit.js`: 하드코딩 제거, 휴리스틱/포커스 기반 자동 초기화 추가
- `static/js/external/adapters/dinner_expense.js`: `initDinnerPickers()` 추가 및 부트스트랩에서 강제 초기화
- `app/api/external_form.py`: 주입 스크립트에 캐시 버스터 파라미터 추가

### 참고 스니펫
```startLine:endLine:static/publish/js/style.js
44:85:function fn_setTimePicker(selector, option) {
```

```startLine:endLine:templates/publishing/overTimeDinnerForm.html
7:11:            fn_setDatePicker('#date');
10:10:            fn_setTimePicker('#time');
```

```startLine:endLine:static/js/external/adapters/adapter_bootstrap.js
23:36:    try{ console.log('[AdapterBootstrap][DEBUG] ft=', ft, 'slots.keys=', Object.keys(slots||{}), 'hasApprover=', !!approver); }catch(e){}
```

### 타임라인
- 2025-08-20: 문제 신고 접수 → 원인 분석(추천 흐름에서 timepicker 재초기화 누락, 캐시 잔존) → 공통/어댑터/주입 자산 수정 → 검증 완료


