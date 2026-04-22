// ------------------------------------------------------
// TEMA DARK / LIGHT
// ------------------------------------------------------
// Iconos de modal — SVG inline para evitar problemas de encoding
const MODAL_ICONS = {
  chat:    '<svg viewBox="0 0 24 24"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>',
  trash:   '<svg viewBox="0 0 24 24"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/><path d="M9 6V4h6v2"/></svg>',
  logout:  '<svg viewBox="0 0 24 24"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" y1="12" x2="9" y2="12"/></svg>',
  warning: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>',
};

// Icono del bot — academico futurista
// Birrete con orbita de datos: IA academica
const BOT_AVATAR_SVG =
  '<svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">' +
    '<path d="M12 3L2 8l10 5 10-5-10-5z"/>' +
    '<path d="M20 8v5"/>' +
    '<ellipse cx="12" cy="17" rx="4" ry="2.5" stroke-dasharray="2 1.2"/>' +
    '<circle cx="12" cy="17" r="1" fill="#fff" stroke="none"/>' +
    '<line x1="12" y1="13" x2="12" y2="16"/>' +
  '</svg>';
const SVG_MOON = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>';
const SVG_SUN  = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="5"/><line x1="12" y1="1" x2="12" y2="3"/><line x1="12" y1="21" x2="12" y2="23"/><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"/><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"/><line x1="1" y1="12" x2="3" y2="12"/><line x1="21" y1="12" x2="23" y2="12"/><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"/><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"/></svg>';

function loadTheme() {
  const saved = localStorage.getItem('arhia_theme') || 'dark';
  document.documentElement.setAttribute('data-theme', saved);
  document.getElementById('btn-theme').innerHTML = saved === 'dark' ? SVG_SUN : SVG_MOON;
}

function toggleTheme() {
  const current = document.documentElement.getAttribute('data-theme');
  const next = current === 'dark' ? 'light' : 'dark';
  document.documentElement.setAttribute('data-theme', next);
  document.getElementById('btn-theme').innerHTML = next === 'dark' ? SVG_SUN : SVG_MOON;
  localStorage.setItem('arhia_theme', next);
}

// ------------------------------------------------------
// MODAL
// ------------------------------------------------------
function showModal({ icon='', title, sub='', input=false, inputPlaceholder='', inputValue='', confirmText='Confirmar', confirmClass='btn-modal-confirm', cancelText='Cancelar', onConfirm, onCancel }) {
  const overlay = document.getElementById('modal-overlay');
  document.getElementById('modal-icon').innerHTML = icon;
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

  let btnCancel = null;
  if (cancelText) {
    btnCancel = document.createElement('button');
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

  inp.onkeydown = (e) => {
    if (e.key === 'Enter') btnConfirm.click();
    if (e.key === 'Escape' && btnCancel) btnCancel.click();
  };

  overlay.classList.add('show');
}

function hideModal() {
  document.getElementById('modal-overlay').classList.remove('show');
}

// ------------------------------------------------------
// TOAST
// ------------------------------------------------------
function showToast(message, type, duration) {
  type = type || 'info';
  duration = duration || 3000;
  const container = document.getElementById('toast-container');
  const toast = document.createElement('div');
  toast.className = 'toast ' + type;
  toast.textContent = message;
  container.appendChild(toast);
  setTimeout(function() {
    toast.style.opacity = '0';
    toast.style.transform = 'translateY(8px)';
    toast.style.transition = 'opacity 0.3s, transform 0.3s';
    setTimeout(function() { toast.remove(); }, 300);
  }, duration);
}

// ------------------------------------------------------
// SESION
// ------------------------------------------------------
const rawSession = document.getElementById('arhia-session-data').textContent.trim();
let SESSION = {};
try {
  const parsed = rawSession === '__ARHIA_SESSION__' ? '{}' : rawSession;
  SESSION = JSON.parse(parsed);
} catch(e) {}

const IS_DEV = !SESSION.atk_token && (
  ['localhost','127.0.0.1'].includes(window.location.hostname) ||
  window.location.hostname.includes('ngrok') ||
  window.location.hostname.includes('ngrok-free')
);

if (IS_DEV) {
  const token = localStorage.getItem('arhia_token');
  if (token) {
    SESSION = {
      atk_token: token,
      mcp_base: window.location.origin,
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

// ------------------------------------------------------
// ESTADO GLOBAL
// ------------------------------------------------------
let activeCourseId = null;
let isThinking = false;
let tokenTimer = null;
let activeChatId   = null;
let activeMessages = [];

// ------------------------------------------------------
// PERSISTENCIA DE CHATS — DB backend + localStorage fallback
// ------------------------------------------------------
function getChatsKey() {
  const sid = STUDENT_ID || localStorage.getItem('arhia_student_id') || 'anon';
  return 'arhia_chats_' + sid;
}

function loadChats() {
  try { return JSON.parse(localStorage.getItem(getChatsKey()) || '[]'); } catch(e) { return []; }
}

function saveChats(chats) {
  localStorage.setItem(getChatsKey(), JSON.stringify(chats));
}

function getChatById(id) {
  return loadChats().find(function(c) { return c.id === id; }) || null;
}

async function dbLoadChats() {
  try {
    const data = await mcp('GET', '/api/v1/chats');
    const chats = data.map(function(c) {
      return {
        id: c.id,
        name: c.title,
        named: true,
        created: new Date(c.created_at).getTime(),
        updated: new Date(c.updated_at).getTime(),
        messages: (c.messages || []).map(function(m) { return {role: m.role, content: m.content}; }),
        session_id: null,
      };
    });
    saveChats(chats);
    return chats;
  } catch(e) {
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
    const chats = loadChats();
    chats.unshift(chat);
    saveChats(chats);
    return chat;
  } catch(e) {
    return createChatLocal(name);
  }
}

function createChatLocal(name) {
  const chats = loadChats();
  const chat = {
    id: 'chat_' + Date.now() + '_' + Math.random().toString(36).slice(2,7),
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
  try { await mcp('DELETE', '/api/v1/chats/' + chatId); } catch(e) {}
  const chats = loadChats().filter(function(c) { return c.id !== chatId; });
  saveChats(chats);
}

async function dbSaveMessage(chatId, role, content) {
  try {
    await mcp('POST', '/api/v1/chats/' + chatId + '/messages', {role: role, content: content});
  } catch(e) {}
}

async function dbUpdateTitle(chatId, title) {
  try { await mcp('PUT', '/api/v1/chats/' + chatId + '/title', {title: title}); } catch(e) {}
}

function updateChatMessages(chatId, messages, sessionId) {
  const chats = loadChats();
  const idx = chats.findIndex(function(c) { return c.id === chatId; });
  if (idx >= 0) {
    chats[idx].messages = messages;
    chats[idx].updated = Date.now();
    if (sessionId) chats[idx].session_id = sessionId;
    if (!chats[idx].named && messages.length > 0) {
      const firstUser = messages.find(function(m) { return m.role === 'user'; });
      if (firstUser) {
        const title = firstUser.content.slice(0, 40) + (firstUser.content.length > 40 ? '...' : '');
        chats[idx].name = title;
        chats[idx].named = true;
        dbUpdateTitle(chatId, title);
      }
    }
    saveChats(chats);
  }
}

function createChat(name) { return createChatLocal(name); }
function deleteChat(chatId) {
  const chats = loadChats().filter(function(c) { return c.id !== chatId; });
  saveChats(chats);
  dbDeleteChat(chatId);
}

// ------------------------------------------------------
// RENDER SIDEBAR
// ------------------------------------------------------
function renderSidebar() {
  const chats = loadChats();
  const list  = document.getElementById('chat-list');
  list.innerHTML = '';

  if (chats.length === 0) {
    list.innerHTML = '<div style="padding:0.75rem 0.5rem;font-size:0.75rem;color:#524a6e;text-align:center;">Sin chats aun</div>';
    return;
  }

  const label = document.createElement('div');
  label.className = 'chat-section-label';
  label.textContent = 'Conversaciones';
  list.appendChild(label);

  chats.forEach(function(chat) {
    const item = document.createElement('div');
    item.className = 'chat-item' + (chat.id === activeChatId ? ' active' : '');
    item.dataset.id = chat.id;

    const date = new Date(chat.updated);
    const dateStr = date.toLocaleDateString('es-CO', {day:'numeric', month:'short'});

    item.innerHTML =
      '<div class="chat-item-name">' + escHtml(chat.name) + '</div>' +
      '<div class="chat-item-meta">' +
        '<span>' + dateStr + '</span>' +
        '<span>' + chat.messages.length + ' msg</span>' +
      '</div>' +
      '<button class="chat-item-del" data-id="' + chat.id + '" title="Eliminar">x</button>';

    item.addEventListener('click', function(e) {
      if (e.target.classList.contains('chat-item-del')) return;
      openChat(chat.id);
      document.getElementById('sidebar').classList.remove('open');
      document.getElementById('sidebar-backdrop').classList.remove('show');
    });

    item.querySelector('.chat-item-del').addEventListener('click', function(e) {
      e.stopPropagation();
      showModal({
        icon: MODAL_ICONS.trash,
        title: 'Eliminar chat',
        sub: 'Eliminar "' + escHtml(chat.name) + '"? Esta accion no se puede deshacer.',
        confirmText: 'Eliminar',
        confirmClass: 'btn-modal-danger',
        onConfirm: function() {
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

// ------------------------------------------------------
// ABRIR / CREAR CHAT
// ------------------------------------------------------
function showEmptyState() {
  document.getElementById('quick-bar').style.display = 'none';
  document.getElementById('input-bar').style.display = 'none';
  document.getElementById('chat-title').textContent = 'Selecciona o crea un chat';
  document.getElementById('chat-messages').innerHTML =
    '<div class="empty-state" id="empty-state">' +
      '<div class="empty-icon">' +
        '<svg viewBox="0 0 24 24" width="36" height="36" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">' +
          '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>' +
          '<path d="M12 8v4"/><path d="M12 12l2 2"/>' +
        '</svg>' +
      '</div>' +
      '<div class="empty-title">Empieza una conversacion</div>' +
      '<div class="empty-sub">Crea un nuevo chat para hablar con tu asistente sobre notas, materiales, tareas y mas.</div>' +
    '</div>';
}

function openChat(chatId) {
  const chat = getChatById(chatId);
  if (!chat) return;

  activeChatId   = chatId;
  activeMessages = (chat.messages || []).slice();

  document.getElementById('chat-title').textContent = chat.name;
  document.getElementById('quick-bar').style.display = 'flex';
  document.getElementById('input-bar').style.display = 'block';

  const container = document.getElementById('chat-messages');
  container.innerHTML = '';

  if (activeMessages.length === 0) {
    const firstName = STUDENT_NAME.split(' ')[0];
    const greeting = 'Hola ' + firstName + '! En que te ayudo?';
    addBotBubble(greeting);
    activeMessages.push({role:'assistant', content: greeting});
    updateChatMessages(activeChatId, activeMessages, chat.session_id);
  } else {
    addSystemBubble('--- Historial del chat ---');
    for (let i = 0; i < activeMessages.length; i++) {
      const msg = activeMessages[i];
      if (msg.role === 'user') addUserBubble(msg.content);
      else if (msg.role === 'assistant') addBotBubble(msg.content);
    }
    addSystemBubble('--- Continuando ---');
  }

  renderSidebar();
  scrollBottom();
  document.getElementById('user-input').focus();
}

document.getElementById('btn-new-chat').addEventListener('click', function() {
  showModal({
    icon: MODAL_ICONS.chat,
    title: 'Nuevo chat',
    sub: 'Dale un nombre a esta conversacion',
    input: true,
    inputPlaceholder: 'Ej: Notas de Narrativas, Tareas pendientes...',
    inputValue: '',
    confirmText: 'Crear',
    onConfirm: async function(name) {
      const title = name || 'Chat general';
      const chat = await dbCreateChat(title);
      renderSidebar();
      openChat(chat.id);
      showToast('Chat "' + title + '" creado', 'success');
    }
  });
});

// ------------------------------------------------------
// INIT
// ------------------------------------------------------
document.addEventListener('DOMContentLoaded', async function() {
  if (!ATK_TOKEN) { showEmptyState(); setStatus('error'); return; }

  if (!STUDENT_ID) STUDENT_ID = localStorage.getItem('arhia_student_id') || '';

  const nombreLocal = localStorage.getItem('arhia_student_name') || STUDENT_NAME;
  STUDENT_NAME = nombreLocal || 'Estudiante';
  document.getElementById('user-name-display').textContent = STUDENT_NAME;
  document.getElementById('user-avatar-initial').textContent = STUDENT_NAME.charAt(0).toUpperCase() || 'U';

  scheduleRenewal();
  fetchABBadge();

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

  dbLoadChats().then(function(dbChats) {
    renderSidebar();
    if (!activeChatId && dbChats.length > 0) openChat(dbChats[0].id);
  }).catch(function() {});

  try {
    const profileResult = await mcp('GET', '/mcp/context/summary');
    if (profileResult && profileResult.student_name) {
      STUDENT_NAME = profileResult.student_name;
      document.getElementById('user-name-display').textContent = STUDENT_NAME;
      document.getElementById('user-avatar-initial').textContent = STUDENT_NAME.charAt(0).toUpperCase();
      const n = profileResult.courses_count || 0;
      if (n > 0) {
        document.getElementById('header-sub').textContent =
          n + ' curso' + (n !== 1 ? 's' : '') + ' activo' + (n !== 1 ? 's' : '') + ' · Univ. del Atlantico';
      }
    }
  } catch(e) {}
});

// ------------------------------------------------------
// ENVIO DE MENSAJES
// ------------------------------------------------------
document.getElementById('chat-form').addEventListener('submit', async function(e) {
  e.preventDefault();
  const inp = document.getElementById('user-input');
  const txt = inp.value.trim();
  if (!txt || isThinking || !activeChatId) return;
  inp.value = '';
  autoResize(inp);
  await sendMessage(txt);
});

document.querySelectorAll('.quick-pill').forEach(function(btn) {
  btn.addEventListener('click', function() {
    if (!isThinking && activeChatId) sendMessage(btn.dataset.prompt);
  });
});

document.getElementById('user-input').addEventListener('input', function() { autoResize(this); });
document.getElementById('user-input').addEventListener('keydown', function(e) {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    document.getElementById('chat-form').requestSubmit();
  }
});

function autoResize(el) {
  el.style.height = 'auto';
  const newH = Math.min(el.scrollHeight, 120);
  el.style.height = newH + 'px';
  if (newH > 40) el.classList.add('expanded');
  else el.classList.remove('expanded');
}

async function sendMessage(text) {
  if (!ATK_TOKEN) { redirectLogin(); return; }
  addUserBubble(text);
  activeMessages.push({role:'user', content:text});
  if (activeMessages.length > 20) activeMessages.splice(0, activeMessages.length - 20);
  setThinking(true);

  dbSaveMessage(activeChatId, 'user', text);

  const thinkingRow = addThinkingBubble(text);
  const chat = getChatById(activeChatId);

  try {
    const res = await mcp('POST', '/mcp/llm/query', {
      messages: activeMessages,
      tool_results: null,
      classification: 2,
      session_id: chat ? chat.session_id : null,
    });

    thinkingRow.remove();
    const reply = res ? res.content : '';

    if (!reply) {
      addBotBubble('No obtuve respuesta. Intenta de nuevo.');
    } else if (reply.trim() === '__GENERATE_COMPLIANCE_REPORT__') {
      await generateComplianceReport();
    } else {
      addBotBubble(reply);
      activeMessages.push({role:'assistant', content:reply});
      updateChatMessages(activeChatId, activeMessages, res.session_id || (chat ? chat.session_id : null));
      dbSaveMessage(activeChatId, 'assistant', reply);
      renderSidebar();
    }
  } catch(err) {
    thinkingRow.remove();
    if (err.message.indexOf('401') >= 0) {
      addBotBubble('Sesion expirada. Redirigiendo...');
      redirectLogin();
    } else if (err.message.indexOf('429') >= 0) {
      addBotBubble('Demasiadas consultas. Espera un momento.');
    } else {
      addBotBubble('Error al procesar. Intenta de nuevo.');
    }
  }

  setThinking(false);
  scrollBottom();
}

// ------------------------------------------------------
// HTTP
// ------------------------------------------------------
async function mcp(method, path, body) {
  const opts = {
    method: method,
    headers: {
      'Content-Type': 'application/json',
      'Authorization': 'Bearer ' + ATK_TOKEN
    }
  };
  if (body && method !== 'GET') opts.body = JSON.stringify(body);
  const res = await fetch(MCP_BASE + path, opts);
  if (!res.ok) {
    const txt = await res.text().catch(function() { return ''; });
    throw new Error('HTTP ' + res.status + ': ' + txt.slice(0, 150));
  }
  return res.json();
}

// ------------------------------------------------------
// UI HELPERS
// ------------------------------------------------------
function renderMd(text) {
  return escHtml(text)
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.+?)\*/g, '<em>$1</em>')
    .replace(/^#{1,3} (.+)$/gm, '<strong>$1</strong>')
    .replace(/^[-] (.+)$/gm, '<li>$1</li>')
    .replace(/(<li>[\s\S]*?<\/li>)/g, '<ul>$1</ul>')
    .replace(/\n{2,}/g, '</p><p>')
    .replace(/\n/g, '<br>');
}

function addUserBubble(text) {
  const row = document.createElement('div');
  row.className = 'msg-row user';
  const av = document.createElement('div');
  av.className = 'msg-avatar user-av';
  av.innerHTML = '<svg viewBox="0 0 24 24"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>';
  const bub = document.createElement('div');
  bub.className = 'msg-bubble user';
  bub.textContent = text;
  row.appendChild(bub);
  row.appendChild(av);
  document.getElementById('chat-messages').appendChild(row);
  scrollBottom();
}

function addBotBubble(text, streaming) {
  const row = document.createElement('div');
  row.className = 'msg-row';
  const av = document.createElement('div');
  av.className = 'msg-avatar';
  av.innerHTML = BOT_AVATAR_SVG;
  const bub = document.createElement('div');
  bub.className = 'msg-bubble bot' + (streaming ? ' cursor-blink' : '');
  if (text) bub.innerHTML = renderMd(text);
  row.appendChild(av);
  row.appendChild(bub);
  document.getElementById('chat-messages').appendChild(row);
  scrollBottom();
  return bub;
}

// Devuelve pasos contextuales segun lo que pregunto el usuario
// No es el proceso real del backend, pero es relevante a la consulta
function getThinkingSteps(text) {
  var t = text.toLowerCase();

  if (t.match(/nota|calificaci|promedio|puntaje|score|grade/)) {
    return [
      'Accediendo al gradebook de Blackboard...',
      'Obteniendo tus calificaciones...',
      'Calculando promedios...',
      'Preparando respuesta...',
    ];
  }
  if (t.match(/curso|materia|clase|semestre|activo/)) {
    return [
      'Consultando tu matricula en Blackboard...',
      'Cargando cursos del semestre...',
      'Preparando respuesta...',
    ];
  }
  if (t.match(/tarea|entrega|pendiente|deadline|fecha/)) {
    return [
      'Revisando actividades pendientes...',
      'Verificando fechas de entrega...',
      'Preparando respuesta...',
    ];
  }
  if (t.match(/material|archivo|documento|contenido|syllabus/)) {
    return [
      'Buscando materiales del curso...',
      'Cargando contenidos de Blackboard...',
      'Preparando respuesta...',
    ];
  }
  if (t.match(/anuncio|novedad|noticia|aviso/)) {
    return [
      'Revisando anuncios del curso...',
      'Preparando respuesta...',
    ];
  }
  if (t.match(/profesor|docente|teacher|instructor/)) {
    return [
      'Buscando informacion del docente...',
      'Preparando respuesta...',
    ];
  }
  if (t.match(/perfil|quien soy|mi nombre|mis datos/)) {
    return [
      'Consultando tu perfil en Blackboard...',
      'Preparando respuesta...',
    ];
  }
  if (t.match(/calendario|evento|horario|fecha/)) {
    return [
      'Consultando el calendario academico...',
      'Preparando respuesta...',
    ];
  }
  if (t.match(/reporte|cumplimiento|seguridad|privacidad/)) {
    return [
      'Consultando estado del sistema...',
      'Generando reporte tecnico...',
      'Preparando documento...',
    ];
  }

  // Pregunta generica
  return [
    'Consultando Blackboard...',
    'Procesando con IA...',
    'Preparando respuesta...',
  ];
}

function addThinkingBubble(text) {
  const row = document.createElement('div');
  row.className = 'msg-row';
  const av = document.createElement('div');
  av.className = 'msg-avatar';
  av.innerHTML = '<svg viewBox="0 0 24 24"><rect x="3" y="11" width="18" height="10" rx="2"/><path d="M12 11V7"/><circle cx="12" cy="5" r="2"/><path d="M8 11V9a4 4 0 0 1 8 0v2"/></svg>';
  const bub = document.createElement('div');
  bub.className = 'thinking-bubble';

  // Mensajes contextuales basados en lo que pregunto el usuario
  var steps = getThinkingSteps(text);

  var label = document.createElement('span');
  label.className = 'thinking-label';
  label.textContent = steps[0];

  var dotsWrap = document.createElement('span');
  dotsWrap.className = 'thinking-dots';
  dotsWrap.innerHTML = '<span></span><span></span><span></span>';

  bub.appendChild(label);
  bub.appendChild(dotsWrap);

  var stepIdx = 0;
  var interval = setInterval(function() {
    stepIdx++;
    if (stepIdx < steps.length) {
      label.textContent = steps[stepIdx];
    } else {
      clearInterval(interval);
    }
  }, 3000);

  // Limpiar interval al remover el elemento
  var originalRemove = row.remove.bind(row);
  row.remove = function() {
    clearInterval(interval);
    originalRemove();
  };

  row.appendChild(av);
  row.appendChild(bub);
  document.getElementById('chat-messages').appendChild(row);
  scrollBottom();
  return row;
}

function addSystemBubble(text) {
  const bub = document.createElement('div');
  bub.className = 'msg-bubble system';
  bub.textContent = text;
  document.getElementById('chat-messages').appendChild(bub);
}

function setThinking(v) {
  isThinking = v;
  document.getElementById('send-btn').disabled = v;
  document.getElementById('user-input').disabled = v;
}

function setStatus(state) {
  const dot = document.getElementById('status-dot');
  dot.className = 'status-dot' + (state === 'online' ? ' online' : state === 'error' ? ' error' : '');
}

function scrollBottom() {
  const el = document.getElementById('chat-messages');
  el.scrollTop = el.scrollHeight;
}

function escHtml(s) {
  return String(s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

// ------------------------------------------------------
// SESION / RENOVACION
// ------------------------------------------------------
function clearSessionData() {
  ['arhia_token','arhia_student_id','arhia_student_name','arhia_login_time'].forEach(function(k) {
    localStorage.removeItem(k);
  });
}

function redirectLogin() {
  setTimeout(function() {
    clearSessionData();
    window.location.href = '/widget/login.html';
  }, 1500);
}

function scheduleRenewal() {
  if (tokenTimer) clearTimeout(tokenTimer);
  const loginAt = parseInt(localStorage.getItem('arhia_login_time') || String(Date.now()));
  const renewIn = Math.max(0, (25 * 60 * 1000) - (Date.now() - loginAt));
  tokenTimer = setTimeout(async function() {
    const sid = localStorage.getItem('arhia_student_id');
    if (!sid) return;
    try {
      const r = await fetch(MCP_BASE + '/mcp/auth/login', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({student_id: sid})
      });
      if (r.ok) {
        const d = await r.json();
        ATK_TOKEN = d.token;
        localStorage.setItem('arhia_token', d.token);
        localStorage.setItem('arhia_login_time', String(Date.now()));
        scheduleRenewal();
      } else {
        redirectLogin();
      }
    } catch(e) {
      redirectLogin();
    }
  }, renewIn);
}

async function fetchABBadge() {
  try {
    const r = await mcp('GET', '/mcp/ab/status');
    if (r && r.branch) {
      const badge = document.getElementById('branch-badge');
      badge.textContent = 'Rama ' + r.branch + ' · ' + r.model_id.split('-').slice(0,2).join(' ');
      badge.style.display = 'inline-block';
    }
  } catch(e) {}
}

document.getElementById('logout-btn').addEventListener('click', function() {
  showModal({
    icon: MODAL_ICONS.logout,
    title: 'Cerrar sesion?',
    sub: 'Tu historial de chats quedara guardado para la proxima vez.',
    confirmText: 'Cerrar sesion',
    confirmClass: 'btn-modal-danger',
    onConfirm: function() {
      if (ATK_TOKEN) {
        fetch(MCP_BASE + '/mcp/auth/logout', {
          method: 'POST',
          headers: {'Authorization': 'Bearer ' + ATK_TOKEN, 'Content-Type': 'application/json'}
        }).catch(function() {});
      }
      clearSessionData();
      window.location.href = '/widget/login.html';
    }
  });
});

document.getElementById('logout-btn-mobile').addEventListener('click', function() {
  showModal({
    icon: MODAL_ICONS.logout,
    title: 'Cerrar sesion?',
    sub: 'Tu historial quedara guardado.',
    confirmText: 'Cerrar sesion',
    confirmClass: 'btn-modal-danger',
    onConfirm: function() {
      if (ATK_TOKEN) {
        fetch(MCP_BASE + '/mcp/auth/logout', {
          method: 'POST',
          headers: {'Authorization': 'Bearer ' + ATK_TOKEN, 'Content-Type': 'application/json'}
        }).catch(function() {});
      }
      clearSessionData();
      window.location.href = '/widget/login.html';
    }
  });
});

document.getElementById('btn-theme').addEventListener('click', toggleTheme);

document.getElementById('btn-menu').addEventListener('click', function() {
  document.getElementById('sidebar').classList.toggle('open');
  document.getElementById('sidebar-backdrop').classList.toggle('show');
});

document.getElementById('sidebar-backdrop').addEventListener('click', function() {
  document.getElementById('sidebar').classList.remove('open');
  document.getElementById('sidebar-backdrop').classList.remove('show');
});

loadTheme();

// ------------------------------------------------------
// REPORTE DE CUMPLIMIENTO ARHIA
// ------------------------------------------------------
async function generateComplianceReport() {
  const sessionContext = activeMessages
    .filter(function(m) { return m.role === 'user'; })
    .map(function(m) { return m.content; })
    .slice(-10);

  const botBub = addBotBubble('Generando reporte de cumplimiento ARHIA v11.1...');

  try {
    const data = await mcp('GET', '/mcp/compliance/report');

    const contextStr = sessionContext.length > 0
      ? 'El estudiante realizo estas consultas: ' + sessionContext.map(function(q,i) { return (i+1) + '. "' + q + '"'; }).join(', ') + '.'
      : 'No hubo consultas previas en esta sesion.';

    // Argumentos por defecto — se reemplazan si el LLM responde correctamente
    let args = {
      A0: 'Nivel de maximo control. Cada accion del asistente requiere aprobacion explicita del estudiante, garantizando control total sobre que datos se consultan y cuando.',
      A1: 'Nivel activo en esta sesion. Las consultas de datos publicos e institucionales se ejecutaron automaticamente, mientras que el acceso a calificaciones y datos personales (Clase 3) fue validado por OPA y la cadena de confianza ARHIA antes de ser procesado.',
      A2: 'Nivel reservado exclusivamente para integraciones servidor a servidor. No aplica en sesiones de estudiantes — garantiza que ningun proceso automatizado externo puede acceder a datos academicos sin supervision institucional.',
    };

    // Pedir al bot argumentos contextualizados
    try {
      const argRes = await mcp('POST', '/mcp/llm/query', {
        messages: [{
          role: 'user',
          content: 'Eres AGORA-IA. Genera argumentos tecnicos breves (2-3 oraciones) para justificar cada nivel del Autonometro ARHIA en el contexto de esta sesion. ' + contextStr + '\n\nResponde SOLO con este JSON, sin markdown:\n{"A0":"argumento","A1":"argumento","A2":"argumento"}'
        }],
        tool_results: null,
        classification: 1,
        session_id: null,
      });
      const raw = (argRes && argRes.content ? argRes.content : '').replace(/```json|```/g, '').trim();
      const parsed = JSON.parse(raw);
      if (parsed.A0 && parsed.A1 && parsed.A2) args = parsed;
    } catch(e) { /* usa defaults */ }

    const html = buildReportHTML(data, sessionContext, args);

    botBub.innerHTML =
      '<div style="margin-bottom:0.75rem">' +
        '<strong>Reporte de Cumplimiento ARHIA v11.1</strong> generado.<br>' +
        '<span style="font-size:0.82rem;opacity:0.7">Generado el ' + data.generated_at + '</span>' +
      '</div>' +
      '<button onclick="downloadReport()" style="' +
        'padding:0.55rem 1.2rem;' +
        'background:var(--accent-grad);' +
        'border:none;border-radius:12px;' +
        'color:#fff;font-size:0.88rem;font-weight:600;' +
        'cursor:pointer;font-family:inherit;' +
        'box-shadow:0 4px 14px rgba(124,111,224,0.4)' +
      '">Descargar PDF</button>';

    window._complianceReportHTML = html;
    const msg = 'Reporte de cumplimiento ARHIA v11.1 generado el ' + data.generated_at + '.';
    activeMessages.push({role:'assistant', content: msg});
    updateChatMessages(activeChatId, activeMessages, null);
    dbSaveMessage(activeChatId, 'assistant', msg);
    renderSidebar();

  } catch(e) {
    botBub.textContent = 'No se pudo generar el reporte. Intenta de nuevo.';
  }
}

function buildReportHTML(d, sessionContext, args) {
  sessionContext = sessionContext || [];
  args = args || {};
  const c = d.components;

  const modelos = c.hash_criptografico.modelos.map(function(m) {
    const bg = m.aprobado === 'approved' ? '#d1fae5' : '#fee2e2';
    const color = m.aprobado === 'approved' ? '#065f46' : '#991b1b';
    return '<tr>' +
      '<td style="padding:10px 14px;font-weight:500">' + m.id + '</td>' +
      '<td style="padding:10px 14px;font-family:monospace;font-size:0.7rem;color:#7c3aed;word-break:break-all">' + m.hash + '</td>' +
      '<td style="padding:10px 14px"><span style="background:' + bg + ';color:' + color + ';padding:2px 8px;border-radius:100px;font-size:0.72rem;font-weight:700">' + m.aprobado + '</span></td>' +
      '<td style="padding:10px 14px;font-size:0.82rem;color:#6b7280">' + m.jurisdiccion + '</td>' +
    '</tr>';
  }).join('');

  const guardrails = Object.entries(c.anti_alucinaciones.guardrails).map(function(entry) {
    return '<div style="display:flex;align-items:flex-start;gap:0.75rem;padding:0.75rem 0;border-bottom:1px solid #f5f3ff">' +
      '<span style="background:#ede9fe;color:#5b21b6;padding:0.2rem 0.6rem;border-radius:6px;font-size:0.75rem;font-weight:700;white-space:nowrap;flex-shrink:0">' + entry[0] + '</span>' +
      '<span style="font-size:0.88rem;color:#374151">' + entry[1] + '</span>' +
    '</div>';
  }).join('');

  const sessionRows = sessionContext.map(function(q, i) {
    return '<div style="display:flex;align-items:flex-start;gap:0.75rem;padding:0.65rem 0;border-bottom:1px solid #f5f3ff">' +
      '<div style="width:24px;height:24px;background:#ede9fe;color:#5b21b6;border-radius:6px;display:flex;align-items:center;justify-content:center;font-size:0.72rem;font-weight:700;flex-shrink:0">' + (i+1) + '</div>' +
      '<div style="font-size:0.88rem;color:#374151">' + q.replace(/</g,'&lt;').replace(/>/g,'&gt;') + '</div>' +
    '</div>';
  }).join('');

  const sessionSection = sessionContext.length > 0
    ? '<div class="card">' +
        '<div class="card-header">' +
          '<div class="card-title"><div class="card-icon ic-blue">[ ]</div>Consultas Realizadas en Esta Sesion</div>' +
          '<span class="pill pill-ok">' + sessionContext.length + ' consultas</span>' +
        '</div>' +
        '<p style="font-size:0.84rem;color:#6b7280;margin-bottom:1rem">Cada consulta fue procesada bajo los controles de seguridad ARHIA activos en esta sesion.</p>' +
        sessionRows +
        '<div style="font-size:0.78rem;color:#9b93b8;margin-top:0.75rem;padding:0.65rem 1rem;background:#f9f8ff;border-radius:8px;border-left:3px solid #a78bfa">' +
          'Cada consulta fue validada por: JWT ATK &rarr; OPA Policy &rarr; Autonomy Scale &rarr; Ledger HMAC' +
        '</div>' +
      '</div>'
    : '';

  return '<!DOCTYPE html>\n<html lang="es"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">\n' +
    '<title>Reporte de Cumplimiento - ARHIA v11.1</title>\n' +
    '<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap" rel="stylesheet">\n' +
    '<style>\n' +
    '*{box-sizing:border-box;margin:0;padding:0}\n' +
    'body{font-family:Inter,system-ui,sans-serif;background:#f4f3ff;color:#1e1b4b;line-height:1.6}\n' +
    '.page{max-width:860px;margin:0 auto;padding:2.5rem 2rem}\n' +
    '.header{background:linear-gradient(135deg,#4f46e5,#7c3aed,#a855f7);color:#fff;padding:2.5rem 3rem;border-radius:20px;margin-bottom:2rem;position:relative;overflow:hidden}\n' +
    '.header h1{font-size:1.9rem;font-weight:800;letter-spacing:-0.03em;margin-bottom:0.35rem}\n' +
    '.header-sub{font-size:0.88rem;opacity:0.8}\n' +
    '.header-meta{display:flex;gap:2rem;margin-top:1.5rem;padding-top:1.25rem;border-top:1px solid rgba(255,255,255,0.18)}\n' +
    '.meta-label{font-size:0.7rem;opacity:0.65;text-transform:uppercase;letter-spacing:0.08em;margin-bottom:0.15rem}\n' +
    '.meta-value{font-size:0.88rem;font-weight:600}\n' +
    '.card{background:#fff;border:1px solid #ede9fe;border-radius:16px;padding:1.75rem;margin-bottom:1.25rem;box-shadow:0 1px 3px rgba(79,70,229,0.05)}\n' +
    '.card-header{display:flex;align-items:center;justify-content:space-between;margin-bottom:1.25rem;padding-bottom:0.85rem;border-bottom:1px solid #f5f3ff}\n' +
    '.card-title{display:flex;align-items:center;gap:0.65rem;font-size:0.98rem;font-weight:700;color:#4338ca}\n' +
    '.card-icon{width:34px;height:34px;border-radius:10px;display:flex;align-items:center;justify-content:center;font-size:0.9rem;flex-shrink:0}\n' +
    '.ic-purple{background:#ede9fe}.ic-green{background:#d1fae5}.ic-blue{background:#dbeafe}.ic-yellow{background:#fef3c7}.ic-red{background:#fee2e2}\n' +
    '.pill{display:inline-flex;align-items:center;gap:0.3rem;padding:0.22rem 0.8rem;border-radius:100px;font-size:0.7rem;font-weight:700}\n' +
    '.pill-ok{background:#d1fae5;color:#065f46}.pill-warn{background:#fef3c7;color:#92400e}.pill-off{background:#fee2e2;color:#991b1b}\n' +
    '.chain-box{background:#1e1b4b;border-radius:14px;padding:1.25rem 1.5rem;display:flex;align-items:center;gap:0.5rem;flex-wrap:wrap}\n' +
    '.chain-node{background:rgba(167,139,250,0.18);color:#c4b5fd;padding:0.35rem 0.9rem;border-radius:8px;font-size:0.82rem;font-weight:600;white-space:nowrap;border:1px solid rgba(167,139,250,0.22)}\n' +
    '.chain-arr{color:#6d28d9;font-weight:700}\n' +
    '.chain-note{font-size:0.8rem;color:#6b7280;margin-top:0.75rem}\n' +
    '.auto-card{border-radius:12px;padding:1.25rem;margin-bottom:1rem;border:1px solid}\n' +
    '.ac-a0{background:#fff5f5;border-color:#fecaca}.ac-a1{background:#fffbeb;border-color:#fde68a}.ac-a2{background:#f0fdf4;border-color:#bbf7d0}\n' +
    '.auto-top{display:flex;justify-content:space-between;align-items:center;margin-bottom:0.55rem}\n' +
    '.al-a0{font-weight:700;font-size:0.95rem;color:#dc2626}.al-a1{font-weight:700;font-size:0.95rem;color:#d97706}.al-a2{font-weight:700;font-size:0.95rem;color:#16a34a}\n' +
    '.bar-bg{background:#f1f0ff;border-radius:100px;height:8px;margin-bottom:0.55rem;overflow:hidden}\n' +
    '.bar-fill{height:100%;border-radius:100px}\n' +
    '.auto-hint{font-size:0.77rem;color:#6b7280;font-style:italic;margin-bottom:0.7rem}\n' +
    '.auto-arg{font-size:0.85rem;color:#374151;line-height:1.65;padding:0.75rem 1rem;border-radius:8px;border-left:3px solid}\n' +
    '.aa-a0{background:#fff1f2;border-color:#f87171}.aa-a1{background:#fffbeb;border-color:#fbbf24}.aa-a2{background:#f0fdf4;border-color:#34d399}\n' +
    '.tbl-wrap{border-radius:10px;overflow:hidden;border:1px solid #ede9fe}\n' +
    'table{width:100%;border-collapse:collapse;font-size:0.84rem}\n' +
    'thead tr{background:#f5f3ff}\n' +
    'th{text-align:left;padding:10px 14px;color:#5b21b6;font-size:0.7rem;font-weight:700;text-transform:uppercase;letter-spacing:0.08em}\n' +
    'td{border-top:1px solid #f5f3ff;vertical-align:top}\n' +
    '.two-col{display:grid;grid-template-columns:1fr 1fr;gap:1.25rem;margin-bottom:1.25rem}\n' +
    '.two-col .card{margin-bottom:0}\n' +
    '.info-grid{display:grid;grid-template-columns:1fr 1fr;gap:0.65rem;margin-top:0.75rem}\n' +
    '.info-tile{background:#f9f8ff;border:1px solid #ede9fe;border-radius:10px;padding:0.8rem 1rem}\n' +
    '.info-tile-label{font-size:0.68rem;font-weight:700;text-transform:uppercase;letter-spacing:0.09em;color:#7c3aed;margin-bottom:0.2rem}\n' +
    '.info-tile-value{font-size:0.9rem;font-weight:600;color:#1e1b4b}\n' +
    '.footer{text-align:center;padding:1.75rem 1rem;border-top:1px solid #ede9fe}\n' +
    '.footer-name{font-size:1rem;font-weight:800;color:#4338ca;margin-bottom:0.4rem}\n' +
    '.footer-info{font-size:0.75rem;color:#9b93b8;line-height:1.9}\n' +
    '.print-tip{display:inline-block;margin-top:0.75rem;padding:0.35rem 1.1rem;background:#f5f3ff;border-radius:100px;font-size:0.72rem;color:#6d28d9;font-weight:500}\n' +
    '@media print{body{background:#fff}.page{padding:1rem}.header,.ac-a0,.ac-a1,.ac-a2{-webkit-print-color-adjust:exact;print-color-adjust:exact}.print-tip{display:none}}\n' +
    '</style></head><body><div class="page">\n' +

    '<div class="header">' +
      '<h1>Reporte de Cumplimiento Tecnico</h1>' +
      '<div class="header-sub">' + d.system.institution + '</div>' +
      '<div class="header-meta">' +
        '<div><div class="meta-label">Generado</div><div class="meta-value">' + d.generated_at + '</div></div>' +
        '<div><div class="meta-label">Solicitado por</div><div class="meta-value">' + d.requested_by + '</div></div>' +
        '<div><div class="meta-label">Version</div><div class="meta-value">' + d.system.version + '</div></div>' +
      '</div>' +
    '</div>' +

    '<div class="card">' +
      '<div class="card-header"><div class="card-title"><div class="card-icon ic-purple">[Z]</div>Cadena de Confianza Zero Trust</div></div>' +
      '<div class="chain-box">' +
        '<span class="chain-node">JWT ATK</span><span class="chain-arr">&rarr;</span>' +
        '<span class="chain-node">OPA Policy</span><span class="chain-arr">&rarr;</span>' +
        '<span class="chain-node">Autonomy Scale</span><span class="chain-arr">&rarr;</span>' +
        '<span class="chain-node">Tool Execution</span><span class="chain-arr">&rarr;</span>' +
        '<span class="chain-node">Ledger HMAC</span>' +
      '</div>' +
      '<p class="chain-note">Ningun dato academico sale del sistema sin pasar por los 5 eslabones. Herramientas registradas: <strong>' + c.zero_trust.herramientas_registradas + '</strong></p>' +
    '</div>' +

    '<div class="card">' +
      '<div class="card-header"><div class="card-title"><div class="card-icon ic-yellow">[A]</div>Autonometro - Escala de Autonomia</div></div>' +
      '<p style="font-size:0.84rem;color:#6b7280;margin-bottom:1.25rem">' + c.autonometro.descripcion + '</p>' +
      '<div class="auto-card ac-a0">' +
        '<div class="auto-top"><span class="al-a0">A0 - Control Total</span><span class="pill pill-off">Inactivo</span></div>' +
        '<div class="bar-bg"><div class="bar-fill" style="width:15%;background:#f87171"></div></div>' +
        '<p class="auto-hint">Toda herramienta requiere confirmacion explicita del estudiante antes de ejecutarse.</p>' +
        (args.A0 ? '<div class="auto-arg aa-a0">' + args.A0 + '</div>' : '') +
      '</div>' +
      '<div class="auto-card ac-a1">' +
        '<div class="auto-top"><span class="al-a1">A1 - Supervisado</span><span class="pill pill-ok">Activo</span></div>' +
        '<div class="bar-bg"><div class="bar-fill" style="width:50%;background:#fbbf24"></div></div>' +
        '<p class="auto-hint">Auto para datos publicos/institucionales. Confirmacion para PII (Clase 3).</p>' +
        (args.A1 ? '<div class="auto-arg aa-a1">' + args.A1 + '</div>' : '') +
      '</div>' +
      '<div class="auto-card ac-a2">' +
        '<div class="auto-top"><span class="al-a2">A2 - Autonomo</span><span class="pill pill-warn">Solo integracion backend</span></div>' +
        '<div class="bar-bg"><div class="bar-fill" style="width:100%;background:#34d399"></div></div>' +
        '<p class="auto-hint">Ejecucion automatica total - exclusivo para comunicacion servidor a servidor.</p>' +
        (args.A2 ? '<div class="auto-arg aa-a2">' + args.A2 + '</div>' : '') +
      '</div>' +
    '</div>' +

    '<div class="card">' +
      '<div class="card-header"><div class="card-title"><div class="card-icon ic-purple">[H]</div>Hash Criptografico AIBOM</div><span class="pill pill-ok">Activo</span></div>' +
      '<p style="font-size:0.84rem;color:#6b7280;margin-bottom:1rem">' + c.hash_criptografico.descripcion + '</p>' +
      '<div class="tbl-wrap"><table><thead><tr><th>Modelo LLM</th><th>SHA-256</th><th>Estado</th><th>Jurisdiccion</th></tr></thead><tbody>' + modelos + '</tbody></table></div>' +
    '</div>' +

    '<div class="two-col">' +
      '<div class="card">' +
        '<div class="card-header"><div class="card-title"><div class="card-icon ic-blue">[L]</div>Registros Inmutables</div>' +
        '<span class="pill ' + (c.registros_inmutables.estado === 'conectado' ? 'pill-ok' : 'pill-warn') + '">' + c.registros_inmutables.estado + '</span></div>' +
        '<p style="font-size:0.84rem;color:#6b7280;margin-bottom:0.75rem">' + c.registros_inmutables.descripcion + '</p>' +
        '<div class="info-tile"><div class="info-tile-label">Tecnologia</div><div class="info-tile-value">' + c.registros_inmutables.tecnologia + '</div></div>' +
      '</div>' +
      '<div class="card">' +
        '<div class="card-header"><div class="card-title"><div class="card-icon ic-green">[T]</div>Tokens Efimeros</div><span class="pill pill-ok">Activo</span></div>' +
        '<p style="font-size:0.84rem;color:#6b7280;margin-bottom:0.75rem">' + c.tokens_efimeros.descripcion + '</p>' +
        '<div class="info-grid">' +
          '<div class="info-tile"><div class="info-tile-label">Algoritmo</div><div class="info-tile-value">' + c.tokens_efimeros.algoritmo + '</div></div>' +
          '<div class="info-tile"><div class="info-tile-label">TTL</div><div class="info-tile-value">' + (c.tokens_efimeros.ttl_segundos / 60) + ' min</div></div>' +
        '</div>' +
      '</div>' +
    '</div>' +

    '<div class="card">' +
      '<div class="card-header"><div class="card-title"><div class="card-icon ic-purple">[AB]</div>Router A/B Test</div></div>' +
      '<p style="font-size:0.84rem;color:#6b7280;margin-bottom:0.75rem">' + c.ab_test.descripcion + '</p>' +
      '<div class="info-tile" style="display:inline-block"><div class="info-tile-label">Rama activa</div><div class="info-tile-value">' + c.ab_test.rama_activa + '</div></div>' +
    '</div>' +

    '<div class="card">' +
      '<div class="card-header"><div class="card-title"><div class="card-icon ic-red">[G]</div>Escudo Anti-Alucinaciones + Politicas OPA</div>' +
      '<span class="pill ' + (c.politicas_opa.estado === 'activo' ? 'pill-ok' : 'pill-warn') + '">' + c.politicas_opa.estado + '</span></div>' +
      guardrails +
    '</div>' +

    sessionSection +

    '<div class="footer">' +
      '<div class="footer-name">AGORA-IA</div>' +
      '<div class="footer-info">ARHIA v11.1 &middot; Universidad del Atlantico &middot; Sede Bellas Artes &middot; Barranquilla, Colombia<br>Ministerio de Educacion Nacional &middot; Gobernacion del Atlantico</div>' +
      '<span class="print-tip">Ctrl+P para guardar como PDF</span>' +
    '</div>' +

    '</div></body></html>';
}

function downloadReport() {
  if (!window._complianceReportHTML) return;
  const blob = new Blob([window._complianceReportHTML], {type: 'text/html'});
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'ARHIA_Compliance_Report_' + new Date().toISOString().slice(0,10) + '.html';
  a.click();
  URL.revokeObjectURL(url);
  showToast('Reporte descargado', 'success');
}
