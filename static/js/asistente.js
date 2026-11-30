/* Asistente de SIGED: botón flotante y panel de chat. Habla con /control/asistente/ (propio, sin IA externa ni costo; solo consulta). */
(() => {
    // La conversación vive en esta pestaña (sessionStorage): sigue al cambiar de página y se borra al cerrar
    // la pestaña o al llegar a una página sin sesión (login, sitio público), así no la ve el siguiente usuario.
    const CLAVE = 'siged-asistente';
    const leer = () => { try { return JSON.parse(sessionStorage.getItem(CLAVE)) || {}; } catch { return {}; } };
    const guardarEstado = d => { try { sessionStorage.setItem(CLAVE, JSON.stringify(d)); } catch { /* sin almacenamiento: solo esta página */ } };
    const url = document.body.dataset.asistente;
    const token = document.querySelector('[name=csrfmiddlewaretoken]')?.value;
    if (!url || !token) { try { sessionStorage.removeItem(CLAVE); } catch { /* nada que borrar */ } return; }
    const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
    const SUGERENCIAS = ['Mis pendientes', '¿Cómo ingreso un ticket?', '¿Cómo subo una evidencia?', 'Buscar TK-1001'];

    // Markdown mínimo y seguro: se escapa todo y solo se permiten enlaces a rutas internas (/...).
    function formato(texto) {
        let h = esc(texto)
            .replace(/\[([^\]]+)\]\((\/[^)\s]*)\)/g, '<a href="$2">$1</a>')
            .replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>')
            .replace(/`([^`]+)`/g, '<code>$1</code>');
        const lineas = h.split('\n'), out = [];
        let lista = false;
        for (const l of lineas) {
            const item = l.match(/^\s*(?:[-*•]|\d+[.)])\s+(.*)$/);
            if (item) { if (!lista) { out.push('<ul>'); lista = true; } out.push(`<li>${item[1]}</li>`); continue; }
            if (lista) { out.push('</ul>'); lista = false; }
            if (l.trim()) out.push(`<p>${l}</p>`);
        }
        if (lista) out.push('</ul>');
        return out.join('');
    }

    const boton = document.createElement('button');
    boton.type = 'button'; boton.className = 'asistente-boton'; boton.setAttribute('aria-expanded', 'false'); boton.setAttribute('aria-controls', 'asistente-panel');
    boton.innerHTML = '<i class="bi bi-stars" aria-hidden="true"></i><span>Asistente</span>';
    const panel = document.createElement('section');
    panel.id = 'asistente-panel'; panel.className = 'asistente-panel'; panel.hidden = true; panel.setAttribute('aria-label', 'Asistente de SIGED');
    panel.innerHTML = `
        <header class="asistente__cab">
            <span class="asistente__icono" aria-hidden="true"><i class="bi bi-stars"></i></span>
            <div><b>Asistente SIGED</b><small>Busca en SIGED con tus permisos</small></div>
            <button type="button" class="asistente__nueva" data-nueva title="Nueva conversación" aria-label="Nueva conversación"><i class="bi bi-arrow-counterclockwise" aria-hidden="true"></i></button>
            <button type="button" class="btn-close" data-cerrar aria-label="Cerrar asistente"></button>
        </header>
        <div class="asistente__mensajes" aria-live="polite"></div>
        <form class="asistente__form">
            <label class="visually-hidden" for="asistente-pregunta">Pregunta para el asistente</label>
            <textarea id="asistente-pregunta" rows="1" maxlength="500" placeholder="Pregunta lo que necesites…" required></textarea>
            <button type="submit" class="btn btn-primary-custom" aria-label="Enviar pregunta"><i class="bi bi-send" aria-hidden="true"></i></button>
        </form>
        <p class="asistente__nota">Solo consulta: no cambia datos. Funciona dentro de SIGED, sin servicios externos.</p>`;
    document.body.append(boton, panel);

    const mensajes = panel.querySelector('.asistente__mensajes');
    const form = panel.querySelector('form'), campo = panel.querySelector('textarea'), enviar = form.querySelector('[type=submit]');
    const BIENVENIDA = `<div class="asistente__msg asistente__msg--ia"><p>Hola. Escribe un código (TK-1001, TUB-007), un RUT, un nombre o una pregunta como «¿cómo subo una evidencia?».</p></div>
        <div class="asistente__sugerencias">${SUGERENCIAS.map(s => `<button type="button" data-sugerencia>${esc(s)}</button>`).join('')}</div>`;

    const guardar = () => guardarEstado({abierto: !panel.hidden, mensajes: mensajes.innerHTML});
    function abrir(si, foco = true) {
        panel.hidden = !si; boton.setAttribute('aria-expanded', String(si)); boton.classList.toggle('es-abierto', si);
        if (si && foco) campo.focus();
        guardar();
    }
    function reiniciar() { mensajes.innerHTML = BIENVENIDA; guardar(); campo.focus(); }

    const previo = leer();
    mensajes.innerHTML = previo.mensajes || BIENVENIDA;
    // Una pregunta que quedó a medio responder al cambiar de página no vuelve como «buscando…».
    mensajes.querySelectorAll('.es-pensando').forEach(n => { n.classList.replace('es-pensando', 'es-error'); n.innerHTML = '<p>Se cambió de página antes de la respuesta. Pregunta de nuevo.</p>'; });
    mensajes.scrollTop = mensajes.scrollHeight;
    if (previo.abierto) abrir(true, false);
    function agregar(clase, html) {
        const div = document.createElement('div');
        div.className = `asistente__msg ${clase}`; div.innerHTML = html;
        mensajes.appendChild(div); mensajes.scrollTop = mensajes.scrollHeight;
        return div;
    }

    async function preguntar(texto) {
        texto = texto.trim();
        if (!texto || enviar.disabled) return;
        panel.querySelector('.asistente__sugerencias')?.remove();
        mensajes.querySelectorAll('.asistente__sugerencias').forEach(n => n.remove());
        agregar('asistente__msg--yo', `<p>${esc(texto)}</p>`);
        campo.value = ''; enviar.disabled = true;
        const espera = agregar('asistente__msg--ia es-pensando', '<span class="asistente__puntos" aria-label="Buscando"><i></i><i></i><i></i></span>');
        guardar();
        try {
            const r = await fetch(url, {method: 'POST', credentials: 'same-origin',
                headers: {'Content-Type': 'application/json', 'X-CSRFToken': token, 'Accept': 'application/json'},
                body: JSON.stringify({pregunta: texto})});
            const d = await r.json().catch(() => ({}));
            if (!r.ok) throw new Error(d.error || 'No se pudo responder.');
            espera.classList.remove('es-pensando'); espera.innerHTML = formato(d.respuesta);
            if (d.sugerencias?.length) agregar('asistente__sugerencias', d.sugerencias.map(s => `<button type="button" data-sugerencia>${esc(s)}</button>`).join(''));
        } catch (err) {
            espera.classList.remove('es-pensando'); espera.classList.add('es-error');
            espera.innerHTML = `<p>${esc(err.message || 'No se pudo responder.')}</p>`;
        } finally {
            enviar.disabled = false; mensajes.scrollTop = mensajes.scrollHeight; campo.focus();
            guardar();
        }
    }

    boton.addEventListener('click', () => abrir(panel.hidden));
    panel.querySelector('[data-cerrar]').addEventListener('click', () => { abrir(false); boton.focus(); });
    panel.querySelector('[data-nueva]').addEventListener('click', reiniciar);
    // Al cerrar sesión se borra antes de salir (la página de login también lo borra, por si la sesión venció).
    document.addEventListener('submit', e => { if (/\/logout\/?$/.test(new URL(e.target.action, location.href).pathname)) { try { sessionStorage.removeItem(CLAVE); } catch { /* nada */ } } });
    panel.addEventListener('keydown', e => { if (e.key === 'Escape') { abrir(false); boton.focus(); } });
    mensajes.addEventListener('click', e => { const s = e.target.closest('[data-sugerencia]'); if (s) preguntar(s.textContent); });
    form.addEventListener('submit', e => { e.preventDefault(); preguntar(campo.value); });
    campo.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); preguntar(campo.value); } });
    campo.addEventListener('input', () => { campo.style.height = 'auto'; campo.style.height = Math.min(campo.scrollHeight, 120) + 'px'; });
})();
