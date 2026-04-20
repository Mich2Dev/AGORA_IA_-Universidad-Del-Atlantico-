# CONTEXTO PARA MANUAL DE USUARIO — AGORA-IA / ARHIA v11.1

> Este documento contiene toda la información técnica y funcional necesaria para que una IA redacte un **Manual de Usuario completo, descriptivo e ilustrado** del sistema AGORA-IA. Incluye flujos, pantallas, comportamientos, mensajes de error y detalles de UX.

---

## 1. DESCRIPCIÓN GENERAL DEL SISTEMA

**AGORA-IA** es un asistente académico inteligente integrado con **Blackboard Learn**, desarrollado para la **Universidad del Atlántico, Sede Bellas Artes** (Barranquilla, Colombia). Permite a los estudiantes consultar su información académica en lenguaje natural, sin necesidad de navegar por Blackboard manualmente.

- **Nombre del sistema:** AGORA-IA
- **Versión:** v1.1.0 (ARHIA v11.1)
- **Institución:** Universidad del Atlántico · Sede Bellas Artes
- **Respaldado por:** Ministerio de Educación Nacional · Gobernación del Atlántico
- **Modelo de IA:** Google Gemini 2.5 Flash con function calling nativo
- **Acceso:** Navegador web (desktop y móvil) — sin instalación requerida

---

## 2. PANTALLA DE LOGIN (`login.html`)

### 2.1 Diseño visual
La pantalla está dividida en **dos paneles**:

**Panel izquierdo (informativo):**
- Fondo oscuro `#060b18` (azul noche profundo)
- Animación de **halo concéntrico** con 4 anillos pulsantes en color violeta/índigo (`#8b5cf6`, `#6366f1`) — efecto visual de "IA activa"
- Logo AGORA-IA: cuadrado con gradiente violeta, letra "G"
- Titular: **"Tu asistente académico inteligente."** (tipografía grande, bold, con la palabra "académico" en gradiente violeta-lila)
- Descripción: *"Consulta tus notas, materiales, calendario y más directamente desde Blackboard, en lenguaje natural."*
- 4 íconos de características:
  1. 📈 Notas y calificaciones en tiempo real
  2. 📚 Materiales y syllabus de tus cursos
  3. 📅 Calendario de entregas y eventos
  4. ℹ️ Orientación académica personalizada
- Pie: Universidad del Atlántico · Ministerio de Educación · Gobernación del Atlántico · versión

**Panel derecho (formulario de login):**
- Fondo `#0a1020` (azul muy oscuro)
- Card con borde sutil y línea de acento violeta en la parte superior
- Título: **"Bienvenido"**
- Subtítulo: *"Ingresa tu ID de estudiante para continuar"*
- Campo de texto: **ID de Estudiante** (placeholder: `Ej: 1143124741`)
- Botón: **"Ingresar"** (gradiente violeta-púrpura, con efecto de carga spinner)
- Sección **"accesos guardados"**: grid 2×N con botones de sesiones anteriores guardadas en localStorage
- Pie de card: Universidad del Atlántico · Ministerio de Educación

### 2.2 Comportamiento del login

**Flujo normal:**
1. El estudiante escribe su ID de estudiante (número de cédula o ID institucional de Blackboard)
2. Presiona "Ingresar" o Enter
3. El botón muestra un **spinner de carga** y se deshabilita
4. El sistema llama a `POST /mcp/auth/login` con `{ "student_id": "..." }`
5. El backend valida el ID contra la API de Blackboard
6. Si es válido: genera un JWT (válido 30 minutos), guarda en `localStorage` y redirige a `index.html`
7. Si es inválido: muestra caja de error roja con el mensaje

**Accesos guardados:**
- Cada login exitoso guarda `{ id, name }` en `localStorage` bajo la clave `arhia_session_{student_id}`
- En la próxima visita, aparecen como botones de acceso rápido (nombre del estudiante + "Estudiante")
- Al hacer clic en uno, ejecuta el login automáticamente con ese ID

**Redirección automática:**
- Si ya hay un token válido (menos de 30 minutos desde el login), redirige directamente a `index.html` sin mostrar el formulario

**Mensajes de error posibles:**
- `"ID de estudiante no encontrado. Verifica que sea correcto."` → ID no existe en Blackboard (HTTP 401)
- `"No se pudo autenticar. Verifica tu ID de estudiante."` → Error de conexión con Blackboard
- `"Error interno del servidor"` → Error 500

### 2.3 Responsive (móvil)
En pantallas < 860px:
- El panel izquierdo se convierte en una barra superior compacta con el logo y el nombre de la institución
- El formulario ocupa toda la pantalla
- El halo animado y las características se ocultan

---

## 3. PANTALLA PRINCIPAL DE CHAT (`index.html`)

### 3.1 Diseño visual general
Interfaz de chat de dos columnas:
- **Sidebar izquierdo** (280px): lista de conversaciones
- **Área principal derecha**: chat activo

**Paleta de colores (modo oscuro por defecto):**
- Fondo app: `#0e0c14` (negro violáceo)
- Fondo sidebar: `#13111c`
- Burbujas bot: `#1c1928`
- Acento: `#b8a9f8` (violeta claro)
- Gradiente acento: `linear-gradient(135deg, #7c6fe0, #a78bfa)`
- Texto primario: `#ece8ff`

**Modo claro disponible** (toggle 🌙/☀️):
- Fondo: `#f5f3ff` (lavanda muy claro)
- Sidebar: blanco
- Acento: `#6d5bd0`

### 3.2 Sidebar

**Cabecera del sidebar:**
- Logo AGORA-IA (cuadrado violeta con "G")
- Botón **"+ Nuevo chat"** (gradiente violeta, ancho completo)

**Lista de conversaciones:**
- Etiqueta de sección: "CONVERSACIONES"
- Cada ítem muestra:
  - Nombre del chat (truncado con ellipsis)
  - Fecha de última actualización (formato: "15 abr")
  - Cantidad de mensajes ("X msg")
  - Botón ✕ de eliminar (aparece al hacer hover)
- El chat activo tiene fondo resaltado y nombre en color acento violeta

**Pie del sidebar:**
- Avatar del usuario (inicial del nombre, fondo gradiente violeta)
- Nombre completo del estudiante
- Botón 🌙/☀️ para cambiar tema
- Botón "Cerrar sesion"

### 3.3 Área principal

**Header:**
- Título del chat activo
- Subtítulo: "Universidad del Atlantico · Sede Bellas Artes" (o "X cursos activos · Univ. del Atlantico" cuando carga)
- Badge de rama A/B/C (visible si el backend lo devuelve)
- Punto de estado: amarillo (conectando), verde (online), rojo (error)
- En móvil: botón hamburguesa ☰ y botón "Salir"

**Estado vacío (sin chat seleccionado):**
- Ícono 💬 grande
- Texto: "Empieza una conversacion"
- Subtexto: "Crea un nuevo chat para hablar con tu asistente academico sobre notas, materiales, tareas y mas."

**Quick pills (accesos rápidos):**
Aparecen cuando hay un chat activo, encima del input:
- "Mis cursos" → pregunta: *"Cuales son mis cursos activos?"*
- "Mis notas" → pregunta: *"Cuales son mis notas?"*
- "Materiales" → pregunta: *"Que materiales tiene el curso?"*
- "Mi perfil" → pregunta: *"Quien soy yo?"*
- "Anuncios" → pregunta: *"Hay anuncios nuevos?"*
- "Entregas" → pregunta: *"Proximas entregas?"*

**Barra de input:**
- Textarea expandible (mínimo 1 línea, máximo ~3 líneas)
- Placeholder: "Escribe tu pregunta..."
- Botón "Enviar" (gradiente violeta)
- Enter envía, Shift+Enter hace salto de línea
- Pie: *"AGORA-IA · datos verificados desde Blackboard Learn · Universidad del Atlantico"*

---

## 4. FLUJO COMPLETO DE UNA CONVERSACIÓN

### 4.1 Crear un nuevo chat
1. El usuario hace clic en **"+ Nuevo chat"**
2. Aparece un **modal** con:
   - Ícono 💬
   - Título: "Nuevo chat"
   - Subtítulo: "Dale un nombre a esta conversación"
   - Campo de texto (placeholder: "Ej: Notas de Narrativas, Tareas pendientes...")
   - Botones: "Cancelar" y "Crear"
3. El usuario escribe un nombre (o deja vacío para "Chat general") y presiona "Crear" o Enter
4. El chat se crea en la base de datos SQLite del backend (`POST /api/v1/chats`)
5. Se abre automáticamente el nuevo chat
6. Aparece un **saludo inicial** del asistente:
   - Si ya cargaron los cursos: *"¿Qué tal, [Nombre]? Tienes X cursos activos. ¿Arrancamos por alguno?"*
   - Si no: *"Hola [Nombre]! ¿En qué te ayudo?"*
7. Aparece un toast verde: *"Chat '[nombre]' creado"*

### 4.2 Enviar un mensaje
1. El usuario escribe en el textarea y presiona Enter o "Enviar"
2. El mensaje aparece como **burbuja de usuario** (derecha, gradiente violeta, esquina superior derecha cuadrada)
3. Aparece el **indicador de "pensando"**: 3 puntos animados con bounce (burbuja del bot, izquierda)
4. El sistema llama a `POST /mcp/llm/query` con el historial de mensajes
5. Gemini procesa y puede hacer **function calling** (llamar herramientas MCP)
6. La respuesta aparece como **burbuja del bot** (izquierda, fondo oscuro, esquina superior izquierda cuadrada)
7. El mensaje se guarda en SQLite (`POST /api/v1/chats/{id}/messages`)
8. El sidebar se actualiza con el nuevo conteo de mensajes

### 4.3 Tipos de burbujas en el chat

| Tipo | Apariencia | Uso |
|------|-----------|-----|
| **Usuario** | Derecha, gradiente violeta, ícono persona | Mensajes del estudiante |
| **Bot** | Izquierda, fondo oscuro, ícono robot | Respuestas de AGORA-IA |
| **Pensando** | Izquierda, 3 puntos animados | Mientras espera respuesta |
| **Tool** | Verde tenue, monospace | Resultado de herramienta MCP (técnico) |
| **Error** | Rojo tenue | Errores de conexión o autenticación |
| **Warn** | Amarillo tenue, centrado | Advertencias (rate limit, sin respuesta) |
| **System** | Gris, centrado, pequeño | Separadores ("— Historial del chat —") |

### 4.4 Restaurar historial
Al abrir un chat con mensajes previos:
1. Aparece burbuja system: *"— Historial del chat —"*
2. Se renderizan todos los mensajes anteriores (usuario y bot)
3. Aparece burbuja system: *"— Continuando —"*
4. El usuario puede continuar la conversación normalmente

### 4.5 Eliminar un chat
1. Hover sobre el chat en el sidebar → aparece botón ✕
2. Clic en ✕ → modal de confirmación:
   - Ícono 🗑️
   - Título: "Eliminar chat"
   - Subtítulo: *"¿Eliminar '[nombre]'? Esta acción no se puede deshacer."*
   - Botones: "Cancelar" y "Eliminar" (rojo)
3. Al confirmar: se elimina del backend y del localStorage
4. Toast: *"Chat eliminado"*
5. Si era el chat activo, vuelve al estado vacío

---

## 5. CAPACIDADES DEL ASISTENTE

### 5.1 Qué puede consultar AGORA-IA

El asistente tiene acceso a **17 herramientas MCP** que consultan Blackboard en tiempo real:

| Pregunta del usuario | Herramienta usada | Tipo de dato |
|---------------------|-------------------|--------------|
| "¿Cuáles son mis cursos?" | `consultar_cursos_activos` | Institucional |
| "¿Cuáles son mis notas en [curso]?" | `consultar_notas_estudiante` | PII (privado) |
| "¿Entregué la tarea de [actividad]?" | `verificar_entrega_tarea` | PII |
| "¿Qué tareas tengo pendientes?" | `obtener_tareas_pendientes` | PII |
| "¿Quién soy yo?" / "Mi perfil" | `obtener_perfil_estudiante` | PII |
| "¿Cuál es mi promedio en [curso]?" | `obtener_estadisticas_notas` | PII |
| "¿Cuándo son las próximas entregas?" | `obtener_proximas_entregas` | PII |
| "¿Hay anuncios en [curso]?" | `obtener_anuncios_curso` | Institucional |
| "¿Qué eventos hay en el calendario?" | `obtener_calendario_academico` | Institucional |
| "¿En qué grupos estoy?" | `obtener_grupos_curso` | Institucional |
| "¿Cuántos créditos llevo?" | `consultar_creditos_acumulados` | Institucional |
| "¿Cuál es el syllabus de [curso]?" | `obtener_syllabus_curso` | Público |
| "¿Qué materiales tiene [curso]?" | `obtener_material_curso` | Público |
| "¿Hay foros en [curso]?" | `obtener_foros_discusion` | Público |
| "¿Quién es el profesor de [curso]?" | `consultar_profesor_curso` | Público |
| "¿De qué trata [curso]?" | `obtener_descripcion_curso` | Público |
| "¿Cuál es mi promedio ponderado?" | `calcular_promedio_ponderado` | PII |

### 5.2 Comportamiento inteligente del asistente

**Inferencia de contexto:**
- Si el usuario dice "del primero" o "de ese curso", el asistente infiere el `course_id` del historial
- Si el usuario menciona el nombre de un curso, lo busca en la lista y usa su ID internamente
- **Nunca muestra IDs internos** como `_75_1` al usuario

**Saludos:**
- Si el usuario saluda sin pedir nada ("hola", "buenas"), responde de forma corta y natural
- Ejemplos: *"¿Qué tal? ¿Revisamos cómo vas en algún curso?"* o *"Buenas! ¿Notas, tareas o qué necesitas?"*

**Preguntas vagas:**
- "¿Cómo voy?" → pregunta: *"¿En cuál curso?"*
- "¿Tengo tareas?" → pregunta: *"¿De qué curso?"* o usa `obtener_proximas_entregas`
- "¿En qué puedo mejorar?" → pregunta: *"¿En qué curso quieres que revisemos?"*
- "En todos" → consulta todos los cursos

**Análisis de notas:**
- Calcula promedios automáticamente
- Interpreta formatos: `displayGrade.score / displayGrade.possible`
- `CompleteIncomplete` = participación, no nota numérica
- `NeedsGrading` = entregada pero sin calificar
- Da retroalimentación: *"74.67% — vas bien pero puedes subir"*

**Sobre horarios:**
- Blackboard no almacena horarios presenciales
- Si preguntan por horarios, usa `obtener_calendario_academico` y explica que son fechas de actividades virtuales

### 5.3 Qué NO puede hacer
- Consultar horarios de clases presenciales (no están en Blackboard)
- Modificar notas o entregas
- Enviar mensajes a profesores
- Acceder a información de otros estudiantes (guardrail anti cross-student)
- Responder preguntas no académicas (guardrail de scope)

---

## 6. SISTEMA DE NOTIFICACIONES

### 6.1 Toasts (notificaciones flotantes)
Aparecen en la esquina inferior derecha, desaparecen solos en 3 segundos:

| Color | Tipo | Ejemplos |
|-------|------|---------|
| Verde | `success` | "Chat 'Notas' creado", "Sesión iniciada" |
| Rojo | `error` | Errores de autenticación |
| Violeta | `info` | "Chat eliminado" |

### 6.2 Mensajes de error en el chat

| Situación | Mensaje mostrado |
|-----------|-----------------|
| Sesión expirada (401) | Burbuja roja: *"Sesion expirada."* + redirige al login |
| Demasiadas consultas (429) | Burbuja amarilla: *"Demasiadas consultas. Espera un momento."* |
| Error genérico | Burbuja roja: *"Error al procesar. Intenta de nuevo."* |
| Sin respuesta del LLM | Burbuja amarilla: *"No obtuve respuesta. Intenta de nuevo."* |

### 6.3 Modales de confirmación
El sistema usa modales personalizados (no `confirm()` del navegador) para:
- Crear nuevo chat (con campo de nombre)
- Eliminar chat (confirmación con botón rojo)
- Cerrar sesión (confirmación)

---

## 7. GESTIÓN DE SESIÓN

### 7.1 Duración de la sesión
- El token JWT dura **30 minutos**
- A los **25 minutos**, el sistema renueva automáticamente el token en background
- Si la renovación falla, redirige al login con limpieza de datos

### 7.2 Cerrar sesión
**Desde el sidebar (desktop):**
1. Clic en "Cerrar sesion"
2. Modal: *"¿Cerrar sesión? Tu historial de chats quedará guardado para la próxima vez."*
3. Botones: "Cancelar" y "Cerrar sesión" (rojo)
4. Al confirmar: revoca el token en el backend, limpia localStorage, redirige al login

**Desde el header (móvil):**
1. Clic en "Salir"
2. Modal: *"¿Cerrar sesión? Tu historial quedará guardado."*
3. Mismo comportamiento

### 7.3 Datos guardados en localStorage
| Clave | Contenido |
|-------|-----------|
| `arhia_token` | JWT activo |
| `arhia_student_id` | ID del estudiante |
| `arhia_student_name` | Nombre completo |
| `arhia_login_time` | Timestamp del login |
| `arhia_session_{id}` | Acceso rápido guardado |
| `arhia_chats_{id}` | Caché local de chats |
| `arhia_theme` | Preferencia de tema (dark/light) |

---

## 8. PERSISTENCIA DE CHATS

### 8.1 Almacenamiento
- Los chats se guardan en **SQLite** en el backend (`arhia.db`)
- También se cachean en **localStorage** para carga instantánea
- Al abrir la app, carga primero desde localStorage (rápido) y luego sincroniza con la DB en background

### 8.2 Auto-título
- Si el chat se creó sin nombre o con nombre genérico, el sistema lo renombra automáticamente con el primer mensaje del usuario (máximo 40 caracteres + "...")
- El nuevo título se persiste en la DB

### 8.3 Historial multi-turno
- El asistente recuerda los últimos **20 mensajes** de la conversación activa
- Al cambiar de chat, el historial se restaura completamente

---

## 9. MODO RESPONSIVE (MÓVIL)

En pantallas ≤ 768px:

**Sidebar:**
- Se oculta fuera de pantalla (transform: translateX(-100%))
- Se abre con el botón ☰ del header
- Se cierra al seleccionar un chat o al tocar el backdrop oscuro

**Header:**
- Subtítulo oculto
- Badge de rama oculto
- Botón "Salir" visible en el header

**Quick pills:**
- Scroll horizontal (sin wrap), sin scrollbar visible

**Burbujas:**
- Ancho máximo 88% (vs 70% en desktop)

**Input:**
- Pie de página oculto

---

## 10. CAMBIO DE TEMA

- Botón 🌙 (modo oscuro activo) / ☀️ (modo claro activo) en el sidebar
- La preferencia se guarda en `localStorage` bajo `arhia_theme`
- Se aplica inmediatamente mediante el atributo `data-theme` en el `<html>`
- Todos los colores cambian via variables CSS

---

## 11. INICIALIZACIÓN DE LA APP

Al cargar `index.html`, el sistema hace en paralelo:

1. **Verificar sesión**: si no hay token, redirige al login
2. **Mostrar nombre** del localStorage inmediatamente (sin esperar al backend)
3. **Cargar chats** desde localStorage (instantáneo) y sincronizar con DB
4. **Abrir el chat más reciente** automáticamente
5. **Cargar perfil** del estudiante desde Blackboard (actualiza nombre y avatar)
6. **Cargar cursos activos** (actualiza el subtítulo del header con el conteo)
7. **Programar renovación** del token a los 25 minutos
8. **Obtener badge A/B** del backend (rama del experimento)

---

## 12. SEGURIDAD VISIBLE PARA EL USUARIO

### 12.1 Lo que el usuario puede notar
- **Punto de estado** en el header: verde = conectado, amarillo = conectando, rojo = error
- **Sesión única**: si el estudiante inicia sesión en otro dispositivo, la sesión anterior se invalida automáticamente
- **Datos verificados**: el pie del input dice *"datos verificados desde Blackboard Learn"*
- **Sin IDs técnicos**: el asistente nunca muestra IDs internos de Blackboard al usuario

### 12.2 Rate limiting
- Máximo **50 mensajes cada 10 minutos** por estudiante
- Si se supera: burbuja amarilla *"Demasiadas consultas. Espera un momento."*

---

## 13. INTEGRACIÓN LTI 1.3 (ACCESO DESDE BLACKBOARD)

Además del acceso directo por URL, el sistema puede lanzarse como herramienta LTI desde Blackboard:

1. El administrador registra la herramienta en Blackboard con la URL del servidor
2. El estudiante accede desde el curso en Blackboard → clic en la herramienta AGORA-IA
3. Blackboard hace el flujo OIDC → el servidor valida el JWT de Blackboard
4. El servidor genera un token ATK y devuelve el widget HTML directamente
5. El estudiante ve el chat sin necesidad de hacer login manual

En este flujo, el token se inyecta directamente en el HTML (`__ARHIA_SESSION__`) y no se usa localStorage.

---

## 14. INSTRUCCIONES PARA LA IA QUE REDACTARÁ EL MANUAL

### Estructura sugerida del manual:
1. **Portada** — nombre, versión, institución, logo
2. **Introducción** — qué es AGORA-IA, para quién es, qué puede hacer
3. **Requisitos** — solo un navegador web moderno, sin instalación
4. **Cómo acceder** — URL, login paso a paso con capturas ilustradas
5. **Pantalla principal** — descripción del chat, sidebar, header
6. **Tu primera conversación** — tutorial paso a paso
7. **Qué puedes preguntar** — tabla de capacidades con ejemplos reales
8. **Gestión de chats** — crear, renombrar, eliminar, historial
9. **Cambiar tema** — dark/light mode
10. **Cerrar sesión** — cómo y por qué
11. **Preguntas frecuentes** — errores comunes y soluciones
12. **Glosario** — términos técnicos explicados en lenguaje simple

### Tono del manual:
- Lenguaje **claro, amigable y directo** — dirigido a estudiantes universitarios
- Usar **capturas de pantalla ilustradas** (o mockups descriptivos si no hay imágenes)
- Incluir **ejemplos reales de preguntas** que puede hacer el estudiante
- Destacar con **cajas de tip/nota** los comportamientos importantes
- Evitar jerga técnica; cuando sea necesario, explicar en el glosario

### Ejemplos de preguntas reales para incluir en el manual:
- *"¿Cuáles son mis cursos este semestre?"*
- *"¿Cómo voy en Narrativas Artísticas?"*
- *"¿Tengo tareas pendientes esta semana?"*
- *"¿Cuándo es la próxima entrega?"*
- *"¿Quién es el profesor de Diseño Gráfico?"*
- *"¿Hay anuncios nuevos en mis cursos?"*
- *"¿Cuál es mi promedio ponderado?"*
- *"¿Qué materiales tiene el curso de Fotografía?"*
- *"¿En qué puedo mejorar?"*
- *"¿Entregué la tarea de la semana pasada?"*

### Notas importantes para el manual:
- El sistema **no puede consultar horarios presenciales** (explicar por qué y qué sí puede)
- Los datos son **en tiempo real desde Blackboard** — si Blackboard no tiene la info, AGORA-IA tampoco
- La sesión dura **30 minutos** y se renueva automáticamente
- El historial de chats **se guarda** y está disponible en la próxima sesión
- En móvil, el sidebar se abre con el botón ☰

---

## 15. DATOS TÉCNICOS DE REFERENCIA (para contexto, no para el manual)

- **Backend:** FastAPI + Python 3.10, puerto 8000
- **Base de datos chats:** SQLite (`arhia.db`)
- **Cache:** Redis (TTL: 1h para datos públicos, 5min institucionales, 1min PII)
- **Auditoría:** PostgreSQL con cadena HMAC inmutable
- **Políticas:** Open Policy Agent (OPA) con reglas Rego
- **LLM activo:** Gemini 2.5 Flash (todos los estudiantes en Rama C)
- **Autenticación:** JWT HS256, 30 minutos, revocación por Redis
- **Guardrails:** G01 anti-alucinación, G02 anti cross-student, G03 anti prompt injection, G04 rate limit, G05 scope académico
