(() => {
    function normalizeLeaveType(v){
      if(!v) return v;
      const m = {
        'annual':'annual','연차':'annual','연차휴가':'annual',
        'half_day_morning':'half_day_morning','오전 반차':'half_day_morning','오전반차':'half_day_morning',
        'half_day_afternoon':'half_day_afternoon','오후 반차':'half_day_afternoon','오후반차':'half_day_afternoon',
        'quarter_day_morning':'quarter_day_morning','오전 반반차':'quarter_day_morning','오전반반차':'quarter_day_morning',
        'quarter_day_afternoon':'quarter_day_afternoon','오후 반반차':'quarter_day_afternoon','오후반반차':'quarter_day_afternoon'
      };
      const s = String(v).trim().toLowerCase();
      return m[s] || v;
    }
    function parseToDate(val){
      if(!val) return null;
      try{
        const s = String(val).trim().replace(/[.\/]/g, '-');
        const m = s.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
        if(!m) return null;
        const dt = new Date(Number(m[1]), Number(m[2])-1, Number(m[3]));
        return isNaN(dt.getTime()) ? null : dt;
      }catch(_){ return null; }
    }
    function daysDiffInclusive(st, ed){
      if(!st || !ed) return 0;
      const ms = ed.getTime() - st.getTime();
      if(ms < 0) return 0;
      return Math.floor(ms/86400000) + 1;
    }
    function dvScalar(v){
      const t = normalizeLeaveType(v||'');
      if(t === 'half_day_morning' || t === 'half_day_afternoon') return 0.5;
      if(t === 'quarter_day_morning' || t === 'quarter_day_afternoon') return 0.25;
      return 1;
    }
    function val(id){
      const el = document.getElementById(id) || document.querySelector('[name="'+id+'"]');
      return el ? el.value : '';
    }
    function updateLeaveDays(){
      try{
        const stRaw = val('startDate') || val('searchStDt');
        const edRaw = val('endDate') || val('searchEdDt');
        if(!stRaw && !edRaw) return;
        const dvRaw = val('dvType');
        const st = parseToDate(stRaw);
        const ed = parseToDate(edRaw || stRaw);
        const n = daysDiffInclusive(st, ed);
        const total = n > 0 ? n * dvScalar(dvRaw) : 0;
        const badge = document.getElementById('leaveDays');
        if(badge) badge.textContent = total ? String(total) : '';
      }catch(_){ }
    }
    ['startDate','searchStDt','endDate','searchEdDt','dvType'].forEach(id => {
      const el = document.getElementById(id) || document.querySelector('[name="'+id+'"]');
      if(!el) return;
      try{ el.addEventListener('change', updateLeaveDays, true); }catch(_){ }
      try{ el.addEventListener('input', updateLeaveDays, true); }catch(_){ }
      try{ el.addEventListener('blur', updateLeaveDays, true); }catch(_){ }
      try{ el.addEventListener('keyup', updateLeaveDays, true); }catch(_){ }
      try{ el.addEventListener('mouseup', function(){ setTimeout(updateLeaveDays, 0); setTimeout(updateLeaveDays, 120); }, true); }catch(_){ }
    });
    try{ document.addEventListener('click', function(){ setTimeout(updateLeaveDays, 0); setTimeout(updateLeaveDays, 150); }, true); }catch(_){ }
    try{
      let _last = { st: '', ed: '', dv: '' };
      setInterval(function(){
        try{
          const cur = { st: (val('startDate') || val('searchStDt') || ''), ed: (val('endDate') || val('searchEdDt') || ''), dv: (val('dvType') || '') };
          if(cur.st !== _last.st || cur.ed !== _last.ed || cur.dv !== _last.dv){
            _last = cur;
            updateLeaveDays();
          }
        }catch(_){ }
      }, 300);
    }catch(_){ }
    updateLeaveDays();
    setTimeout(updateLeaveDays, 200);
    setTimeout(updateLeaveDays, 800);
    console.log('[annual_leave] leaveDays auto-update bound');
  })();