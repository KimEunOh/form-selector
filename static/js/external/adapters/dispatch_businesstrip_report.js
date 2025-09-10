(function(){
  /*
   * 파견 및 출장 보고서 어댑터
   * - 역할: 슬롯 값 자동 채움(기간/출발지/목적/보고/비고) → 결재라인 렌더/조회
   * - 서버 연계: `form_selector/processors/dispatch_report_processor.py` 및 Legacy 변환과 호환
   * - 중요: 기간 입력(`searchStDt`, `searchEdDt`)과 id/name 매핑에 의존
   */
  // 파견/출장 보고서: 단일 필드 위주 + 기간 표시 보조
  var aliasMap = {
      start_date: ['startDate','searchStDt'],
      end_date: ['endDate','searchEdDt'],
      origin: ['origin'],
      destination: ['destination'],
      purpose: ['purpose'],
      report_details: ['reportDetails'],
      notes: ['notes']
  };
  var normalizers = {
      start_date: function(v){ return toDotsYmd(v); },
      end_date: function(v){ return toDotsYmd(v); }
  };

  // 날짜 포맷 유틸: YYYY-(MM)-(DD) → YYYY.MM.DD
  function toDotsYmd(v){
      if(v==null||v==='') return v;
      try{
          var s=String(v).trim().replace(/[\/]/g,'-').replace(/\./g,'-');
          var m=s.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
          if(!m) return v;
          var y=m[1], mo=('0'+m[2]).slice(-2), d=('0'+m[3]).slice(-2);
          return y+'.'+mo+'.'+d;
      }catch(_){ return v; }
  }

  // === 유틸리티: alias 기반 값 접근 ===
  function getIdsByKey(key){
      var ids = [];
      if(key) ids.push(String(key));
      if(aliasMap && aliasMap[key]){ try{ ids = ids.concat(aliasMap[key]); }catch(_){ } }
      return ids;
  }
  function getFirstElByIds(ids){
      if(!ids || !ids.length) return null;
      for(var i=0;i<ids.length;i++){
          var el = document.getElementById(ids[i]) || document.querySelector('[name="'+ids[i]+'"]');
          if(el) return el;
      }
      return null;
  }
  function readViaAliases(key){
      var el = getFirstElByIds(getIdsByKey(key));
      return el ? el.value : '';
  }

  // === 유틸리티: 날짜 파싱/평일 계산 ===
  function parseToDate(val){
      if(!val) return null;
      try{
          var s = String(val).trim().replace(/[\.\/]/g, '-');
          var m = s.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
          if(!m) return null;
          var y = Number(m[1]); var mo = Number(m[2]); var d = Number(m[3]);
          var dt = new Date(y, mo - 1, d);
          return isNaN(dt.getTime()) ? null : dt;
      }catch(_){ return null; }
  }
  function countBusinessDaysInclusive(st, ed){
      if(!st || !ed) return 0;
      if(ed.getTime() < st.getTime()) return 0;
      var cnt = 0;
      var cur = new Date(st.getFullYear(), st.getMonth(), st.getDate());
      while(cur.getTime() <= ed.getTime()){
          var day = cur.getDay(); // 0:Sun, 6:Sat
          if(day !== 0 && day !== 6){ cnt++; }
          cur.setDate(cur.getDate() + 1);
      }
      return cnt;
  }

  // URL 경로에서 mstPid 추출 (결재라인 조회 시 사용)
  function getPidFromPath(){ try{ var m = window.location.pathname.match(/\/master\/(\d+)/); if(m&&m[1]) return Number(m[1]); }catch(e){} return null; }

  // 입력 요소가 비어 있을 때만 값을 채우고 input/change 이벤트를 발생시킴
  function setIfEmpty(selector, value){
      try{
          var el = document.querySelector(selector);
          if(!el) return;
          var cur = (el.value==null? '' : String(el.value).trim());
          var isPlaceholder = /^\{[^}]*\}$/.test(cur) || /SLOT_NOT_FOUND/i.test(cur);
          if(cur==='' || isPlaceholder){
              el.value = value != null ? value : '';
              try{ el.dispatchEvent(new Event('input',{bubbles:true})); }catch(_){ }
              try{ el.dispatchEvent(new Event('change',{bubbles:true})); }catch(_){ }
          }
      }catch(_){ }
  }

  // 기간 필드 보강: 프로세서 계산값(duration_days) 참고해 시작/종료일만 세팅
  function ensurePeriodFields(slots){
      if(!slots) return;
      try{ console.log('[DispatchReportAdapter][DEBUG] ensurePeriodFields'); }catch(_){ }
      var sd = slots.start_date || slots.startDate || '';
      var ed = slots.end_date || slots.endDate || '';
      sd = toDotsYmd(sd);
      ed = toDotsYmd(ed);
      if(sd){ setIfEmpty('input[name="startDate"]', sd); setIfEmpty('#searchStDt', sd); }
      if(ed){ setIfEmpty('input[name="endDate"]', ed); setIfEmpty('#searchEdDt', ed); }
  }

  // 근무 일수(직접 입력) 입력칸 보강 + 슬롯 기반 자동 입력(자연어 언급 시에만) + 버튼 바인딩
  function ensureWorkDaysInput(slots){
      try{
          var rootDl = null;
          try{
              var label = document.querySelector('dt label[for="searchStDt"]');
          }catch(_){ }

          var container = null;
          if(rootDl){ try{ container = rootDl.querySelector('dd'); }catch(_){ } }
          if(!container){ container = document.querySelector('.form_area form') || document.body; }

          var existing = container.querySelector('#workDays');
          // 템플릿 버튼 클릭 핸들러 바인딩(동적 생성 없음)
          try{
              var btnExisting = container.querySelector('#workDaysBtn') ;
              if(btnExisting && !btnExisting._binded){
                  btnExisting._binded = true;
                  btnExisting.addEventListener('click', function(){
                      try{
                          var inputEl = container.querySelector('#workDays');
                          if(!inputEl) return;
                          var stRaw = readViaAliases('start_date');
                          var edRaw = readViaAliases('end_date');
                          var st = parseToDate(stRaw);
                          var ed = parseToDate(edRaw || stRaw);
                          var n = countBusinessDaysInclusive(st, ed);
                          if(n > 0){
                              inputEl.value = String(n);
                              try{ inputEl.dispatchEvent(new Event('input',{bubbles:true})); }catch(_){ }
                              try{ inputEl.dispatchEvent(new Event('change',{bubbles:true})); }catch(_){ }
                          }
                      }catch(_){ }
                  }, true);
              }
          }catch(_){ }

          // 슬롯에 자연어 기반으로 추출된 duration_days가 있을 때만 자동 입력
          try{
              var raw = null;
              if(slots){ raw = (slots.work_days || slots.workDays || slots.duration_days || slots.durationDays || null); }
              var val = '';
              if(raw != null && String(raw).trim() !== ''){
                  var n = parseInt(String(raw).trim(), 10);
                  if(!isFinite(n) || isNaN(n)){
                      // 숫자 변환 실패 시 그대로 두기(서버/다른 레이어에서 자연어 파싱되어 올 수 있음)
                  }else{
                      val = n;
                  }
              }
              if(existing && (existing.value==null || String(existing.value).trim()==='')){
                  existing.value = val;
                  try{ existing.dispatchEvent(new Event('input',{bubbles:true})); }catch(_){ }
                  try{ existing.dispatchEvent(new Event('change',{bubbles:true})); }catch(_){ }
              }
          }catch(_){ }
      }catch(_){ }
  }

  // 부트스트랩: 슬롯 채움 → 결재라인 렌더/조회 → UI 리이니셜라이즈
  async function bootstrap(slots, approverInfo){
      try{ console.log('[DispatchReportAdapter][DEBUG] bootstrap start'); }catch(_){ }
      if(window.ExternalSlots && window.ExternalSlots.fillSlots){
          window.ExternalSlots.fillSlots({ slots: slots||{}, aliasMap: aliasMap, normalizers: normalizers });
          setTimeout(function(){ window.ExternalSlots.fillSlots({ slots: slots||{}, aliasMap: aliasMap, normalizers: normalizers }); }, 200);
          setTimeout(function(){ window.ExternalSlots.fillSlots({ slots: slots||{}, aliasMap: aliasMap, normalizers: normalizers }); }, 800);
      }

      // 기간 필드(시작/종료일) 보강
      try{ ensurePeriodFields(slots||{}); }catch(_){ }

      // 근무 일수(직접 입력) 입력칸 보강 + 슬롯 기반 자동입력(언급 시에만)
      try{ ensureWorkDaysInput(slots||{}); }catch(_){ }

      if(window.ApproverIntegration){
          window.ApproverIntegration.renderApprovalLine(approverInfo||{});
          if(!approverInfo || !approverInfo.approvers || !approverInfo.approvers.length){
              var pid = (slots && (slots.mst_pid || slots.mstPid)) || getPidFromPath();
              var drafterId = (slots && (slots.drafter_id || slots.drafterId)) || null;
              if(pid && window.ApproverIntegration.fetchApproverInfo){
                  var info = await window.ApproverIntegration.fetchApproverInfo({ mstPid: pid, drafterId: drafterId });
                  if(info){ window.ApproverIntegration.renderApprovalLine(info); }
              }
          }
      }

      try{ if(window.UIReinit && window.UIReinit.schedule){ window.UIReinit.schedule(); } }catch(_){ }
  }

  window.DispatchBusinesstripReportAdapter = { bootstrap: bootstrap };
})();


