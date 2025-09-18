(function(){
  var SUBMIT_BASE = '';
  try{ SUBMIT_BASE = String(window.__FORM_SUBMIT_BASE__ || '').replace(/\/$/, ''); }catch(e){}
  // 폴백: 주입이 실패했다면 부모 창의 오리진(메인 FastAPI 서버)을 사용
  try{
    if(!SUBMIT_BASE && window.parent && window.parent.location && window.parent.location.origin){
      SUBMIT_BASE = String(window.parent.location.origin).replace(/\/$/, '');
    }
  }catch(_){ }
  // 프로토콜 누락 시 자동 보정 (예: 192.168.10.92:8000 → http://192.168.10.92:8000)
  try{
    if(SUBMIT_BASE && !/^[a-zA-Z][a-zA-Z0-9+.-]*:\/\//.test(SUBMIT_BASE)){
      var proto = (window.parent && window.parent.location && window.parent.location.protocol) || window.location.protocol || 'http:';
      SUBMIT_BASE = proto + '//' + SUBMIT_BASE.replace(/^\/\//,'');
    }
  }catch(_){ }
  try{ console.log('[FormSubmit][DEBUG] SUBMIT_BASE=', SUBMIT_BASE, 'location.origin=', window.location.origin); }catch(_){ }
  function getQueryParam(name){
    try{ var url = new URL(window.location.href); return url.searchParams.get(name); }catch(e){ return null; }
  }

  function getMstPid(){
    try{
      var fromGlobal = (typeof window.__MSTPID__ !== 'undefined' && window.__MSTPID__!=null) ? Number(window.__MSTPID__) : null;
      if(fromGlobal) return Number(fromGlobal);
      var fromSlots = (window.__FORM_SLOTS__ && (window.__FORM_SLOTS__.mst_pid || window.__FORM_SLOTS__.mstPid)) || null;
      if(fromSlots) return Number(fromSlots);
      var m = window.location.pathname.match(/\/master\/(\d+)/);
      if(m && m[1]) return Number(m[1]);
      var qp = getQueryParam('mstPid') || getQueryParam('pid');
      if(qp) return Number(qp);
    }catch(e){}
    return null;
  }

  function extractDrafterIdFromDom(){
    try{
      var el = document.querySelector('#drafterName, .approval_line .draft .name');
      if(!el) return null;
      var txt = (el.textContent || '').trim();
      var m = txt.match(/(\d{4,})/); // 숫자 ID 추출
      return m && m[1] ? m[1] : null;
    }catch(e){ return null; }
  }

  var PID_TO_FORM_TYPE = {
    1: 'annual_leave',
    3: 'dinner_expense',
    4: 'transportation_expense',
    5: 'dispatch_businesstrip_report',
    6: 'inventory_purchase_report',
    7: 'purchase_approval_form',
    8: 'personal_expense_report',
    9: 'corporate_card_statement',
    10: 'resignation_letter'
  };

  function getFormType(){
    var pid = getMstPid();
    if(pid && PID_TO_FORM_TYPE[pid]) return PID_TO_FORM_TYPE[pid];
    // fallback: 사용자가 슬롯에 english_id를 전달한 경우
    try{ if(window.__FORM_SLOTS__ && window.__FORM_SLOTS__.form_type){ return String(window.__FORM_SLOTS__.form_type); } }catch(e){}
    return null;
  }

  function serializeForm(form){
    var data = {};
    if(!form) return data;
    var elements = form.querySelectorAll('input, select, textarea');
    elements.forEach(function(el){
      if(!el.name && !el.id) return;
      var key = el.name || el.id;
      var value = null;
      if(el.tagName === 'SELECT'){
        if(el.multiple){
          value = Array.from(el.selectedOptions).map(function(o){ return o.value; });
        } else {
          value = el.value;
        }
      } else if (el.type === 'checkbox'){
        if(!data.hasOwnProperty(key)) data[key] = [];
        if(el.checked) data[key].push(el.value || true);
        return; // 조기 반환으로 아래 공통 처리 스킵
      } else if (el.type === 'radio'){
        if(el.checked){ value = el.value; } else { return; }
      } else {
        value = el.value;
      }

      if(data.hasOwnProperty(key)){
        // 동일 name이 여러 개인 경우 배열로 누적
        if(Array.isArray(data[key])){ data[key].push(value); }
        else { data[key] = [data[key], value]; }
      } else {
        data[key] = value;
      }
    });
    // 날짜 필드 정규화: 화면 표시는 YYYY.MM.DD지만, 전송은 YYYY-MM-DD로 통일
    try{
      function looksLikeDateKey(k){
        if(!k) return false;
        var s = String(k).toLowerCase();
        return /(date|ymd|startdate|enddate|searchstdt|searcheddt|fromdate|todate)$/.test(s);
      }
      function toHyphenYmd(v){
        if(v == null || v === '') return v;
        try{
          var s = String(v).trim();
          s = s.replace(/[\.\/]/g,'-');
          var m = s.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
          if(!m) return v;
          var y = m[1]; var mo = ('0'+m[2]).slice(-2); var d = ('0'+m[3]).slice(-2);
          return y + '-' + mo + '-' + d;
        }catch(_){ return v; }
      }
      Object.keys(data).forEach(function(k){
        if(looksLikeDateKey(k)){
          var val = data[k];
          if(Array.isArray(val)){
            data[k] = val.map(toHyphenYmd);
          }else{
            data[k] = toHyphenYmd(val);
          }
        }
      });
    }catch(_){ }
    return data;
  }

  async function submitFormData(opts){
    var form = opts && opts.form ? opts.form : (document.querySelector('.form_area form') || document.querySelector('form'));
    if(!form){ alert('제출할 폼을 찾지 못했습니다.'); return; }

    var formType = getFormType();
    if(!formType){ alert('폼 종류를 확인할 수 없습니다. (mstPid 누락)'); return; }

    var formData = serializeForm(form);
    try{
      // 0) 첨부 필수 가드: 부모에게 보장 요청 후 대기
      async function ensureAttachmentsIfRequired(){
        try{
          // 정책은 간단히: 첨부가 비어 있고 부모가 있으면 요청
          var hasParent = !!(window.parent && window.parent !== window);
          var existing = (Array.isArray(window.__ATTACHMENTS__) && window.__ATTACHMENTS__.length > 0);
          if(!hasParent || existing) return;
          var awaited = new Promise(function(resolve){
            var handler = function(ev){
              try{ if(ev.data && ev.data.type === 'attachments:ready'){ window.removeEventListener('message', handler, true); resolve(ev.data.payload || {}); } }catch(_){ }
            };
            window.addEventListener('message', handler, true);
            try{ window.parent.postMessage({ type: 'attachments:ensure', payload: { required: true } }, window.location.origin); }catch(_){ }
            // 90초 타임아웃
            setTimeout(function(){ try{ window.removeEventListener('message', handler, true); }catch(_){ } resolve({}); }, 90000);
          });
          var res = await awaited;
          if(res && Array.isArray(res.attachments)){
            window.__ATTACHMENTS__ = res.attachments;
          }
        }catch(_){ }
      }

      await ensureAttachmentsIfRequired();
      try{ if(window.__FORM_DEBUG__){ console.log('[FormSubmit] formType=', formType, 'serialized=', formData); } }catch(e){}
      // drafterId 보강: 전역/슬롯/쿼리에서 추론
      var globalDrafter = (typeof window.__DRAFTER_ID__ !== 'undefined' && window.__DRAFTER_ID__!=null) ? String(window.__DRAFTER_ID__) : null;
      var slotDrafter = (window.__FORM_SLOTS__ && (window.__FORM_SLOTS__.drafterId || window.__FORM_SLOTS__.drafter_id)) || null;
      var qpDrafter = getQueryParam('drafterId');
      var domDrafter = extractDrafterIdFromDom();
      if(!formData.drafterId && (globalDrafter || slotDrafter || qpDrafter || domDrafter)){
        formData.drafterId = String(globalDrafter || slotDrafter || qpDrafter || domDrafter);
      }
      // remainderCnt 보강: 렌더 단계에서 조회된 값을 폼 데이터로 동봉(백엔드 재조회 실패 시 일관성 확보)
      try{
        if((formType === 'annual_leave') && (formData.remainderCnt == null || formData.remainderCnt === '')){
          var r1 = (window.__FORM_SLOTS__ && (window.__FORM_SLOTS__.remainderCnt != null ? window.__FORM_SLOTS__.remainderCnt : window.__FORM_SLOTS__.remaindercnt));
          if(r1 != null && r1 !== ''){ formData.remainderCnt = r1; }
        }
      }catch(_){ }
      // approvers 보강: 전역 결재 정보에서 가져오기
      if(!formData.approvers && window.__APPROVER_INFO__ && Array.isArray(window.__APPROVER_INFO__.approvers)){
        formData.approvers = window.__APPROVER_INFO__.approvers;
      }
      // attachments 합류
      try{
        var itemsCfg = (window.__FORM_ITEMS_CONFIG__ || {});
        var akey = itemsCfg.attachments_key || 'attachments';
        if(Array.isArray(window.__ATTACHMENTS__) && window.__ATTACHMENTS__.length > 0 && !formData[akey]){
          formData[akey] = window.__ATTACHMENTS__;
        }
      }catch(_){ }
    }catch(e){}

    try{
      var effectiveOrigin = SUBMIT_BASE;
      try{
        if(!effectiveOrigin && window.parent && window.parent.location && window.parent.location.origin){
          effectiveOrigin = String(window.parent.location.origin);
        }
        if(!effectiveOrigin){ effectiveOrigin = String(window.location.origin || ''); }
        effectiveOrigin = effectiveOrigin.replace(/\/$/, '');
        if(effectiveOrigin && !/^[a-zA-Z][a-zA-Z0-9+.-]*:\/\//.test(effectiveOrigin)){
          var proto2 = (window.parent && window.parent.location && window.parent.location.protocol) || window.location.protocol || 'http:';
          effectiveOrigin = proto2 + '//' + effectiveOrigin.replace(/^\/\//,'');
        }
      }catch(_){ }
      var url = (effectiveOrigin ? (effectiveOrigin + '/api/submit-form') : '/api/submit-form');
      try{ console.log('[FormSubmit] submit url =', url, 'origin =', window.location.origin, 'base =', SUBMIT_BASE, 'formType=', formType); }catch(e){}
      try{ if(window.__FORM_DEBUG__){ console.log('[FormSubmit] payload preview =', { form_type: formType, form_data: formData }); } }catch(e){}
      var resp = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ form_type: formType, form_data: formData })
      });
      if(!resp.ok){
        var text = await resp.text();
        throw new Error('제출 실패: ' + text);
      }
      var json = await resp.json();
      var msg = '';
      try{
        msg = (json && (json.message || json.msg))
          || (json && json.api_response && (json.api_response.message || json.api_response.msg))
          || '';
      }catch(_){ msg = ''; }
      alert(msg ? ('제출 완료: ' + msg) : '제출이 완료되었습니다.');
      return json;
    } catch(e){
      console.error('[FormSubmit] submit error:', e);
      var em = (e && e.message) ? e.message : '알 수 없는 오류가 발생했습니다.';
      alert('제출 중 오류가 발생했습니다: ' + em);
    }
  }

  function findSubmitButtons(){
    // 공통 스타일 기준으로 탐색
    var selectors = [
      '.btn_area .btn.fill_primary',
      'button.btn.fill_primary',
      'button[type="submit"]'
    ];
    var buttons = [];
    selectors.forEach(function(sel){
      document.querySelectorAll(sel).forEach(function(b){ buttons.push(b); });
    });
    // 중복 제거
    return Array.from(new Set(buttons));
  }

  function bindSubmit(){
    var buttons = findSubmitButtons();
    try{ console.log('[FormSubmit] binding buttons count =', buttons.length); }catch(e){}
    buttons.forEach(function(btn){
      if(btn.dataset.formSubmitBound === '1') return;
      btn.addEventListener('click', function(ev){
        try{ console.log('[FormSubmit] click detected on', btn); }catch(e){}
        ev.preventDefault();
        var form = btn.closest('form') || document.querySelector('.form_area form') || document.querySelector('form');
        submitFormData({ form: form });
      });
      btn.dataset.formSubmitBound = '1';
    });

    // 위 바인딩이 실패했을 때를 대비한 위임 핸들러 (동적 렌더 대응)
    if(!document._formSubmitDelegated){
      document.addEventListener('click', function(e){
        var t = e.target;
        if(!t) return;
        var matches = function(el){
          try{
            return el.matches && (el.matches('.btn_area .btn.fill_primary') || el.matches('button.btn.fill_primary') || el.matches('button[type="submit"]'));
          }catch(err){ return false; }
        };
        var el = t;
        while(el && el !== document){
          if(matches(el)){
            try{
              if(el.dataset && el.dataset.formSubmitBound === '1'){
                console.log('[FormSubmit] delegated handler skipped (direct-bound button)');
                break;
              }
            }catch(_){}
            try{ console.log('[FormSubmit] delegated click detected on', el); }catch(_){}
            e.preventDefault();
            var form = el.closest('form') || document.querySelector('.form_area form') || document.querySelector('form');
            submitFormData({ form: form });
            break;
          }
          el = el.parentElement;
        }
      }, true);
      document._formSubmitDelegated = true;
    }
  }

  function bootstrap(){
    bindSubmit();
    setTimeout(bindSubmit, 300);
    setTimeout(bindSubmit, 1000);
  }

  if(document.readyState === 'loading'){
    document.addEventListener('DOMContentLoaded', bootstrap);
  } else {
    bootstrap();
  }

  window.FormSubmit = { submit: submitFormData, bind: bindSubmit };
})();

