(function(){
  var script = document.currentScript;
  var key = script.getAttribute('data-key');
  var base = new URL(script.src).origin;
  var session = localStorage.getItem('kb_session_'+key);
  if(!session){ session = 'web-' + Math.random().toString(36).slice(2,12); localStorage.setItem('kb_session_'+key, session); }

  var CHAT_ICON = '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M21 12a8 8 0 0 1-8 8H4l2.3-2.9A8 8 0 1 1 21 12Z" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><path d="M8.5 11h.01M12 11h.01M15.5 11h.01" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"/></svg>';
  var CLOSE_ICON = '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/></svg>';
  var SEND_ICON = '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M12 19V6m0 0-5 5m5-5 5 5" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';

  var css = document.createElement('style');
  css.textContent =
      '#kb-btn{position:fixed;right:20px;bottom:20px;z-index:99999;display:inline-flex;align-items:center;gap:9px;'
    + 'height:52px;padding:0 20px;border:none;border-radius:999px;background:#0f766e;color:#fff;cursor:pointer;'
    + 'font-family:Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;font-size:15px;font-weight:600;'
    + 'box-shadow:0 10px 28px rgba(15,60,55,.28),0 2px 6px rgba(15,60,55,.18);transition:background .15s ease,transform .15s ease}'
    + '#kb-btn:hover{background:#0b5f59;transform:translateY(-1px)}'
    + '#kb-btn:focus-visible{outline:3px solid rgba(15,118,110,.35);outline-offset:3px}'
    + '#kb-btn svg{width:21px;height:21px;flex:none}'
    + '#kb-box{position:fixed;right:20px;bottom:86px;z-index:99999;width:384px;max-width:calc(100vw - 32px);'
    + 'height:560px;max-height:calc(100vh - 116px);display:none;flex-direction:column;overflow:hidden;'
    + 'background:#fff;border:1px solid #e3e8e5;border-radius:18px;'
    + 'box-shadow:0 24px 56px rgba(16,24,20,.18),0 4px 14px rgba(16,24,20,.08);'
    + 'font-family:Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif;color:#1c2521}'
    + '#kb-head{display:flex;align-items:center;gap:12px;padding:16px 18px;background:#fff;border-bottom:1px solid #e3e8e5}'
    + '#kb-avatar{width:40px;height:40px;border-radius:50%;flex:none;display:grid;place-items:center;'
    + 'background:#ecf7f4;color:#0f766e;font-size:16px;font-weight:700;text-transform:uppercase}'
    + '#kb-head-text{min-width:0;flex:1}'
    + '#kb-title{font-size:15.5px;font-weight:650;line-height:1.3;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}'
    + '#kb-subtitle{display:flex;align-items:center;gap:6px;margin-top:2px;color:#7a8781;font-size:12.5px;line-height:1.35}'
    + '#kb-subtitle::before{content:"";width:7px;height:7px;border-radius:50%;background:#12b76a;flex:none}'
    + '#kb-close{width:34px;height:34px;flex:none;display:grid;place-items:center;border:none;border-radius:8px;'
    + 'background:transparent;color:#52615b;cursor:pointer}'
    + '#kb-close:hover{background:#f1f4f2;color:#1c2521}'
    + '#kb-close svg{width:18px;height:18px}'
    + '#kb-msgs{flex:1;overflow-y:auto;padding:18px;background:#f8faf9;display:flex;flex-direction:column}'
    + '.kb-m{max-width:84%;margin:4px 0;padding:10px 14px;border-radius:14px;font-size:14.5px;line-height:1.55;'
    + 'white-space:pre-wrap;overflow-wrap:anywhere}'
    + '.kb-u{align-self:flex-end;background:#0f766e;color:#fff;border-bottom-right-radius:5px}'
    + '.kb-a{align-self:flex-start;background:#fff;color:#1c2521;border:1px solid #e3e8e5;'
    + 'border-bottom-left-radius:5px;box-shadow:0 1px 2px rgba(16,24,20,.05)}'
    + '.kb-src{margin-top:8px;padding-top:7px;border-top:1px solid #e3e8e5;color:#7a8781;font-size:12px;line-height:1.5}'
    + '#kb-composer{padding:12px 14px 8px;background:#fff;border-top:1px solid #e3e8e5}'
    + '#kb-row{display:flex;align-items:center;gap:8px;border:1px solid #cfd8d3;border-radius:999px;padding:5px 5px 5px 16px;'
    + 'transition:border-color .15s ease,box-shadow .15s ease}'
    + '#kb-row:focus-within{border-color:#0f766e;box-shadow:0 0 0 3px rgba(15,118,110,.16)}'
    + '#kb-in{flex:1;min-width:0;border:none;outline:none;background:transparent;color:#1c2521;font:inherit;font-size:14.5px}'
    + '#kb-in::placeholder{color:#9aa7a1}'
    + '#kb-send{width:38px;height:38px;flex:none;display:grid;place-items:center;border:none;border-radius:50%;'
    + 'background:#0f766e;color:#fff;cursor:pointer;transition:background .15s ease}'
    + '#kb-send:hover{background:#0b5f59}'
    + '#kb-send svg{width:18px;height:18px}'
    + '#kb-foot{padding:2px 0 4px;text-align:center;color:#9aa7a1;font-size:11.5px}'
    + '@media (max-width:480px){#kb-box{right:12px;bottom:82px}#kb-btn{right:12px;bottom:14px}}';
  document.head.appendChild(css);

  var btn = document.createElement('button');
  btn.id = 'kb-btn';
  btn.type = 'button';
  btn.setAttribute('aria-label', 'Open chat');
  btn.setAttribute('aria-expanded', 'false');
  btn.innerHTML = CHAT_ICON + '<span>Chat</span>';

  var box = document.createElement('div');
  box.id = 'kb-box';
  box.setAttribute('role', 'dialog');
  box.setAttribute('aria-label', 'Chat');
  box.innerHTML =
      '<div id="kb-head">'
    +   '<div id="kb-avatar" aria-hidden="true">K</div>'
    +   '<div id="kb-head-text"><div id="kb-title">Chat with us</div>'
    +   '<div id="kb-subtitle">Answers from our documents</div></div>'
    +   '<button id="kb-close" type="button" aria-label="Close chat">' + CLOSE_ICON + '</button>'
    + '</div>'
    + '<div id="kb-msgs" aria-live="polite"></div>'
    + '<div id="kb-composer"><div id="kb-row">'
    +   '<input id="kb-in" placeholder="Ask a question…" aria-label="Ask a question" autocomplete="off">'
    +   '<button id="kb-send" type="button" aria-label="Send message">' + SEND_ICON + '</button>'
    + '</div><div id="kb-foot">Powered by KnowledgeBot AI</div></div>';
  document.body.appendChild(btn);
  document.body.appendChild(box);

  var msgs = document.getElementById('kb-msgs');
  var input = document.getElementById('kb-in');

  fetch(base + '/api/widget/' + key + '/info').then(function(r){ return r.json(); }).then(function(d){
    if(d.name){
      document.getElementById('kb-title').textContent = d.name;
      document.getElementById('kb-avatar').textContent = d.name.charAt(0);
    }
  }).catch(function(){});

  function setOpen(open){
    box.style.display = open ? 'flex' : 'none';
    btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    btn.setAttribute('aria-label', open ? 'Close chat' : 'Open chat');
    btn.innerHTML = open ? CLOSE_ICON + '<span>Close</span>' : CHAT_ICON + '<span>Chat</span>';
    if(open) setTimeout(function(){ input.focus(); }, 30);
  }
  btn.onclick = function(){ setOpen(box.style.display !== 'flex'); };
  document.getElementById('kb-close').onclick = function(){ setOpen(false); };

  function add(text, cls, cites){
    var d = document.createElement('div');
    d.className = 'kb-m ' + cls;
    d.textContent = text;
    if(cites && cites.length){
      var s = document.createElement('div');
      s.className = 'kb-src';
      s.textContent = 'Sources: ' + cites.map(function(c){ return '[' + c.n + '] ' + c.document; }).join(', ');
      d.appendChild(s);
    }
    msgs.appendChild(d);
    msgs.scrollTop = msgs.scrollHeight;
    return d;
  }
  add('Hello. Ask me anything about our documents, and I will answer with the source.', 'kb-a');

  function send(){
    var q = input.value.trim();
    if(!q) return;
    input.value = '';
    add(q, 'kb-u');
    var wait = add('Looking through the documents…', 'kb-a');
    fetch(base + '/api/widget/' + key + '/chat', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({question: q, session_id: session})
    })
      .then(function(r){ return r.json(); })
      .then(function(d){ wait.remove(); add(d.answer || d.error || 'Something went wrong.', 'kb-a', d.citations); })
      .catch(function(){ wait.remove(); add('Connection error. Please try again.', 'kb-a'); });
  }
  document.getElementById('kb-send').onclick = send;
  input.addEventListener('keydown', function(e){ if(e.key === 'Enter') send(); });
})();
