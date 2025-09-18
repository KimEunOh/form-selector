(function(){
  var state = {
    attachments: [],
    config: { max_mb: 20, max_count: 10, allowed_exts: ['pdf','jpg','jpeg','png','xlsx','xls','doc','docx','hwp'] },
    iframe: null,
    ensureWaiters: []
  };

  function injectStyles(){
    if(document.getElementById('attachments-panel-style')) return;
    var css = ''+
      '.attachments-panel{position:sticky; bottom:10px; border:1px solid #eee; border-radius:6px; background:#fff; padding:12px; box-shadow: 0 2px 4px rgba(0,0,0,0.05); margin-top:16px; margin-bottom:0; z-index:1000;}'+
      '.attachments-panel h3{margin:0 0 8px 0; font-size:16px; color:#323217; }'+
      '.attachments-panel .config{font-size:12px; color:#666; margin-bottom:8px;}'+
      '.attachments-panel .actions{display:flex; gap:8px; align-items:center; margin-bottom:8px;}'+
      '.attachments-panel .list{display:flex; flex-direction:column; gap:6px;}'+
      '.attachments-panel .item{display:flex; justify-content:space-between; align-items:center; background:#f9f9f9; padding:8px; border-radius:6px; font-size:13px;}'+
      '.attachments-panel .item button{background:#c34; color:#fff; border:none; border-radius:4px; padding:4px 8px; cursor:pointer;}'+
      '.attachments-panel .item button:hover{background:#a12;}';
    var s = document.createElement('style');
    s.id = 'attachments-panel-style';
    s.textContent = css;
    document.head.appendChild(s);
  }

  async function fetchConfig(){
    try{
      var res = await fetch('/api/attachments/config');
      if(res.ok){ state.config = await res.json(); }
    }catch(_){ }
  }

  function renderList(container){
    container.innerHTML = '';
    if(!Array.isArray(state.attachments) || state.attachments.length === 0){
      var empty = document.createElement('div');
      empty.textContent = '첨부 없음';
      empty.style.fontSize = '12px';
      empty.style.color = '#888';
      container.appendChild(empty);
      return;
    }
    state.attachments.forEach(function(att, idx){
      var row = document.createElement('div');
      row.className = 'item';
      var left = document.createElement('div');
      left.textContent = (att.name || 'file') + ' (' + Math.round((att.size||0)/1024) + ' KB)';
      var right = document.createElement('div');
      var a = document.createElement('a'); a.textContent = '보기'; a.href = att.url || '#'; a.target = '_blank'; a.style.marginRight = '8px';
      var btn = document.createElement('button'); btn.textContent = '삭제';
      btn.addEventListener('click', function(){ removeAt(idx); });
      right.appendChild(a); right.appendChild(btn);
      row.appendChild(left); row.appendChild(right);
      container.appendChild(row);
    });
  }

  function postUpdate(){
    try{
      if(state.iframe && state.iframe.contentWindow){
        state.iframe.contentWindow.postMessage({ type: 'attachments:update', payload: { attachments: state.attachments } }, window.location.origin);
      }
    }catch(_){ }
  }

  function removeAt(idx){
    try{ state.attachments.splice(idx,1); }catch(_){ }
    var list = document.getElementById('attachments-list');
    if(list) renderList(list);
    postUpdate();
  }

  function extAllowed(name){
    var m = (name||'').toLowerCase().match(/\.([a-z0-9]+)$/);
    var ext = m ? m[1] : '';
    return state.config.allowed_exts.indexOf(ext) >= 0;
  }

  async function uploadOne(file){
    if(!file) return null;
    if(!extAllowed(file.name)){
      alert('허용되지 않은 확장자: ' + file.name + ' (허용: ' + state.config.allowed_exts.join(', ') + ')');
      return null;
    }
    var maxBytes = (state.config.max_mb || 20) * 1024 * 1024;
    if(file.size > maxBytes){
      alert('파일 용량 초과: ' + file.name + ' (최대 ' + state.config.max_mb + 'MB)');
      return null;
    }
    var fd = new FormData();
    fd.append('file', file, file.name);
    var resp = await fetch('/api/attachments/upload', { method: 'POST', body: fd });
    if(!resp.ok){
      var t = await resp.text();
      alert('업로드 실패: ' + t);
      return null;
    }
    return await resp.json();
  }

  async function onFilesSelected(input, listEl){
    var files = Array.from(input.files || []);
    if(files.length === 0) return;
    var remaining = (state.config.max_count || 10) - state.attachments.length;
    if(files.length > remaining){
      alert('첨부 최대 개수 초과. 남은 가능 수: ' + remaining);
      files = files.slice(0, Math.max(0, remaining));
    }
    for(var i=0;i<files.length;i++){
      var result = await uploadOne(files[i]);
      if(result){ state.attachments.push(result); renderList(listEl); postUpdate(); }
    }
    input.value = '';
    notifyEnsureWaiters();
  }

  function notifyEnsureWaiters(){
    if(state.attachments && state.attachments.length > 0){
      try{
        state.ensureWaiters.forEach(function(w){ try{ w.resolve({ attachments: state.attachments }); }catch(_){ } });
      }finally{
        state.ensureWaiters = [];
      }
    }
  }

  function waitForAttachments(minCount, timeoutMs){
    minCount = minCount || 1; timeoutMs = timeoutMs || 60000;
    if((state.attachments||[]).length >= minCount){
      return Promise.resolve({ attachments: state.attachments });
    }
    return new Promise(function(resolve){
      var waiter = { resolve: resolve };
      state.ensureWaiters.push(waiter);
      setTimeout(function(){ try{ resolve({ attachments: state.attachments }); }catch(_){ } }, timeoutMs);
    });
  }

  async function handleMessage(event){
    try{
      if(event.origin !== window.location.origin) return;
      var data = event.data || {};
      if(data.type === 'attachments:ensure'){
        // 패널로 스크롤 유도
        try{ var p = document.getElementById('attachments-panel'); if(p){ p.scrollIntoView({ behavior: 'smooth' }); } }catch(_){ }
        var res = await waitForAttachments(1, 60000);
        try{
          if(state.iframe && state.iframe.contentWindow){
            state.iframe.contentWindow.postMessage({ type: 'attachments:ready', payload: res }, window.location.origin);
          }
        }catch(_){ }
      }
    }catch(_){ }
  }

  async function init(){
    injectStyles();
    await fetchConfig();
    // 컨테이너 생성(존재 시 재사용)
    var container = document.getElementById('attachments-panel');
    if(!container){
      container = document.createElement('div');
      container.id = 'attachments-panel';
      container.className = 'attachments-panel';
      var parent = document.querySelector('.container') || document.body;
      // 페이지 하단으로 이동: 컨테이너 마지막에 추가
      parent.appendChild(container);
    }
    container.innerHTML = '';
    var title = document.createElement('h3'); title.textContent = '첨부파일';
    var cfg = document.createElement('div'); cfg.className = 'config';
    cfg.textContent = '허용: ' + state.config.allowed_exts.join(', ') + ' · 최대 ' + state.config.max_count + '개 · ' + state.config.max_mb + 'MB/파일';
    var actions = document.createElement('div'); actions.className = 'actions';
    var input = document.createElement('input'); input.type = 'file'; input.multiple = true; input.style.display = 'none';
    var btn = document.createElement('button'); btn.textContent = '업로드';
    var list = document.createElement('div'); list.id = 'attachments-list'; list.className = 'list';
    actions.appendChild(input); actions.appendChild(btn);
    container.appendChild(title); container.appendChild(cfg); container.appendChild(actions); container.appendChild(list);
    renderList(list);

    input.addEventListener('change', function(){ onFilesSelected(input, list); });
    btn.addEventListener('click', function(){ input.click(); });

    window.addEventListener('message', handleMessage, false);
  }

  function setIframe(iframe){ state.iframe = iframe; postUpdate(); }

  function get(){ return state.attachments.slice(); }

  window.AttachmentsPanel = { init: init, setIframe: setIframe, get: get };

  if(document.readyState === 'loading'){
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();


