let token = localStorage.getItem('kb_token') || '', me = null, projects = [], current = null, mode = 'login', pollTimer = null;
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const ICONS = {
  bot: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M21 12a8 8 0 0 1-8 8H4l2.3-2.9A8 8 0 1 1 21 12Z" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/><path d="M8.5 11h.01M12 11h.01M15.5 11h.01" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/></svg>',
  file: '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8l-5-5Z" stroke="currentColor" stroke-width="1.7"/><path d="M14 3v5h5" stroke="currentColor" stroke-width="1.7"/></svg>'
};
async function api(path, opts = {}) {
  const r = await fetch(path, {headers: {'Content-Type':'application/json','Authorization':'Bearer '+token}, ...opts});
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.error || ('HTTP ' + r.status));
  return d;
}
function toggleAuth(e){ e.preventDefault(); mode = mode==='login' ? 'register' : 'login';
  document.getElementById('authTitle').textContent = mode==='login' ? 'Log in' : 'Create account';
  document.getElementById('authSubtitle').textContent = mode==='login'
    ? 'Welcome back. Log in to manage your chatbots.'
    : 'Create your workspace and build your first chatbot.';
  document.getElementById('authBtn').textContent = mode==='login' ? 'Log in' : 'Create account';
  document.getElementById('authSwitchText').textContent = mode==='login' ? 'New here?' : 'Already have an account?';
  document.getElementById('authSwitch').textContent = mode==='login' ? 'Create an account' : 'Log in';
  document.getElementById('password').autocomplete = mode==='login' ? 'current-password' : 'new-password';
  document.getElementById('authErr').textContent = ''; }
async function doAuth(){
  try {
    const d = await api('/api/' + mode, {method:'POST', body: JSON.stringify({
      email: document.getElementById('email').value, password: document.getElementById('password').value})});
    token = d.token; localStorage.setItem('kb_token', token); loadDash();
  } catch(e){ document.getElementById('authErr').textContent = e.message; }
}
function logout(){ token=''; localStorage.removeItem('kb_token'); location.reload(); }
async function loadDash(){
  me = await api('/api/me');
  document.getElementById('auth').style.display='none';
  document.getElementById('detail').style.display='none';
  document.getElementById('dash').style.display='block';
  document.getElementById('who').innerHTML =
    `<span class="account-user"><span class="account-avatar">${esc((me.email || '?').charAt(0))}</span>` +
    `<span class="account-email">${esc(me.email)}</span>` +
    (me.is_admin ? '<span class="badge">Admin</span>' : '') + '</span>' +
    '<button class="button button-secondary" type="button" onclick="logout()">Log out</button>';
  document.getElementById('limits').textContent =
    `Plan limits: ${me.limits.projects} projects · ${me.limits.docs_per_project} documents per project · ${me.limits.messages_per_project_day} messages per project per day.`;
  const d = await api('/api/projects'); projects = d.projects;
  document.getElementById('projects').innerHTML = projects.length ? projects.map(p => `
    <article class="project-card" tabindex="0" role="button" aria-label="Open ${esc(p.name)}" onclick="openProject(${p.id})" onkeydown="if(event.key==='Enter'||event.key===' '){event.preventDefault();openProject(${p.id})}">
      <span class="project-card-top">
        <span class="project-icon">${ICONS.bot}</span>
        <span class="status-pill"><span class="status-dot"></span>Active</span>
      </span>
      <h3>${esc(p.name)}</h3>
      <p class="project-desc">${esc(p.description || 'No description yet.')}</p>
      <span class="project-stats">
        <span class="project-stat"><strong>${p.documents}</strong><span>Documents</span></span>
        <span class="project-stat"><strong>${p.chunks}</strong><span>Chunks</span></span>
        <span class="project-stat"><strong>${p.messages}</strong><span>Messages</span></span>
      </span>
    </article>`).join('')
    : `<div class="empty-state"><h3>No chatbots yet</h3>
       <p>Create your first chatbot above, then add the documents it should answer from.</p></div>`;
  if (me.is_admin) {
    const s = await api('/api/admin/stats');
    document.getElementById('admin').style.display='block';
    const tiles = [['Users', s.users], ['Projects', s.projects], ['Documents', s.documents],
                   ['Chunks', s.chunks], ['Conversations', s.conversations], ['Messages', s.messages]];
    document.getElementById('adminBody').innerHTML =
      `<div class="stat-grid">${tiles.map(([label, value]) =>
        `<div class="stat-tile"><strong>${value}</strong><span>${label}</span></div>`).join('')}</div>
       <p class="admin-llm">Answer engine: <strong>${s.llm.configured
          ? esc(s.llm.provider) + ' / ' + esc(s.llm.model)
          : 'Extractive answers from documents (no LLM configured)'}</strong></p>
       <div class="table-wrap"><table>
       <thead><tr><th>User</th><th>Role</th><th>Projects</th></tr></thead>
       <tbody>${s.user_list.map(u=>`<tr><td>${esc(u.email)}</td>
         <td>${u.is_admin ? '<span class="badge">Admin</span>' : '<span class="cell-muted">Member</span>'}</td>
         <td>${u.projects}</td></tr>`).join('')}</tbody></table></div>`;
  }
}
async function createProject(){
  try {
    await api('/api/projects', {method:'POST', body: JSON.stringify({
      name: document.getElementById('pname').value, description: document.getElementById('pdesc').value})});
    document.getElementById('pname').value=''; document.getElementById('pdesc').value='';
    document.getElementById('projErr').textContent=''; loadDash();
  } catch(e){ document.getElementById('projErr').textContent = e.message; }
}
function openProject(id){
  current = projects.find(p => p.id === id);
  document.getElementById('dash').style.display='none';
  document.getElementById('detail').style.display='block';
  document.getElementById('dName').textContent = current.name;
  document.getElementById('dDesc').textContent = current.description || 'Answers questions from its uploaded documents.';
  document.getElementById('wkey').textContent = current.widget_key;
  document.getElementById('embedCode').textContent =
    `<script src="${location.origin}/widget.js" data-key="${current.widget_key}"><\/script>`;
  document.getElementById('chatMsgs').innerHTML =
    `<div class="chat-empty"><h3>Try your chatbot</h3>
     <p>Ask a question your visitors would ask. The answer will cite the document it came from.</p></div>`;
  document.getElementById('convView').innerHTML = '';
  document.getElementById('upMsg').innerHTML = '';
  tab('docs'); loadDocs();
  window.scrollTo({top: 0});
}
function back(){ clearInterval(pollTimer); loadDash(); }
function tab(name){
  ['docs','chat','embed','convs'].forEach(t => {
    document.getElementById('tab-'+t).style.display = t===name ? 'block' : 'none';
    document.querySelector(`[data-tab="${t}"]`).classList.toggle('active', t===name);
  });
  clearInterval(pollTimer);
  if (name==='convs'){ loadConvs(); pollTimer = setInterval(loadConvs, 5000); }
}
async function loadDocs(){
  const d = await api(`/api/projects/${current.id}/documents`);
  document.getElementById('docList').innerHTML = d.documents.length
    ? `<table><thead><tr><th>File</th><th>Chunks</th><th>Size</th></tr></thead><tbody>` +
      d.documents.map(x=>`<tr>
        <td><span class="file-cell"><span class="file-icon">${ICONS.file}</span>${esc(x.filename)}</span></td>
        <td>${x.chunks}</td><td class="cell-muted">${(x.size/1024).toFixed(1)} KB</td></tr>`).join('') +
      '</tbody></table>'
    : `<div class="empty-inline">No documents yet. Upload one above so the chatbot has knowledge to answer from.</div>`;
}
function upload(){
  const f = document.getElementById('file').files[0];
  if (!f) return alert('Choose a file first');
  const reader = new FileReader();
  reader.onload = async () => {
    try {
      const b64 = reader.result.split(',')[1];
      const d = await api(`/api/projects/${current.id}/documents`, {method:'POST',
        body: JSON.stringify({filename: f.name, content_base64: b64})});
      document.getElementById('upMsg').innerHTML =
        `<span class="ok">Indexed ${esc(d.document.filename)} into ${d.document.chunks} chunks.</span>`;
      loadDocs();
    } catch(e){ document.getElementById('upMsg').innerHTML = `<span class="err">${esc(e.message)}</span>`; }
  };
  reader.readAsDataURL(f);
}
async function ask(){
  const q = document.getElementById('q').value.trim(); if(!q) return;
  document.getElementById('q').value='';
  const box = document.getElementById('chatMsgs');
  const empty = box.querySelector('.chat-empty'); if (empty) empty.remove();
  box.innerHTML += `<div class="msg user">${esc(q)}</div>`;
  box.scrollTop = box.scrollHeight;
  try {
    const d = await api(`/api/projects/${current.id}/chat`, {method:'POST',
      body: JSON.stringify({question: q, session_id: 'dashboard-test'})});
    const src = d.citations.length ? `<div class="src">Sources: ${d.citations.map(c=>`[${c.n}] ${esc(c.document)} (chunk ${c.chunk}, score ${c.score})`).join(' · ')}</div>` : '';
    box.innerHTML += `<div class="msg assistant">${esc(d.answer)}${src}</div>`;
  } catch(e){ box.innerHTML += `<div class="msg assistant err">${esc(e.message)}</div>`; }
  box.scrollTop = box.scrollHeight;
}
function copyEmbed(){
  navigator.clipboard.writeText(document.getElementById('embedCode').textContent);
  document.getElementById('copyMsg').textContent = 'Copied to clipboard.';
  setTimeout(() => { document.getElementById('copyMsg').textContent = ''; }, 2500);
}
async function loadConvs(){
  const d = await api(`/api/projects/${current.id}/conversations`);
  document.getElementById('convList').innerHTML = d.conversations.length
    ? `<table><thead><tr><th>Session</th><th>Source</th><th>Messages</th><th>Last message</th><th>Updated</th></tr></thead><tbody>` +
      d.conversations.map(c=>`<tr class="conv" onclick="viewConv(${c.id})"><td>${esc(c.session_id)}</td>
        <td><span class="source-badge">${esc(c.source)}</span></td><td>${c.messages}</td>
        <td class="cell-muted">${esc((c.last_message||'').slice(0,70))}</td>
        <td class="cell-muted">${new Date(c.updated*1000).toLocaleTimeString()}</td></tr>`).join('') +
      '</tbody></table>'
    : `<div class="empty-inline">No conversations yet. Use the test chat, or embed the widget on a website.</div>`;
}
async function viewConv(id){
  const d = await api(`/api/projects/${current.id}/conversations/${id}`);
  document.getElementById('convView').innerHTML = '<h3>Conversation history</h3><div class="conversation-thread">' +
    d.messages.map(m =>
    `<div class="msg ${m.role}">${esc(m.content)}${m.citations.length?`<div class="src">Sources: ${m.citations.map(c=>'['+c.n+'] '+esc(c.document)).join(', ')}</div>`:''}</div>`).join('') +
    '</div>';
}
async function deleteProject(){
  if (!confirm('Delete this project, its documents and conversations?')) return;
  await api(`/api/projects/${current.id}`, {method:'DELETE'}); back();
}
if (token) loadDash().catch(() => { token=''; localStorage.removeItem('kb_token'); });
