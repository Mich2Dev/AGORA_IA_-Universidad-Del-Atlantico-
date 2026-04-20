const API_BASE = window.location.origin;

  function loadQuickAccess() {
    const grid = document.getElementById('quickGrid');
    grid.innerHTML = '';
    const sessions = [];
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (key && key.startsWith('arhia_session_')) {
        try { sessions.push(JSON.parse(localStorage.getItem(key))); } catch {}
      }
    }
    if (sessions.length === 0) {
      grid.innerHTML = '<p style="grid-column:1/-1;text-align:center;font-size:0.78rem;color:#1a2540;padding:0.4rem 0;">Inicia sesión para guardar accesos rápidos</p>';
      return;
    }
    sessions.forEach(s => {
      const btn = document.createElement('button');
      btn.className = 'quick-btn';
      btn.innerHTML = `<span class="quick-name">${s.name}</span><span class="quick-role">Estudiante</span>`;
      btn.addEventListener('click', () => performLogin(s.id));
      grid.appendChild(btn);
    });
  }

  document.getElementById('loginForm').addEventListener('submit', async e => {
    e.preventDefault();
    const id = document.getElementById('studentId').value.trim();
    if (id) await performLogin(id);
  });

  async function performLogin(studentId) {
    setLoading(true); hideError();
    try {
      const res  = await fetch(`${API_BASE}/mcp/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ student_id: studentId })
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'ID no encontrado');

      localStorage.setItem(`arhia_session_${data.student_id}`, JSON.stringify({ id: data.student_id, name: data.student_name }));
      localStorage.setItem('arhia_token',        data.token);
      localStorage.setItem('arhia_student_id',   data.student_id);
      localStorage.setItem('arhia_student_name', data.student_name);
      localStorage.setItem('arhia_login_time',   Date.now().toString());

      window.location.href = '/widget/index.html';
    } catch (e) {
      showError(e.message || 'No se pudo autenticar.');
      setLoading(false);
    }
  }

  function setLoading(v) {
    const btn = document.getElementById('loginBtn');
    document.getElementById('studentId').disabled = v;
    btn.disabled = v; btn.classList.toggle('loading', v);
  }
  function showError(msg) { const el = document.getElementById('errorBox'); el.textContent = msg; el.classList.add('show'); }
  function hideError() { document.getElementById('errorBox').classList.remove('show'); }

  window.addEventListener('DOMContentLoaded', () => {
    const token   = localStorage.getItem('arhia_token');
    const loginAt = parseInt(localStorage.getItem('arhia_login_time') || '0');
    if (token && (Date.now() - loginAt) < 30 * 60 * 1000) { window.location.href = '/widget/index.html'; return; }
    loadQuickAccess();
  });
