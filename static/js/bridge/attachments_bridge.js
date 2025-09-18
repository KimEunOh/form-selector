(function(){
  // 전역 첨부 상태
  try{ if(!Array.isArray(window.__ATTACHMENTS__)) window.__ATTACHMENTS__ = []; }catch(_){ window.__ATTACHMENTS__ = []; }

  // 부모로부터 업데이트 수신
  function handleMessage(event){
    try{
      // origin 검증: 가능한 경우에만 parent.origin 비교
      var allowed = true;
      try{ if(window.parent && window.parent.location && event.origin !== window.parent.location.origin){ allowed = false; } }catch(_){ }
      if(!allowed) return;
      var data = event.data || {};
      if(!data || typeof data !== 'object') return;

      if(data.type === 'attachments:update'){
        var arr = (data.payload && Array.isArray(data.payload.attachments)) ? data.payload.attachments : [];
        window.__ATTACHMENTS__ = arr;
        try{ document.dispatchEvent(new CustomEvent('attachmentsUpdated', { detail: { attachments: arr } })); }catch(_){ }
      }
      // attachments:ready는 submit.js의 요청-응답 처리에서 직접 소비
    }catch(_){ }
  }

  if(!window._attachmentsBridgeBound){
    window.addEventListener('message', handleMessage, false);
    window._attachmentsBridgeBound = true;
  }

  // 디버깅 헬퍼
  window.AttachmentsBridge = {
    get: function(){ return Array.isArray(window.__ATTACHMENTS__) ? window.__ATTACHMENTS__ : []; }
  };
})();




