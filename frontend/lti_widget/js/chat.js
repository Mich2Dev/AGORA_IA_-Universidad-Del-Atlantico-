// ══════════════════════════════════════════════════════
// TEMA DARK / LIGHT
// ══════════════════════════════════════════════════════
function loadTheme() {
  const saved = localStorage.getItem('arhia_theme') || 'dark';
  document.documentElement.setAttribute('data-theme', saved);
  document.getElementById('btn-theme').textContent = saved === 'dark' ? '🌙' : '☀️';
}

function toggleTheme() {
  const current = document.documentElement.getAttribute('data-theme');
  const next = current === 'dark' ? 'light' : 'dark';
  document.documentElement.setAttribute('data-theme', next);
  document.getElementById('btn-theme').textContent = next === 'dark' ? '🌙' : '☀️';
  localStorage.setItem('arhia_theme', next);
}

// ══════════════════════════════════════════════════════
// MODAL — reemplaza confirm/alert
// ══════════════════════════════════════════════════════
function showModal({ icon='💬', title, sub='', input=false, inputPlaceholder='', inputValue='', confirmText='Confirmar', confirmClass='btn-modal-confirm', cancelText='Cancelar', onConfirm, onCancel }) {
  const overlay = document.getElementById('modal-overlay');
  document.getElementById('modal-icon').textContent = icon;
  document.getElementById('modal-title').textContent = title;
  document.getElementById('modal-sub').textContent = sub;

  const inp = document.getElementById('modal-input');
  if (input) {
    inp.style.display = 'block';
    inp.placeholder = inputPlaceholder;
    inp.value = inputValue;
    setTimeout(() => { inp.focus(); inp.select(); }, 150);
  } else {
    inp.style.display = 'none';
  }

  const actions = document.getElementById('modal-actions');
  actions.innerHTML = '';

  if (cancelText) {
    const btnCancel = document.createElement('button');
    btnCancel.className = 'btn-modal-cancel';
    btnCancel.textContent = cancelText;
    btnCancel.onclick = () => { hideModal(); if (onCancel) onCancel(); };
    actions.appendChild(btnCancel);
  }

  const btnConfirm = document.createElement('button');
  btnConfirm.className = confirmClass;
  btnConfirm.textContent = confirmText;
  btnConfirm.onclick = () => {
    const val = input ? inp.value.trim() : null;
    hideModal();
    if (onConfirm) onConfirm(val);
  };
  actions.appendChild(btnConfirm);

  // Enter en input confirma
  inp.onkeydown = (e) => { if (e.key === 'Enter') btnConfirm.click(); if (e.key === 'Escape') btnCancel?.click(); };

  overlay.classList.add('show');
}

function hideModal() {
  document.getElementById('modal-overlay').classList.remove('show');
}

// ══════════════════════════════════════════════════════
// TOAST — notificaciones elegantes
// ══════════════════════════════════════════════════════
function showToast(message, type='info', duration=3000) {
  const container = document.getElementById('toast-container');
  const toast = document.createElement('div');
  toast.className = `toast ${type}`;
  toast.textContent = message;
  container.appendChild(toast);
  setTimeout(() => {
    toast.style.opacity = '0';
    toast.style.transform = 'translateY(8px)';
    toast.style.transition = 'opacity 0.3s, transform 0.3s';
    setTimeout(() => toast.remove(), 300);
  }, duration);
}

// ══════════════════════════════════════════════════════
// SESION
// ══════════════════════════════════════════════════════
const rawSession = document.getElementById('arhia-session-data').textContent.trim();
let SESSION = {};
try { SESSION = JSON.parse(rawSession === '__ARHIA_SESSION__' ? '{}' : rawSession); } catch(e) {}

const IS_DEV = !SESSION.atk_token && (
  ['localhost','127.0.0.1'].includes(window.location.hostname) ||
  window.location.hostname.includes('ngrok') ||
  window.location.hostname.includes('ngrok-free')
);
if (IS_DEV) {
  const token = localStorage.getItem('arhia_token');
  const loginAt = parseInt(localStorage.getItem('arhia_login_time') || '0');
  if (token) {
    SESSION = {
      atk_token: token, mcp_base: window.location.origin,
      student_id: localStorage.getItem('arhia_student_id') || '',
      name: localStorage.getItem('arhia_student_name') || 'Estudiante',
    };
  } else {
    window.location.href = '/widget/login.html';
  }
}

let MCP_BASE     = SESSION.mcp_base  || window.location.origin;
let ATK_TOKEN    = SESSION.atk_token || '';
let STUDENT_NAME = SESSION.name      || 'Estudiante';
let STUDENT_ID   = SESSION.student_id || localStorage.getItem('arhia_student_id') || '';

// ══════════════════════════════════════════════════════
// ESTADO GLOBAL
// ══════════════════════════════════════════════════════
let activeCourseId = null;
let isThinking = false, tokenTimer = null;

// Chat activo
let activeChatId   = null;
let activeMessages = [];   // mensajes del chat activo en memoria

// ══════════════════════════════════════════════════════
// PERSISTENCIA DE CHATS — DB backend + localStorage fallback
// Los chats se guardan en SQLite por usuario.
// localStorage solo como caché local para velocidad.
// ══════════════════════════════════════════════════════
function getChatsKey() {
  const sid = STUDENT_ID || localStorage.getItem('arhia_student_id') || 'anon';
  return `arhia_chats_${sid}`;
}

// ── Caché local ──
function loadChats() {
  try { return JSON.parse(localStorage.getItem(getChatsKey()) || '[]'); } catch { return []; }
}
function saveChats(chats) {
  localStorage.setItem(getChatsKey(), JSON.stringify(chats));
}
function getChatById(id) {
  return loadChats().find(c => c.id === id) || null;
}

// ── API DB ──
async function dbLoadChats() {
  try {
    const data = await mcp('GET', '/api/v1/chats');
    // Mapear formato DB → formato local
    const chats = data.map(c => ({
      id: c.id,
      name: c.title,
      named: true,
      created: new Date(c.created_at).getTime(),
      updated: new Date(c.updated_at).getTime(),
      messages: (c.messages || []).map(m => ({role: m.role, content: m.content})),
      session_id: null,
    }));
    saveChats(chats); // actualizar caché local
    return chats;
  } catch(e) {
    // Fallback a localStorage si la DB no responde
    return loadChats();
  }
}

async function dbCreateChat(name) {
  try {
    const data = await mcp('POST', '/api/v1/chats', {title: name || 'Chat general'});
    const chat = {
      id: data.id,
      name: data.title,
      named: false,
      created: new Date(data.created_at).getTime(),
      updated: new Date(data.updated_at).getTime(),
      messages: [],
      session_id: null,
    };
    // Actualizar caché local
    const chats = loadChats();
    chats.unshift(chat);
    saveChats(chats);
    return chat;
  } catch(e) {
    // Fallback: crear solo en localStorage
    return createChatLocal(name);
  }
}

function createChatLocal(name) {
  const chats = loadChats();
  const chat = {
    id: `chat_${Date.now()}_${Math.random().toString(36).slice(2,7)}`,
    name: name || 'Chat general',
    named: false,
    created: Date.now(),
    updated: Date.now(),
    messages: [],
    session_id: null,
  };
  chats.unshift(chat);
  saveChats(chats);
  return chat;
}

async function dbDeleteChat(chatId) {
  try {
    await mcp('DELETE', `/api/v1/chats/${chatId}`);
  } catch(e) { /* silencioso */ }
  // Siempre borrar del caché local también
  const chats = loadChats().filter(c => c.id !== chatId);
  saveChats(chats);
}

async function dbSaveMessage(chatId, role, content) {
  try {
    await mcp('POST', `/api/v1/chats/${chatId}/messages`, {role, content});
  } catch(e) { /* silencioso — el mensaje ya está en memoria */ }
}

async function dbUpdateTitle(chatId, title) {
  try {
    await mcp('PUT', `/api/v1/chats/${chatId}/title`, {title});
  } catch(e) { /* silencioso */ }
}

function updateChatMessages(chatId, messages, sessionId) {
  const chats = loadChats();
  const idx = chats.findIndex(c => c.id === chatId);
  if (idx >= 0) {
    chats[idx].messages = messages;
    chats[idx].updated = Date.now();
    if (sessionId) chats[idx].session_id = sessionId;
    // Auto-título con el primer mensaje del usuario
    if (!chats[idx].named && messages.length > 0) {
      const firstUser = messages.find(m => m.role === 'user');
      if (firstUser) {
        const title = firstUser.content.slice(0, 40) + (firstUser.content.length > 40 ? '...' : '');
        chats[idx].name = title;
        chats[idx].named = true;
        dbUpdateTitle(chatId, title); // persistir título en DB
      }
    }
    saveChats(chats);
  }
}

// Alias para compatibilidad
function createChat(name) { return createChatLocal(name); }
function deleteChat(chatId) {
  const chats = loadChats().filter(c => c.id !== chatId);
  saveChats(chats);
  dbDeleteChat(chatId); // async, no bloquea
}

// ══════════════════════════════════════════════════════
// RENDER SIDEBAR
// ══════════════════════════════════════════════════════
function renderSidebar() {
  const chats = loadChats();
  const list  = document.getElementById('chat-list');
  list.innerHTML = '';

  if (chats.length === 0) {
    list.innerHTML = '<div style="padding:0.75rem 0.5rem;font-size:0.75rem;color:#1e2d45;text-align:center;">Sin chats aun</div>';
    return;
  }

  const label = document.createElement('div');
  label.className = 'chat-section-label';
  label.textContent = 'Conversaciones';
  list.appendChild(label);

  chats.forEach(chat => {
    const item = document.createElement('div');
    item.className = 'chat-item' + (chat.id === activeChatId ? ' active' : '');
    item.dataset.id = chat.id;

    const date = new Date(chat.updated);
    const dateStr = date.toLocaleDateString('es-CO', {day:'numeric', month:'short'});

    item.innerHTML = `
      <div class="chat-item-name">${escHtml(chat.name)}</div>
      <div class="chat-item-meta">
        <span>${dateStr}</span>
        <span>${chat.messages.length} msg</span>
      </div>
      <button class="chat-item-del" data-id="${chat.id}" title="Eliminar">✕</button>
    `;

    item.addEventListener('click', (e) => {
      if (e.target.classList.contains('chat-item-del')) return;
      openChat(chat.id);
      // Cerrar sidebar en móvil al seleccionar chat
      document.getElementById('sidebar').classList.remove('open');
      document.getElementById('sidebar-backdrop').classList.remove('show');
    });

    item.querySelector('.chat-item-del').addEventListener('click', (e) => {
      e.stopPropagation();
      showModal({
        icon: '🗑️',
        title: 'Eliminar chat',
        sub: `¿Eliminar "${escHtml(chat.name)}"? Esta acción no se puede deshacer.`,
        confirmText: 'Eliminar',
        confirmClass: 'btn-modal-danger',
        onConfirm: () => {
          deleteChat(chat.id);
          if (activeChatId === chat.id) { activeChatId = null; activeMessages = []; showEmptyState(); }
          renderSidebar();
          showToast('Chat eliminado', 'info');
        }
      });
    });

    list.appendChild(item);
  });
}

// ══════════════════════════════════════════════════════
// ABRIR / CREAR CHAT
// ══════════════════════════════════════════════════════
function showEmptyState() {
  document.getElementById('empty-state').style.display = 'flex';
  document.getElementById('quick-bar').style.display = 'none';
  document.getElementById('input-bar').style.display = 'none';
  document.getElementById('chat-title').textContent = 'Selecciona o crea un chat';
  document.getElementById('chat-messages').innerHTML = `
    <div class="empty-state" id="empty-state">
      <div class="empty-icon">💬</div>
      <div class="empty-title">Empieza una conversacion</div>
      <div class="empty-sub">Crea un nuevo chat para hablar con tu asistente sobre notas, materiales, tareas y mas.</div>
    </div>`;
}

function openChat(chatId) {
  const chat = getChatById(chatId);
  if (!chat) return;

  activeChatId   = chatId;
  activeMessages = [...(chat.messages || [])];

  document.getElementById('chat-title').textContent = chat.name;
  document.getElementById('quick-bar').style.display = 'flex';
  document.getElementById('input-bar').style.display = 'block';

  // Renderizar mensajes
  const container = document.getElementById('chat-messages');
  container.innerHTML = '';

  if (activeMessages.length === 0) {
    // Chat nuevo — saludo con contexto real si está disponible
    const courses = window._sessionCourses || [];
    const firstName = STUDENT_NAME.split(' ')[0];
    let greeting;
    if (courses.length > 0) {
      const greetings = [
        `¿Qué tal, ${firstName}? Tienes ${courses.length} cursos activos. ¿Arrancamos por alguno?`,
        `Hola ${firstName}! ${courses.length} cursos en el semestre. ¿Revisamos notas, tareas o algo más?`,
        `Buenas, ${firstName}. ¿En qué andas hoy? Puedo revisar tus cursos, notas o entregas.`,
      ];
      greeting = greetings[Math.floor(Math.random() * greetings.length)];
    } else {
      greeting = `Hola ${firstName}! ¿En qué te ayudo?`;
    }
    addBotBubble(greeting);
    activeMessages.push({role:'assistant', content: greeting});
    updateChatMessages(activeChatId, activeMessages, chat.session_id);
  } else {
    // Restaurar historial
    addSystemBubble('— Historial del chat —');
    for (const msg of activeMessages) {
      if (msg.role === 'user') addUserBubble(msg.content);
      else if (msg.role === 'assistant') addBotBubble(msg.content);
    }
    addSystemBubble('— Continuando —');
  }

  renderSidebar();
  scrollBottom();
  document.getElementById('user-input').focus();
}

document.getElementById('btn-new-chat').addEventListener('click', () => {
  showModal({
    icon: '💬',
    title: 'Nuevo chat',
    sub: 'Dale un nombre a esta conversación',
    input: true,
    inputPlaceholder: 'Ej: Notas de Narrativas, Tareas pendientes...',
    inputValue: '',
    confirmText: 'Crear',
    onConfirm: async (name) => {
      const title = name || 'Chat general';
      const chat = await dbCreateChat(title);
      renderSidebar();
      openChat(chat.id);
      showToast(`Chat "${title}" creado`, 'success');
    }
  });
});

// ══════════════════════════════════════════════════════
// INIT — igual que la versión original que funcionaba
// Carga perfil y cursos directamente con callTool
// ══════════════════════════════════════════════════════
document.addEventListener('DOMContentLoaded', async () => {
  console.log('[INIT] ATK_TOKEN:', ATK_TOKEN ? 'presente' : 'VACIO');
  console.log('[INIT] STUDENT_ID:', STUDENT_ID);
  console.log('[INIT] STUDENT_NAME:', STUDENT_NAME);

  if (!ATK_TOKEN) { showEmptyState(); setStatus('error'); return; }

  if (!STUDENT_ID) STUDENT_ID = localStorage.getItem('arhia_student_id') || '';

  // Mostrar nombre del localStorage inmediatamente
  const nombreLocal = localStorage.getItem('arhia_student_name') || STUDENT_NAME;
  STUDENT_NAME = nombreLocal;
  document.getElementById('user-name-display').textContent = STUDENT_NAME;
  document.getElementById('user-avatar-initial').textContent = STUDENT_NAME.charAt(0).toUpperCase();

  scheduleRenewal();
  fetchABBadge();

  // Cargar sidebar y abrir chat más reciente
  // Primero desde caché local (instantáneo), luego sincronizar con DB
  renderSidebar();
  const chatsLocal = loadChats();
  if (chatsLocal.length > 0) {
    openChat(chatsLocal[0].id);
  } else {
    const newChat = await dbCreateChat('Chat general');
    renderSidebar();
    openChat(newChat.id);
  }
  setStatus('online');

  // Sincronizar con DB en background — actualiza sidebar con chats reales
  dbLoadChats().then(dbChats => {
    renderSidebar();
    // Si no hay chat activo aún, abrir el más reciente de DB
    if (!activeChatId && dbChats.length > 0) openChat(dbChats[0].id);
  }).catch(() => {});

  // Cargar perfil y cursos en paralelo (igual que la copia original)
  const [profileResult, coursesResult] = await Promise.allSettled([
    callTool('obtener_perfil_estudiante', {}, true),
    callTool('consultar_cursos_activos', {}, false),
  ]);

  console.log('[INIT] Perfil:', profileResult.status, profileResult.value?.name);
  console.log('[INIT] Cursos:', coursesResult.status, coursesResult.value?.length);

  if (profileResult.status === 'fulfilled' && profileResult.value?.name) {
    const {given='', family=''} = profileResult.value.name;
    const nombre = `${given} ${family}`.trim() || STUDENT_NAME;
    STUDENT_NAME = nombre;
    document.getElementById('user-name-display').textContent = STUDENT_NAME;
    document.getElementById('user-avatar-initial').textContent = STUDENT_NAME.charAt(0).toUpperCase();
  }

  if (coursesResult.status === 'fulfilled' && Array.isArray(coursesResult.value)) {
    window._sessionCourses = coursesResult.value;
    const n = coursesResult.value.length;
    document.getElementById('header-sub').textContent =
      `${n} curso${n!==1?'s':''} activo${n!==1?'s':''} · Univ. del Atlantico`;
  }
});

// ══════════════════════════════════════════════════════
// ENVIO DE MENSAJES
// ══════════════════════════════════════════════════════
document.getElementById('chat-form').addEventListener('submit', async e => {
  e.preventDefault();
  const inp = document.getElementById('user-input');
  const txt = inp.value.trim();
  if (!txt || isThinking || !activeChatId) return;
  inp.value = ''; autoResize(inp);
  await sendMessage(txt);
});

document.querySelectorAll('.quick-pill').forEach(btn =>
  btn.addEventListener('click', () => { if (!isThinking && activeChatId) sendMessage(btn.dataset.prompt); })
);

document.getElementById('user-input').addEventListener('input', function() { autoResize(this); });
document.getElementById('user-input').addEventListener('keydown', e => {
  if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); document.getElementById('chat-form').requestSubmit(); }
});

function autoResize(el) {
  el.style.height = 'auto';
  const newH = Math.min(el.scrollHeight, 120);
  el.style.height = newH + 'px';
  if (newH > 40) el.classList.add('expanded');
  else el.classList.remove('expanded');
}

async function sendMessage(text) {
  if (!ATK_TOKEN) { redirectLogin('Sin sesion.'); return; }
  addUserBubble(text);
  activeMessages.push({role:'user', content:text});
  if (activeMessages.length > 20) activeMessages.splice(0, activeMessages.length - 20);
  setThinking(true);

  // Guardar mensaje del usuario en DB ANTES de esperar respuesta
  // Así no se pierde aunque el LLM falle
  dbSaveMessage(activeChatId, 'user', text);

  // Mostrar indicador de "pensando" mientras espera
  const thinkingRow = addThinkingBubble();

  const chat = getChatById(activeChatId);
  try {
    let res = await mcp('POST', '/mcp/llm/query', {
      messages: activeMessages,
      tool_results: null,
      classification: 2,
      session_id: chat?.session_id || null,
    });

    // Si content vacío, reintentar una vez
    if (!res?.content) {
      await new Promise(r => setTimeout(r, 1500));
      res = await mcp('POST', '/mcp/llm/query', {
        messages: activeMessages,
        tool_results: null,
        classification: 2,
        session_id: chat?.session_id || null,
      });
    }

    thinkingRow.remove();
    const reply = res?.content || '';
    if (!reply) {
      addMsg('warn', 'No obtuve respuesta. Intenta de nuevo.');
    } else {
      addBotBubble(reply);
      activeMessages.push({role:'assistant', content:reply});
      updateChatMessages(activeChatId, activeMessages, res?.session_id || chat?.session_id);
      dbSaveMessage(activeChatId, 'assistant', reply);
      renderSidebar();
    }
  } catch (err) {
    thinkingRow.remove();
    if (err.message.includes('401')) { addMsg('error', 'Sesion expirada.'); redirectLogin('Sesion expirada.'); }
    else if (err.message.includes('429')) { addMsg('warn', 'Demasiadas consultas. Espera un momento.'); }
    else { addMsg('error', 'Error al procesar. Intenta de nuevo.'); }
  }
  setThinking(false);
  scrollBottom();
}

// ══════════════════════════════════════════════════════
// HTTP
// ══════════════════════════════════════════════════════
async function mcp(method, path, body) {
  const opts = {method, headers:{'Content-Type':'application/json','Authorization':`Bearer ${ATK_TOKEN}`}};
  if (body && method !== 'GET') opts.body = JSON.stringify(body);
  const res = await fetch(`${MCP_BASE}${path}`, opts);
  if (!res.ok) { const txt = await res.text().catch(()=>''); throw new Error(`HTTP ${res.status}: ${txt.slice(0,150)}`); }
  return res.json();
}

// ══════════════════════════════════════════════════════
// UI HELPERS
// ══════════════════════════════════════════════════════
function renderMd(text) {
  return escHtml(text)
    .replace(/\*\*(.+?)\*\*/g,'<strong>$1</strong>')
    .replace(/\*(.+?)\*/g,'<em>$1</em>')
    .replace(/^#{1,3} (.+)$/gm,'<strong>$1</strong>')
    .replace(/^[-•] (.+)$/gm,'<li>$1</li>')
    .replace(/(<li>.*<\/li>)/gs,'<ul>$1</ul>')
    .replace(/\n{2,}/g,'</p><p>')
    .replace(/\n/g,'<br>');
}

function addUserBubble(text) {
  const row = document.createElement('div');
  row.className = 'msg-row user';
  const av = document.createElement('div');
  av.className = 'msg-avatar user-av';
  av.innerHTML = `<svg viewBox="0 0 24 24"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>`;
  const bub = document.createElement('div'); bub.className = 'msg-bubble user'; bub.textContent = text;
  row.appendChild(bub); row.appendChild(av);
  document.getElementById('chat-messages').appendChild(row);
  scrollBottom();
}

function addBotBubble(text, streaming=false) {
  const row = document.createElement('div'); row.className = 'msg-row';
  const av = document.createElement('div');
  av.className = 'msg-avatar';
  av.innerHTML = `<svg viewBox="0 0 24 24"><rect x="3" y="11" width="18" height="10" rx="2"/><path d="M12 11V7"/><circle cx="12" cy="5" r="2"/><path d="M8 11V9a4 4 0 0 1 8 0v2"/></svg>`;
  const bub = document.createElement('div');
  bub.className = `msg-bubble bot${streaming?' cursor-blink':''}`;
  if (text) bub.innerHTML = renderMd(text);
  row.appendChild(av); row.appendChild(bub);
  document.getElementById('chat-messages').appendChild(row);
  scrollBottom(); return bub;
}

function addToolBubble(text, streaming=false) {
  const bub = document.createElement('div');
  bub.className = `msg-bubble tool${streaming?' cursor-blink':''}`;
  bub.textContent = text;
  document.getElementById('chat-messages').appendChild(bub);
  scrollBottom(); return bub;
}

function addThinkingBubble() {
  const row = document.createElement('div');
  row.className = 'msg-row';
  const av = document.createElement('div');
  av.className = 'msg-avatar';
  av.innerHTML = `<svg viewBox="0 0 24 24"><rect x="3" y="11" width="18" height="10" rx="2"/><path d="M12 11V7"/><circle cx="12" cy="5" r="2"/><path d="M8 11V9a4 4 0 0 1 8 0v2"/></svg>`;
  const bub = document.createElement('div');
  bub.className = 'thinking-bubble';
  bub.innerHTML = '<div class="thinking-dot"></div><div class="thinking-dot"></div><div class="thinking-dot"></div>';
  row.appendChild(av); row.appendChild(bub);
  document.getElementById('chat-messages').appendChild(row);
  scrollBottom();
  return row;
}

function addSystemBubble(text) {
  const bub = document.createElement('div');
  bub.className = 'msg-bubble system'; bub.textContent = text;
  document.getElementById('chat-messages').appendChild(bub);
}

function setThinking(v) {
  isThinking = v;
  document.getElementById('send-btn').disabled = v;
  document.getElementById('user-input').disabled = v;
}

function setStatus(state) {
  const dot = document.getElementById('status-dot');
  dot.className = 'status-dot' + (state==='online'?' online':state==='error'?' error':'');
}

function scrollBottom() { const el=document.getElementById('chat-messages'); el.scrollTop=el.scrollHeight; }
function escHtml(s) { return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }

// ══════════════════════════════════════════════════════
// SESION / RENOVACION
// ══════════════════════════════════════════════════════
function clearSessionData() {
  ['arhia_token','arhia_student_id','arhia_student_name','arhia_login_time'].forEach(k=>localStorage.removeItem(k));
}

function redirectLogin(msg) {
  setTimeout(() => { clearSessionData(); window.location.href = '/widget/login.html'; }, 1500);
}

function scheduleRenewal() {
  if (tokenTimer) clearTimeout(tokenTimer);
  const loginAt = parseInt(localStorage.getItem('arhia_login_time') || Date.now());
  const renewIn = Math.max(0, (25*60*1000) - (Date.now()-loginAt));
  tokenTimer = setTimeout(async () => {
    const sid = localStorage.getItem('arhia_student_id');
    if (!sid) return;
    try {
      const r = await fetch(`${MCP_BASE}/mcp/auth/login`, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({student_id:sid})});
      if (r.ok) {
        const d = await r.json();
        ATK_TOKEN = d.token;
        localStorage.setItem('arhia_token', d.token);
        localStorage.setItem('arhia_login_time', Date.now().toString());
        scheduleRenewal();
      } else redirectLogin();
    } catch { redirectLogin(); }
  }, renewIn);
}

async function fetchABBadge() {
  try {
    const r = await mcp('GET', '/mcp/ab/status');
    if (r?.branch) {
      const badge = document.getElementById('branch-badge');
      badge.textContent = `Rama ${r.branch} · ${r.model_id.split('-').slice(0,2).join(' ')}`;
      badge.style.display = 'inline-block';
    }
  } catch {}
}

document.getElementById('logout-btn').addEventListener('click', () => {
  showModal({
    icon: '👋',
    title: '¿Cerrar sesión?',
    sub: 'Tu historial de chats quedará guardado para la próxima vez.',
    confirmText: 'Cerrar sesión',
    confirmClass: 'btn-modal-danger',
    onConfirm: () => {
      if (ATK_TOKEN) fetch(`${MCP_BASE}/mcp/auth/logout`,{method:'POST',headers:{'Authorization':`Bearer ${ATK_TOKEN}`,'Content-Type':'application/json'}}).catch(()=>{});
      clearSessionData();
      window.location.href = '/widget/login.html';
    }
  });
});

// Botón logout móvil (en el header)
document.getElementById('logout-btn-mobile').addEventListener('click', () => {
  showModal({
    icon: '👋',
    title: '¿Cerrar sesión?',
    sub: 'Tu historial quedará guardado.',
    confirmText: 'Cerrar sesión',
    confirmClass: 'btn-modal-danger',
    onConfirm: () => {
      if (ATK_TOKEN) fetch(`${MCP_BASE}/mcp/auth/logout`,{method:'POST',headers:{'Authorization':`Bearer ${ATK_TOKEN}`,'Content-Type':'application/json'}}).catch(()=>{});
      clearSessionData();
      window.location.href = '/widget/login.html';
    }
  });
});

document.getElementById('btn-theme').addEventListener('click', toggleTheme);
document.getElementById('btn-menu').addEventListener('click', () => {
  document.getElementById('sidebar').classList.toggle('open');
  document.getElementById('sidebar-backdrop').classList.toggle('show');
});
document.getElementById('sidebar-backdrop').addEventListener('click', () => {
  document.getElementById('sidebar').classList.remove('open');
  document.getElementById('sidebar-backdrop').classList.remove('show');
});

// Aplicar tema al cargar
loadTheme();

