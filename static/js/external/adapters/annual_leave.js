(function(){
  function normalizeLeaveType(v){
    if(!v) return v;
    var str = String(v).trim().toLowerCase();
    var map = {
      'annual':'annual','연차':'annual','연차휴가':'annual',
      'half_day_morning':'half_day_morning','오전 반차':'half_day_morning','오전반차':'half_day_morning',
      'half_day_afternoon':'half_day_afternoon','오후 반차':'half_day_afternoon','오후반차':'half_day_afternoon',
      'quarter_day_morning':'quarter_day_morning','오전 반반차':'quarter_day_morning','오전반반차':'quarter_day_morning',
      'quarter_day_afternoon':'quarter_day_afternoon','오후 반반차':'quarter_day_afternoon','오후반반차':'quarter_day_afternoon'
    };
    return map[str] || v;
  }

  var aliasMap = {
    start_date: ['startDate','searchStDt'],
    end_date: ['endDate','searchEdDt'],
    leave_type: ['dvType'],
    leave_days: ['leaveDays'],
    remainderCnt: ['remainderCnt'],
    reason: ['reason']
  };

  function normalizeYmdToDots(v){
    if(!v) return v;
    try{
      var s = String(v).trim();
      // 2025-08-21 / 2025.08.21 / 2025/08/21 → 2025.08.21
      s = s.replace(/[\/]/g,'-').replace(/\./g,'-');
      var m = s.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
      if(!m) return v;
      var y = m[1];
      var mo = ('0'+m[2]).slice(-2);
      var d = ('0'+m[3]).slice(-2);
      return y + '.' + mo + '.' + d;
    }catch(_e){ return v; }
  }

  var normalizers = {
    leave_type: normalizeLeaveType,
    start_date: normalizeYmdToDots,
    end_date: normalizeYmdToDots
  };

  function getPidFromPath(){
    try{
      var m = window.location.pathname.match(/\/master\/(\d+)/);
      if(m && m[1]) return Number(m[1]);
    }catch(e){}
    return null;
  }

  async function bootstrapAnnualLeave(slots, approverInfo){
    // no-op
    if(window.ExternalSlots && window.ExternalSlots.fillSlots){
      window.ExternalSlots.fillSlots({ slots: slots||{}, aliasMap: aliasMap, normalizers: normalizers });
      setTimeout(function(){ window.ExternalSlots.fillSlots({ slots: slots||{}, aliasMap: aliasMap, normalizers: normalizers }); }, 200);
      setTimeout(function(){ window.ExternalSlots.fillSlots({ slots: slots||{}, aliasMap: aliasMap, normalizers: normalizers }); }, 800);
    }

    // 잔여연차 뱃지(#remainderCnt)는 입력 요소가 아니므로 별도 반영
    try{
      var remainderVal = (slots && (slots.remainderCnt != null ? slots.remainderCnt : slots.remaindercnt)) ?? null;
      var badgeEl = document.getElementById('remainderCnt');
      if(badgeEl && remainderVal != null && remainderVal !== ''){
        badgeEl.textContent = String(remainderVal);
      }
    }catch(_e){}

    // 선택일수 배지(#leaveDays)는 입력 요소가 아니므로 백엔드 계산값을 그대로 표시
    try{
      var leaveDaysVal = null;
      if(slots){
        leaveDaysVal = (slots.leave_days != null ? slots.leave_days : slots.leaveDays);
      }
      var ldBadge = document.getElementById('leaveDays');
      if(ldBadge && leaveDaysVal != null && leaveDaysVal !== ''){
        ldBadge.textContent = String(leaveDaysVal);
      }
      // 초기 렌더 지연/템플릿 스크립트 갱신을 고려해 재시도
      setTimeout(function(){ try{ var b=document.getElementById('leaveDays'); if(b && leaveDaysVal!=null && leaveDaysVal!==''){ b.textContent=String(leaveDaysVal); } }catch(e){} }, 300);
    }catch(_e){}

    if(window.ApproverIntegration && window.ApproverIntegration.renderApprovalLine){
      // no-op
      window.ApproverIntegration.renderApprovalLine(approverInfo||{});
      setTimeout(function(){ window.ApproverIntegration.renderApprovalLine(approverInfo||{}); }, 300);

      // 부족하면 API 호출
      if(!approverInfo || !approverInfo.approvers || !approverInfo.approvers.length){
        var pid = (slots && (slots.mst_pid || slots.mstPid)) || getPidFromPath();
        var drafterId = (slots && (slots.drafter_id || slots.drafterId)) || null;
        if(window.ApproverIntegration.fetchApproverInfo && pid){
          var updated = await window.ApproverIntegration.fetchApproverInfo({ mstPid: pid, drafterId: drafterId });
          if(updated){ window.ApproverIntegration.renderApprovalLine(updated); }
        }
      }
    }

    // slots가 없고 leaveType이 비정규화 값이면 현재 값 기반으로 보정
    try{
      if(!slots){
        var sel = document.getElementById('dvType') || document.querySelector('[name="dvType"]');
        if(sel && sel.tagName==='SELECT' && sel.value){
          var v = normalizeLeaveType(sel.value);
          if(v !== sel.value){ sel.value = v; try{ if(window.jQuery && jQuery.fn && jQuery.fn.niceSelect){ jQuery(sel).val(v).trigger('change'); jQuery(sel).niceSelect('update'); }}catch(e){} }
        }
      }
    }catch(e){}
  }

  window.AnnualLeaveAdapter = { bootstrap: bootstrapAnnualLeave };
})();

