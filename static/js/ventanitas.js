/* Ventanitas al pasar el puntero (o al llegar con Tab), sin hacer clic:
   - [data-evidencias]   vista previa de las evidencias (misma API que la ventana de evidencias).
   - [data-ficha-vecino] ficha corta del vecino; el clic abre la ficha completa del buscador.
   - [data-tip] y botones/insignias con title: aviso corto.
   En pantallas táctiles no hay «pasar el puntero»: ahí todo sigue funcionando con el clic de siempre. */
(() => {
    if (!window.matchMedia('(hover: hover)').matches) return;
    const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
    const DISPARADORES = '[data-evidencias], [data-ficha-vecino], [data-tip], .btn[title], .badge[title]';
    const fichas = new Map();
    let pop = null, ancla = null, abrirT = 0, cerrarT = 0, turno = 0;

    function capa() {
        if (pop) return pop;
        pop = document.createElement('div');
        pop.id = 'ventanita'; pop.className = 'ventanita'; pop.setAttribute('role', 'tooltip'); pop.hidden = true;
        pop.addEventListener('mouseenter', () => clearTimeout(cerrarT));
        pop.addEventListener('mouseleave', cerrarLuego);
        document.body.appendChild(pop);
        return pop;
    }

    function ubicar() {
        if (!ancla || pop.hidden) return;
        const r = ancla.getBoundingClientRect(), p = pop.getBoundingClientRect();
        let top = r.bottom + 8;
        if (top + p.height > innerHeight - 8 && r.top - p.height - 8 > 8) top = r.top - p.height - 8;
        const left = Math.min(Math.max(8, r.left + r.width / 2 - p.width / 2), innerWidth - p.width - 8);
        pop.style.top = `${top + scrollY}px`; pop.style.left = `${left + scrollX}px`;
    }

    function pintar(html, tipo) {
        capa();
        pop.className = `ventanita ventanita--${tipo}`;
        pop.innerHTML = html; pop.hidden = false;
        ancla.setAttribute('aria-describedby', 'ventanita');
        ubicar();
    }

    function cerrar() {
        clearTimeout(abrirT); clearTimeout(cerrarT); turno++;
        if (pop) pop.hidden = true;
        ancla?.removeAttribute('aria-describedby'); ancla = null;
    }
    function cerrarLuego() { clearTimeout(cerrarT); cerrarT = setTimeout(cerrar, 160); }

    async function json(url) {
        const r = await fetch(url, {headers: {'Accept': 'application/json'}, credentials: 'same-origin'});
        const d = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(d.error || 'No disponible.');
        return d;
    }

    function htmlEvidencias(d, titulo) {
        const lista = d.evidencias || [];
        const cab = `<div class="ventanita__cab"><b>${lista.length} ${lista.length === 1 ? 'evidencia' : 'evidencias'}</b><span>${esc(titulo)}</span></div>`;
        if (!lista.length) return cab + '<p class="ventanita__vacio">Aún no hay evidencias. Haga clic para subir la primera.</p>';
        const items = lista.slice(0, 4).map(e => `<figure>${e.formato === 'excel'
            ? '<span class="ventanita__pdf ventanita__pdf--excel"><i class="bi bi-file-earmark-excel" aria-hidden="true"></i>EXCEL</span>'
            : e.es_pdf ? '<span class="ventanita__pdf"><i class="bi bi-file-earmark-pdf" aria-hidden="true"></i>PDF</span>'
            : `<img src="${esc(e.url)}" alt="" loading="lazy">`}<figcaption><b>${esc(e.descripcion || e.nombre)}</b><small>${esc(e.fecha)}${e.autor ? ' · ' + esc(e.autor) : ''}</small></figcaption></figure>`).join('');
        const mas = lista.length > 4 ? `y ${lista.length - 4} más · ` : '';
        return `${cab}<div class="ventanita__grilla">${items}</div><p class="ventanita__pie">${mas}Haga clic para abrirlas o subir otra.</p>`;
    }

    function htmlFicha(d) {
        const v = d.vecino || {};
        const iniciales = (v.nombre || '?').replace(/\(.*?\)/g, '').trim().split(/\s+/).slice(0, 2).map(p => p[0]).join('').toUpperCase();
        const chips = [v.extranjero ? `Extranjero/a · ${String(v.nacionalidad || '').replace(/^Sí · /, '')}` : '', v.delegacion, v.territorio]
            .filter(Boolean).map(c => `<span>${esc(c)}</span>`).join('');
        const acts = d.actividades || [], vencidos = acts.filter(a => a.vencido).length;
        return `<div class="ventanita__persona"><span class="ventanita__avatar" aria-hidden="true">${esc(iniciales)}</span><span><b>${esc(v.nombre)}</b><small>${esc(v.rut)}</small></span></div>
            ${chips ? `<div class="ventanita__chips">${chips}</div>` : ''}
            <div class="ventanita__cifras"><span><b>${(d.tickets || []).length}</b>tickets</span><span><b>${acts.length}</b>compromisos</span><span class="${vencidos ? 'es-alerta' : ''}"><b>${vencidos}</b>vencidos</span></div>
            ${v.telefono ? `<p class="ventanita__dato"><i class="bi bi-telephone" aria-hidden="true"></i>${esc(v.telefono)}</p>` : ''}
            <p class="ventanita__pie">Haga clic en el nombre para ver la ficha completa.</p>`;
    }

    function abrir(el) {
        if (ancla === el && pop && !pop.hidden) { clearTimeout(cerrarT); return; }
        cerrar();
        ancla = el;
        const mio = ++turno;
        abrirT = setTimeout(async () => {
            if (el.title) { el.dataset.tip = el.title; if (!el.getAttribute('aria-label') && !el.textContent.trim()) el.setAttribute('aria-label', el.title); el.removeAttribute('title'); }
            if (el.dataset.tip) return pintar(esc(el.dataset.tip), 'aviso');
            const esFicha = 'fichaVecino' in el.dataset, url = esFicha ? el.dataset.fichaVecino : el.dataset.evidencias;
            pintar('<div class="ventanita__cargando"><span class="spinner-border spinner-border-sm" aria-hidden="true"></span> Cargando…</div>', esFicha ? 'ficha' : 'evidencia');
            try {
                // La ficha casi no cambia: se guarda; las evidencias se piden de nuevo por si alguien subió otra.
                const d = esFicha ? await (fichas.get(url) || fichas.set(url, json(url)).get(url)) : await json(url);
                if (mio === turno) pintar(esFicha ? htmlFicha(d) : htmlEvidencias(d, el.dataset.evidenciasTitulo || ''), esFicha ? 'ficha' : 'evidencia');
            } catch (err) {
                if (esFicha) fichas.delete(url);
                if (mio === turno) pintar(esc(err.message || 'No disponible.'), 'aviso');
            }
        }, el.matches('[data-evidencias], [data-ficha-vecino]') ? 280 : 120);
    }

    document.addEventListener('mouseover', e => {
        const el = e.target.closest?.(DISPARADORES);
        if (el && !el.closest('.ventanita')) abrir(el);
    });
    document.addEventListener('mouseout', e => {
        const el = e.target.closest?.(DISPARADORES);
        if (el && el === ancla && !el.contains(e.relatedTarget)) cerrarLuego();
    });
    document.addEventListener('focusin', e => {
        const el = e.target.closest?.(DISPARADORES);
        el ? abrir(el) : (ancla && !e.target.closest('.ventanita') && cerrar());
    });
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && ancla) cerrar(); });
    document.addEventListener('click', e => {
        const v = e.target.closest('[data-ficha-vecino]');
        if (v && window.sigedAbrirFicha) { e.preventDefault(); cerrar(); window.sigedAbrirFicha(v.dataset.fichaVecino); }
        else if (e.target.closest('[data-evidencias]')) cerrar();
    });
    window.addEventListener('scroll', () => { if (ancla) cerrar(); }, {passive: true});
})();
