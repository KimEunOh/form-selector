  (function(){
    // 휴리스틱 판별 및 초기화 유틸 (포커스/일괄 재초기화에서 공통 사용)
    function looksLikeDateInput(el){
      try{
        if (!el || el.tagName !== 'INPUT') return false;
        var nameId = ((el.name||'') + ' ' + (el.id||'')).toLowerCase();
        var cls = (el.className||'').toLowerCase();
        var ph = (el.getAttribute('placeholder')||'').toLowerCase();
        if (el.type === 'date') return true;
        if (/\b(date|ymd|workdate|useymd|startdate|enddate|fromdate|todate)\b/.test(nameId)) return true;
        if (/\b(datepicker)\b/.test(cls)) return true;
        if (/(yyyy|yy|yyyy\.|y\.|\d{4}[.-]\d{1,2}[.-]\d{1,2})/.test(ph)) return true;
        return false;
      }catch(_){ return false; }
    }

    function looksLikeTimeInput(el){
      try{
        if (!el || el.tagName !== 'INPUT') return false;
        var nameId = ((el.name||'') + ' ' + (el.id||'')).toLowerCase();
        var cls = (el.className||'').toLowerCase();
        var ph = (el.getAttribute('placeholder')||'').toLowerCase();
        if (el.type === 'time') return true;
        if (/\b(time|overtime|overtimetime|starttime|endtime)\b/.test(nameId)) return true;
        if (/\b(timepicker)\b/.test(cls)) return true;
        if (/\b\d{1,2}:\d{2}\b/.test(ph) || ph.indexOf('hh')>=0 || ph.indexOf('mm')>=0) return true;
        return false;
      }catch(_){ return false; }
    }

    function initDatePickerOn(el){
      try{
        if (!el || el.dataset && el.dataset.pickerInitDate === '1') return;
        try{ el.removeAttribute('readonly'); }catch(_){ }
        if (typeof fn_setDatePicker === 'function'){
          try{ fn_setDatePicker(el, {}); }catch(_){ }
        } else if (window.jQuery && jQuery.fn && jQuery.fn.datetimepicker){
          try{ jQuery(el).datetimepicker({ timepicker:false, format:'Y.m.d' }); }catch(_){ }
        }
        el.dataset.pickerInitDate = '1';
      }catch(_){ }
    }

    function initTimePickerOn(el){
      try{
        if (!el || el.dataset && el.dataset.pickerInitTime === '1') return;
        try{ el.removeAttribute('readonly'); }catch(_){ }
        if (typeof fn_setTimePicker === 'function'){
          try{ fn_setTimePicker(el, {}); }catch(_){ }
        } else if (window.jQuery && jQuery.fn && jQuery.fn.datetimepicker){
          try{ jQuery(el).datetimepicker({ datepicker:false, format:'H:i' }); }catch(_){ }
        }
        el.dataset.pickerInitTime = '1';
      }catch(_){ }
    }

    function tryReinitDatepickers(){
      try{
        var inputs = document.querySelectorAll('input');
        inputs.forEach(function(el){ if (looksLikeDateInput(el)) initDatePickerOn(el); });
      }catch(e){}
    }

    function tryReinitTimepickers(){
      try{
        var inputs = document.querySelectorAll('input');
        inputs.forEach(function(el){ if (looksLikeTimeInput(el)) initTimePickerOn(el); });
      }catch(e){}
    }

    function tryReinitNiceSelect(){
      try{
        if (window.jQuery && jQuery.fn && jQuery.fn.niceSelect){ jQuery('select').niceSelect('update'); }
      }catch(e){}
    }

    function tryReinitInputActive(){
      try{ if (typeof inputActive === 'function'){ inputActive('body'); } }catch(e){}
    }

    // 화면 표시 일관화: 날짜 입력값을 YYYY.MM.DD로 정규화(전송은 submit.js에서 YYYY-MM-DD로 재정규화)
    function normalizeDisplayDotsOnDateInputs(){
      try{
        var inputs = document.querySelectorAll('input');
        inputs.forEach(function(el){
          try{
            if (!looksLikeDateInput(el)) return;
            var v = (el.value==null? '' : String(el.value).trim());
            if (!v) return;
            // 허용 입력: YYYY-MM-DD / YYYY.MM.DD / YYYY/MM/DD
            var s = v.replace(/[\/]/g,'-').replace(/\./g,'-');
            var m = s.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
            if(!m) return;
            var y = m[1]; var mo = ('0'+m[2]).slice(-2); var d = ('0'+m[3]).slice(-2);
            var dotted = y + '.' + mo + '.' + d;
            if (el.value !== dotted){ el.value = dotted; /* change 이벤트는 생략: 표시만 정규화하여 플러그인/로직 재작동 최소화 */ }
          }catch(_){ }
        });
      }catch(_){ }
    }

    // 공통 위임 핸들러: 퍼블리싱 인라인 스크립트(jQuery 의존)가 실패해도 동작 보장
    function bindCommonDelegates(){
      if (window._UIReinitDelegatesBound === true) return;
      window._UIReinitDelegatesBound = true;
      function getList(ctx){
        try{
          var base = null;
          if (ctx && ctx.closest){ base = ctx.closest('.detail_area'); }
          if (!base){ base = document.querySelector('.detail_area'); }
          return base ? base.querySelector('ul') : null;
        }catch(_){ return null; }
      }
      function getTopItems(ul){
        try{ return Array.prototype.filter.call((ul && ul.children)||[], function(el){ return el && el.tagName === 'LI'; }); }catch(_){ return []; }
      }
      function reindexAttributes(container, nextIndex){
        try{
          container.querySelectorAll('input, select, textarea, label').forEach(function(el){
            ['id','name','for'].forEach(function(attr){
              var v = el.getAttribute && el.getAttribute(attr);
              if(!v) return;
              // 접미 숫자만 다음 인덱스로 치환 (패턴에 종속되지 않도록 일반화)
              var replaced = v.replace(/(\d+)$/, String(nextIndex));
              if(replaced !== v){ el.setAttribute(attr, replaced); }
            });
            if(el.tagName==='INPUT' || el.tagName==='TEXTAREA'){ el.value = ''; }
            if(el.tagName==='SELECT'){ el.value = ''; try{ el.dispatchEvent(new Event('change',{bubbles:true})); }catch(_){} }
          });
          // nice-select 잔여 래퍼 제거
          Array.prototype.forEach.call(container.querySelectorAll('.nice-select'), function(el){ if(el.parentNode){ el.parentNode.removeChild(el); } });
          Array.prototype.forEach.call(container.querySelectorAll('select'), function(sel){ sel.removeAttribute('style'); sel.classList.remove('nice-initialized'); });
        }catch(_){ }
      }

      document.addEventListener('click', function(e){
        var t = e && e.target; if(!t) return;
        // li 토글: 교통비/기타 상세 내역 펼침 버튼
        var el = t;
        while(el && el !== document){
          try{
            // 마크업 변형 대응: 버튼이 detail_area 밖이어도 가까운 li 기준으로 토글
            if (el.matches && el.matches('.btn_arr')){
              var btn = el.closest && el.closest('.btn_arr');
              var li = btn && btn.closest ? btn.closest('li') : null;
              if (li && li.closest && li.closest('.detail_area')){
                li.classList.toggle('active');
                e.preventDefault();
                try{ if (e.stopImmediatePropagation) e.stopImmediatePropagation(); else if (e.stopPropagation) e.stopPropagation(); }catch(_){}
                try{ document.dispatchEvent(new CustomEvent('formItemsChanged',{detail:{type:'toggle', target: li}})); }catch(_){ }
                return;
              }
            }
            if (el.matches && el.matches('.approval_line .btn_arr')){
              var al = el.closest && el.closest('.approval_line');
              if(al){ al.classList.toggle('active'); e.preventDefault(); }
              return;
            }
            if (el.matches && el.matches('.btn_add')){
              var ul = getList(el); if(!ul){ return; }
              var items = getTopItems(ul);
              var last = items[items.length-1]; if(!last){ return; }
              var clone = last.cloneNode(true);
              var nextIndex = items.length + 1;
              reindexAttributes(clone, nextIndex);
              ul.appendChild(clone);
              try{ if(window.UIReinit && window.UIReinit.schedule){ window.UIReinit.schedule(); } }catch(_){ }
              try{ document.dispatchEvent(new CustomEvent('formItemsChanged',{detail:{type:'add', index:nextIndex}})); }catch(_){ }
              e.preventDefault();
              try{ if (e.stopImmediatePropagation) e.stopImmediatePropagation(); else if (e.stopPropagation) e.stopPropagation(); }catch(_){}
              return;
            }
            if (el.matches && el.matches('.btn_remove')){
              var liToRemove = el.closest && el.closest('li');
              var ul2 = getList(el); if(!ul2){ return; }
              var items2 = getTopItems(ul2);
              if(liToRemove && items2.length > 1){ liToRemove.remove(); }
              try{ if(window.UIReinit && window.UIReinit.schedule){ window.UIReinit.schedule(); } }catch(_){ }
              try{ document.dispatchEvent(new CustomEvent('formItemsChanged',{detail:{type:'remove'}})); }catch(_){ }
              e.preventDefault();
              try{ if (e.stopImmediatePropagation) e.stopImmediatePropagation(); else if (e.stopPropagation) e.stopPropagation(); }catch(_){}
              return;
            }
          }catch(_){ }
          el = el.parentElement;
        }
      }, true);
    }

    // 휴리스틱: 포커스 시 날짜/시간 입력에 자동으로 picker 바인딩
    function bindFocusBasedReinit(){
      if (window._UIReinitFocusBound === true) return;
      window._UIReinitFocusBound = true;

      // 첫 포커스 시 바인딩. 이미 포커스된 경우도 약간 지연 후 체크
      document.addEventListener('focusin', function(e){
        var t = e && e.target; if (!t) return;
        if (looksLikeDateInput(t)){
          initDatePickerOn(t);
        } else if (looksLikeTimeInput(t)){
          initTimePickerOn(t);
        }
      }, true);

      setTimeout(function(){
        try{
          var active = document.activeElement;
          if (looksLikeDateInput(active)) initDatePickerOn(active);
          if (looksLikeTimeInput(active)) initTimePickerOn(active);
        }catch(_){ }
      }, 50);
    }

    function run(){
      tryReinitNiceSelect();
      tryReinitInputActive();
      tryReinitDatepickers();
      tryReinitTimepickers();
      normalizeDisplayDotsOnDateInputs();
      bindFocusBasedReinit();
      bindCommonDelegates();
    }

    function schedule(){
      run();
      setTimeout(run, 150);
      setTimeout(run, 500);
      setTimeout(run, 1200);
      setTimeout(run, 2000);
    }

    window.UIReinit = { run: run, schedule: schedule };
  })();

