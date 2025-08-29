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
  var normalizers = {};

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

  // 기간 필드와 뱃지(총 일수)를 보강: 프로세서 계산값(duration_days)만 사용
  function ensurePeriodFields(slots){
    if(!slots) return;
    try{ console.log('[DispatchReportAdapter][DEBUG] ensurePeriodFields'); }catch(_){ }
    var sd = slots.start_date || slots.startDate || '';
    var ed = slots.end_date || slots.endDate || '';
    if(sd){ setIfEmpty('input[name="startDate"]', sd); setIfEmpty('#searchStDt', sd); }
    if(ed){ setIfEmpty('input[name="endDate"]', ed); setIfEmpty('#searchEdDt', ed); }

    try{
      var raw = (slots.duration_days != null) ? String(slots.duration_days).trim() : '';
      var days = raw === '' ? 0 : (parseInt(raw, 10) || 0);
      var dtLabel = document.querySelector('dt label[for="searchStDt"]');
      if(dtLabel){
        var dt = dtLabel.closest('dt');
        if(dt){
          var badge = dt.querySelector('.badge');
          if(badge){ badge.textContent = '총 일수 : ' + (days || 0); }
        }
      }
    }catch(_){ }
  }

  // 시작/종료일 입력 변화에 따른 총 일수(포함 계산) 동적 갱신
  function bindDynamicDaysBadge(){
    try{
      if(window._DispatchDaysBadgeBound) return;
      window._DispatchDaysBadgeBound = true;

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
      function daysDiffInclusive(st, ed){
        if(!st || !ed) return 0;
        var ms = ed.getTime() - st.getTime();
        if(ms < 0) return 0;
        return Math.floor(ms / 86400000) + 1; // 포함 일수
      }
      function setBadge(days){
        try{
          var dtLabel = document.querySelector('dt label[for="searchStDt"]');
          if(!dtLabel) return;
          var dt = dtLabel.closest('dt');
          if(!dt) return;
          var badge = dt.querySelector('.badge');
          if(badge){ badge.textContent = '총 일수 : ' + (days || 0); }
        }catch(_){ }
      }
      function updateDaysBadge(){
        try{
          var stRaw = readViaAliases('start_date');
          var edRaw = readViaAliases('end_date');
          if(!stRaw && !edRaw) return;
          var st = parseToDate(stRaw);
          var ed = parseToDate(edRaw || stRaw);
          var n = daysDiffInclusive(st, ed);
          setBadge(n);
        }catch(_){ }
      }

      // 이벤트 바인딩 및 폴링으로 안정적으로 갱신
      var bindTargets = [];
      getIdsByKey('start_date').concat(getIdsByKey('end_date')).forEach(function(id){ if(bindTargets.indexOf(id)<0) bindTargets.push(id); });
      bindTargets.forEach(function(id){
        var el = document.getElementById(id) || document.querySelector('[name="'+id+'"]');
        if(!el) return;
        try{ el.addEventListener('change', updateDaysBadge, true); }catch(_){ }
        try{ el.addEventListener('input', updateDaysBadge, true); }catch(_){ }
        try{ el.addEventListener('blur', updateDaysBadge, true); }catch(_){ }
        try{ el.addEventListener('keyup', updateDaysBadge, true); }catch(_){ }
        try{ el.addEventListener('mouseup', function(){ setTimeout(updateDaysBadge, 0); setTimeout(updateDaysBadge, 120); }, true); }catch(_){ }
      });
      try{ document.addEventListener('click', function(){ setTimeout(updateDaysBadge, 0); setTimeout(updateDaysBadge, 150); }, true); }catch(_){ }

      try{
        var _last = { st:'', ed:'' };
        if(!window._DispatchDaysBadgePoll){
          window._DispatchDaysBadgePoll = setInterval(function(){
            try{
              var cur = { st:(readViaAliases('start_date')||''), ed:(readViaAliases('end_date')||'') };
              if(cur.st!==_last.st || cur.ed!==_last.ed){ _last = cur; updateDaysBadge(); }
            }catch(_){ }
          }, 300);
        }
      }catch(_){ }

      // 초기 즉시 갱신 및 지연 재시도
      updateDaysBadge();
      setTimeout(updateDaysBadge, 200);
      setTimeout(updateDaysBadge, 800);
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

    // 기간/총일수 표시 보강 (서버 계산값 사용)
    try{ ensurePeriodFields(slots||{}); }catch(_){ }

    // 시작/종료일 변경 시 총 일수 동적 갱신
    try{ bindDynamicDaysBadge(); }catch(_){ }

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


