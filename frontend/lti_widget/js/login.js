const API_BASE = window.location.origin;
// Version del documento de politica de privacidad
// Actualizar cuando cambie el documento para volver a pedir consentimiento
const CONSENT_VERSION = '1.1.0';

// ------------------------------------------------------
// MODAL DE POLITICA — se muestra una sola vez por cuenta
// ------------------------------------------------------
function showPolicyModal(onAccept) {
  const modal = document.getElementById('policyModal');
  const check = document.getElementById('policyCheck');
  const btn   = document.getElementById('policyAcceptBtn');

  // Habilitar boton solo cuando marca el check
  check.checked = false;
  btn.disabled = true;
  btn.style.opacity = '0.4';
  btn.style.cursor = 'not-allowed';

  check.onchange = function() {
    btn.disabled = !check.checked;
    btn.style.opacity = check.checked ? '1' : '0.4';
    btn.style.cursor = check.checked ? 'pointer' : 'not-allowed';
  };

  btn.onclick = async function() {
    if (!check.checked) return;
    modal.style.display = 'none';
    if (onAccept) await onAccept();
  };

  modal.style.display = 'flex';
}

function hidePolicyModal() {
  document.getElementById('policyModal').style.display = 'none';
}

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
      grid.innerHTML = '<p style="grid-column:1/-1;text-align:center;font-size:0.78rem;color:#64748b;padding:0.4rem 0;">Inicia sesion para guardar accesos rapidos</p>';
      return;
    }
    sessions.forEach(s => {
      const btn = document.createElement('button');
      btn.className = 'quick-btn';
      btn.innerHTML = `<span class="quick-name">${s.name}</span><span class="quick-role">Estudiante</span>`;
      btn.addEventListener('click', async () => {
        const hasConsent = await checkConsentSilent(s.id);
        if (!hasConsent) {
          showPolicyModal(async function() {
            await registerConsent(s.id);
            await performLogin(s.id);
          });
        } else {
          await performLogin(s.id);
        }
      });
      grid.appendChild(btn);
    });
  }

  document.getElementById('loginForm').addEventListener('submit', async e => {
    e.preventDefault();
    const id = document.getElementById('studentId').value.trim();
    if (!id) return;

    // Verificar si ya acepto la politica
    const hasConsent = await checkConsentSilent(id);
    if (!hasConsent) {
      // Mostrar modal de politica — el login ocurre despues de aceptar
      showPolicyModal(async function() {
        await registerConsent(id);
        await performLogin(id);
      });
      return;
    }

    await performLogin(id);
  });

  // Cuando el usuario escribe su ID, verificar si ya acepto
  document.getElementById('studentId').addEventListener('blur', async function() {
    const id = this.value.trim();
    if (!id) return;
    await checkConsent(id);
  });

  async function checkConsentSilent(studentId) {
    try {
      const res = await fetch(API_BASE + '/mcp/auth/consent/' + studentId);
      if (!res.ok) return false;
      const data = await res.json();
      return data.has_consent && data.version === CONSENT_VERSION;
    } catch(e) {
      return false;
    }
  }

  async function checkConsent(studentId) {
    try {
      const res = await fetch(`${API_BASE}/mcp/auth/consent/${studentId}`);
      if (!res.ok) return;
      const data = await res.json();
      const block = document.getElementById('consentBlock');
      // Mostrar solo si no ha aceptado o acepto una version anterior
      if (!data.has_consent || data.version !== CONSENT_VERSION) {
        block.style.display = 'block';
      } else {
        block.style.display = 'none';
      }
    } catch(e) {
      // Si falla la consulta, mostrar el bloque por seguridad
      document.getElementById('consentBlock').style.display = 'block';
    }
  }

  async function registerConsent(studentId) {
    try {
      await fetch(`${API_BASE}/mcp/auth/consent`, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({student_id: studentId, version: CONSENT_VERSION})
      });
    } catch(e) {
      // No bloquear el login si falla el registro del consentimiento
      console.warn('No se pudo registrar consentimiento:', e);
    }
  }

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

function downloadPrivacyPolicy() {
  const html = `<!DOCTYPE html>
<html lang="es"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Política de Privacidad — AGORA-IA</title>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<style>
  *{box-sizing:border-box;margin:0;padding:0}
  body{font-family:'Inter',system-ui,sans-serif;background:#f4f3ff;color:#1e1b4b;line-height:1.7}
  .page{max-width:780px;margin:0 auto;padding:2.5rem 2rem}
  .header{background:linear-gradient(135deg,#4f46e5,#7c3aed,#a855f7);color:#fff;padding:2.5rem 3rem;border-radius:20px;margin-bottom:2rem;position:relative;overflow:hidden}
  .header::before{content:'';position:absolute;top:-60px;right:-60px;width:200px;height:200px;border-radius:50%;background:rgba(255,255,255,0.05)}
  .header-logo{width:48px;height:48px;background:rgba(255,255,255,0.15);border-radius:13px;display:flex;align-items:center;justify-content:center;font-size:1.4rem;font-weight:800;border:1px solid rgba(255,255,255,0.2);margin-bottom:1.25rem}
  .header h1{font-size:1.75rem;font-weight:800;letter-spacing:-0.03em;margin-bottom:0.35rem}
  .header-sub{font-size:0.88rem;opacity:0.8}
  .header-date{font-size:0.75rem;opacity:0.6;margin-top:0.5rem}
  .card{background:#fff;border:1px solid #ede9fe;border-radius:16px;padding:1.75rem;margin-bottom:1.25rem;box-shadow:0 1px 3px rgba(79,70,229,0.05)}
  .card h2{font-size:1rem;font-weight:700;color:#4338ca;margin-bottom:1rem;padding-bottom:0.65rem;border-bottom:1px solid #f5f3ff;display:flex;align-items:center;gap:0.5rem}
  .card h2 .ico{width:30px;height:30px;border-radius:8px;display:flex;align-items:center;justify-content:center;font-size:0.9rem;flex-shrink:0}
  p{font-size:0.9rem;color:#374151;margin-bottom:0.75rem}
  p:last-child{margin-bottom:0}
  ul{padding-left:1.25rem;margin-bottom:0.75rem}
  li{font-size:0.9rem;color:#374151;margin-bottom:0.35rem}
  .highlight{background:#f5f3ff;border-left:3px solid #6366f1;padding:0.85rem 1rem;border-radius:0 8px 8px 0;font-size:0.88rem;color:#374151;margin:0.75rem 0}
  .data-table{width:100%;border-collapse:collapse;font-size:0.84rem;margin-top:0.75rem}
  .data-table th{text-align:left;padding:9px 12px;background:#f5f3ff;color:#5b21b6;font-size:0.72rem;font-weight:700;text-transform:uppercase;letter-spacing:0.07em}
  .data-table td{padding:9px 12px;border-top:1px solid #f5f3ff;color:#374151;vertical-align:top}
  .pill{display:inline-block;padding:0.15rem 0.65rem;border-radius:100px;font-size:0.72rem;font-weight:700}
  .pill-ok{background:#d1fae5;color:#065f46}
  .pill-no{background:#fee2e2;color:#991b1b}
  .footer{text-align:center;padding:1.5rem;border-top:1px solid #ede9fe;margin-top:0.5rem}
  .footer-name{font-size:0.95rem;font-weight:800;color:#4338ca;margin-bottom:0.35rem}
  .footer-info{font-size:0.75rem;color:#9b93b8;line-height:1.9}
  .print-tip{display:inline-block;margin-top:0.75rem;padding:0.3rem 1rem;background:#f5f3ff;border-radius:100px;font-size:0.7rem;color:#6d28d9;font-weight:500}
  @media print{body{background:#fff}.page{padding:1rem}.header{-webkit-print-color-adjust:exact;print-color-adjust:exact}.print-tip{display:none}}
</style></head><body><div class="page">

<div class="header">
  <div class="header-logo">G</div>
  <h1>Política de Privacidad y Tratamiento de Datos</h1>
  <div class="header-sub">AGORA-IA · ARHIA v11.1 · Universidad del Atlántico</div>
  <div class="header-date">Versión 1.1.0 · Vigente desde enero 2026</div>
</div>

<div class="card">
  <h2><span class="ico" style="background:#ede9fe">📋</span>¿Qué es AGORA-IA?</h2>
  <p>AGORA-IA es un asistente académico inteligente desarrollado para la Universidad del Atlántico, Sede Bellas Artes. Permite a los estudiantes consultar su información académica en lenguaje natural, conectándose de forma segura con la plataforma Blackboard Learn.</p>
  <div class="highlight">Al ingresar con tu ID de estudiante, aceptas que AGORA-IA acceda a tu información académica en Blackboard exclusivamente para responder tus consultas dentro de la plataforma.</div>
</div>

<div class="card">
  <h2><span class="ico" style="background:#dbeafe">🗂️</span>¿Qué datos se acceden?</h2>
  <table class="data-table">
    <thead><tr><th>Dato</th><th>Fuente</th><th>Clasificación</th><th>Se almacena</th></tr></thead>
    <tbody>
      <tr><td>Nombre del estudiante</td><td>Blackboard</td><td>PII Clase 3</td><td><span class="pill pill-no">No</span></td></tr>
      <tr><td>Cursos activos</td><td>Blackboard</td><td>Institucional Clase 2</td><td><span class="pill pill-ok">Cache 5 min</span></td></tr>
      <tr><td>Calificaciones</td><td>Blackboard</td><td>PII Clase 3</td><td><span class="pill pill-ok">Cache 1 min</span></td></tr>
      <tr><td>Tareas y entregas</td><td>Blackboard</td><td>PII Clase 3</td><td><span class="pill pill-ok">Cache 1 min</span></td></tr>
      <tr><td>Materiales del curso</td><td>Blackboard</td><td>Público Clase 1</td><td><span class="pill pill-ok">Cache 1 hora</span></td></tr>
      <tr><td>Historial de chat</td><td>AGORA-IA</td><td>Sesion</td><td><span class="pill pill-ok">Almacenado en servidor</span></td></tr>
      <tr><td>Correo / teléfono</td><td>—</td><td>—</td><td><span class="pill pill-no">No se accede</span></td></tr>
    </tbody>
  </table>
</div>

<div class="card">
  <h2><span class="ico" style="background:#d1fae5">🔐</span>¿Cómo se protegen tus datos?</h2>
  <ul>
    <li><strong>Zero Trust:</strong> cada consulta pasa por JWT → OPA Policy → Autonomy Scale → Ledger HMAC antes de ejecutarse.</li>
    <li><strong>Anti cross-student:</strong> es técnicamente imposible que el asistente acceda a datos de otro estudiante.</li>
    <li><strong>Tokens efímeros:</strong> tu sesión dura 30 minutos y se invalida automáticamente al cerrar sesión.</li>
    <li><strong>Sesión única:</strong> si inicias sesión en otro dispositivo, la sesión anterior se revoca inmediatamente.</li>
    <li><strong>Auditoria inmutable:</strong> cada interaccion queda registrada en un sistema de auditoria con cadena de verificacion criptografica que no puede ser modificado.</li>
    <li><strong>Sin datos de contacto:</strong> AGORA-IA no accede ni almacena tu correo electrónico ni número de teléfono.</li>
  </ul>
</div>

<div class="card">
  <h2><span class="ico" style="background:#fef3c7">🤖</span>¿Cómo funciona la IA?</h2>
  <p>AGORA-IA utiliza <strong>Google Gemini 2.5 Flash</strong> como modelo de lenguaje. Las consultas se procesan bajo guardrails activos que previenen:</p>
  <ul>
    <li><strong>G01</strong> — Alucinación de calificaciones: el asistente solo informa notas verificadas desde Blackboard.</li>
    <li><strong>G03</strong> — Inyección de prompts maliciosos.</li>
    <li><strong>G04</strong> — Abuso de tasa: máximo 50 mensajes cada 10 minutos.</li>
    <li><strong>G05</strong> — Scope académico: el asistente no responde preguntas fuera del ámbito académico.</li>
  </ul>
  <div class="highlight">Ninguna respuesta del asistente sobre calificaciones es inventada. Todos los datos provienen directamente de Blackboard Learn.</div>
</div>

<div class="card">
  <h2><span class="ico" style="background:#fee2e2">📤</span>¿Se comparten tus datos?</h2>
  <p>Tus datos académicos <strong>no se comparten con terceros</strong>. El único flujo de datos es:</p>
  <ul>
    <li>Tu dispositivo → Servidor AGORA-IA (cifrado HTTPS)</li>
    <li>Servidor AGORA-IA → Blackboard Learn (OAuth2 institucional)</li>
    <li>Servidor AGORA-IA → Google Gemini (solo el texto de tu pregunta, sin datos académicos identificables)</li>
  </ul>
</div>

<div class="card">
  <h2><span class="ico" style="background:#ede9fe">⚖️</span>Tus derechos</h2>
  <ul>
    <li>Puedes cerrar sesión en cualquier momento — tu token se revoca inmediatamente.</li>
    <li>Puedes eliminar tu historial de chats desde la interfaz.</li>
    <li>Puedes solicitar información sobre los datos almacenados contactando a la institución.</li>
  </ul>
  <p style="margin-top:0.75rem">Marco normativo: <strong>Ley 1581 de 2012</strong> (Protección de Datos Personales, Colombia) · <strong>Decreto 1377 de 2013</strong>.</p>
</div>

<div class="footer">
  <div class="footer-name">AGORA-IA</div>
  <div class="footer-info">
    ARHIA v11.1 · Universidad del Atlántico · Sede Bellas Artes · Barranquilla, Colombia<br>
    Ministerio de Educación Nacional · Gobernación del Atlántico<br>
    Contacto institucional: Universidad del Atlántico
  </div>
  <span class="print-tip">💡 Ctrl+P → Guardar como PDF</span>
</div>

</div></body></html>`;

  const blob = new Blob([html], {type: 'text/html'});
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'AGORA-IA_Politica_Privacidad.html';
  a.click();
  URL.revokeObjectURL(url);
}
