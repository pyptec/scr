/* Read-only history; timestamps are shown in Colombia and retained in UTC. */
(() => {
    const latest = typeof document === 'undefined' ? null : document.getElementById('engineLatest');
    const esc = value => String(value ?? 'Sin dato').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    const date = value => value ? `${new Date(value).toLocaleString('es-CO', {timeZone: 'America/Bogota', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', fractionalSecondDigits: 3, hour12: false})} (${esc(value)} UTC)` : 'No confirmado';
    const fmt = value => value == null ? 'Sin dato' : esc(value);
    const duration = n => {
        if (typeof n !== 'number' || !Number.isFinite(n) || n < 0) return 'Sin dato';
        let v = Math.round(n);
        const days = Math.floor(v / 86400); v %= 86400;
        const hours = Math.floor(v / 3600); v %= 3600;
        const minutes = Math.floor(v / 60), seconds = v % 60;
        const fields = [[days, 'día', 'días'], [hours, 'hora', 'horas'],
                        [minutes, 'minuto', 'minutos'], [seconds, 'segundo', 'segundos']];
        return fields.filter(x => x[0] !== 0).map(([value, one, many]) => `${value} ${value === 1 ? one : many}`).join(' ') || '0 segundos';
    };
    if (typeof module !== 'undefined' && module.exports) module.exports = {duration};
    if (!latest) return;
    const hours = s => s?.value ?? null;
    const hourObservation = s => s ? `${s.value} ${s.unit ?? "h"} (${date(s.timestamp_utc)}; ${s.source}, evento ${s.event_id})` : 'Sin dato';
    const batteryObservation = s => s ? `${hourObservation(s)}; SA ${s.source_address === 234 ? 'EA' : s.source_address}; PGN FEF7; ${s.quality} / ${s.confidence}` : 'Sin dato';
    const increment = s => s.external_reported_delta != null
        ? `Reportado: ${Number(s.external_reported_delta.toFixed(6))} h (${duration(s.external_reported_delta * 3600)})`
        : s.hourmeter_observations?.estimated_delta != null
            ? `Estimado no verificado: ${Number(s.hourmeter_observations.estimated_delta.toFixed(6))} h (${duration(s.hourmeter_observations.estimated_delta * 3600)})` : 'Sin dato';
    const startLabel = s => s.started_at_utc ? `START automático: ${date(s.started_at_utc)}` : s.external_reports?.[0]?.reported_start_utc ? `Inicio externo (${esc(s.external_reports[0].start_precision)}): ${date(s.external_reports[0].reported_start_utc)}` : 'Arranque no confirmado';
    const external = d => (d.external_reports || []).map(r =>
        `Fuente: ${r.source}; previo: ${r.previous_hours} h (${r.previous_at_utc ? date(r.previous_at_utc) : 'hora desconocida'}); posterior: ${r.posterior_hours} h (${r.posterior_at_utc ? date(r.posterior_at_utc) : 'hora desconocida'}); inicio externo: ${r.reported_start_utc ? date(r.reported_start_utc) : 'Sin dato'} (${r.start_precision}); registrado: ${date(r.registered_at_utc)}; responsable: ${r.responsible || 'Sin dato'}; nota: ${r.note || 'Sin dato'}`).join('\n') || 'Sin informe externo';
    const priorContext = d => (d.prior_observation_context || []).map(g =>
        `ID ${g.gap_id}: ${date(g.started_at_utc)} → ${date(g.recovered_at_utc)} (${g.reason})`).join('; ') || 'Sin dato';
    let offset = 0;
    let busy = false;
    const rendered = new WeakMap();
    const setHtml = (element, markup) => {
        if (rendered.get(element) === markup) return false;
        element.innerHTML = markup;
        rendered.set(element, markup);
        return true;
    };
    async function get(path) { const r = await fetch(path); if (!r.ok) throw Error('No disponible'); return r.json(); }
    async function load() {
        if (busy) return;
        busy = true;
        try {
            const status = await get('/api/j1939/status');
            if (status.engineIntegration?.enabled === false) {
                rendered.delete(latest);
                latest.textContent = status.engineIntegration.initializationOrOfferError
                    ? 'Historial no disponible: error de integración' : 'Historial no habilitado';
                return;
            }
            const data = await get('/api/j1939/engine/latest');
            const expected = ['engine_speed','coolant_temperature','engine_total_hours','dc_voltage_field_1'];
            setHtml(latest, expected.map(key => {
                const s = data.signals.find(x => x.key === key && x.sourceAddress === 'EA');
                if (!s) return `<article class="j1939-signal">${esc(key === 'dc_voltage_field_1' ? 'Voltaje de batería (V)' : key)}: Sin dato de SA EA</article>`;
                const age = (Date.now() - Date.parse(s.timestampUtc)) / 1000;
                const stale = !Number.isFinite(age) || age < 0 || age > 15;
                return `<article class="j1939-signal"><span>${esc(key === 'dc_voltage_field_1' ? 'Voltaje de batería (V)' : s.name)}</span><strong>${fmt(s.value)} ${esc(s.unit)}</strong><small>${stale ? 'DESACTUALIZADO · ' : ''}${esc(s.quality)} · ${esc(s.confidence)} · PGN ${esc(s.pgn)} · SA ${esc(s.sourceAddress)}<br>Muestra: ${date(s.timestampUtc)}<br>Último cambio: ${date(s.lastChangedAt)}<br>Última publicación (${esc(s.publishReason)}): ${date(s.lastPublishedAt)}</small></article>`;
            }).join('') + `<article class="j1939-signal"><span>Estado del motor</span><strong>${esc(data.engine.state ?? 'UNKNOWN')}</strong><small>${esc(data.engine.quality ?? 'NO_DATA')} · ${data.engine.observationQuotaReached ? 'CUOTA ALCANZADA: nuevas observaciones no se conservan · ' : ''}Última observación: ${date(data.engine.lastObservationUtc)}</small></article>`);
            const page = await get(`/api/j1939/engine/sessions?limit=20&offset=${offset}`);
            const el = document.getElementById('engineHistory');
            const changed = setHtml(el, page.sessions.length ? '<table><thead><tr><th>Fecha / inicio</th><th>Apagado confirmado</th><th>Tiempo</th><th>RPM máxima</th><th>Horómetro validado</th><th>Estado</th><th>Calidad</th><th>Detalle</th></tr></thead><tbody>' + page.sessions.map(s => `<tr><td>${s.start_event_id && s.started_at_utc ? `START confirmado: ${date(s.started_at_utc)}` : `Primera observación (inicio no confirmado): ${date(s.observed_from_utc)}`}</td><td>${s.stop_event_id ? date(s.ended_at_utc) : 'No confirmado'}</td><td>${duration(s.duration_seconds ?? s.elapsed_seconds)}${s.duration_seconds == null && s.elapsed_seconds != null ? (s.elapsed_reference === 'confirmed_start' ? ' desde START confirmado' : ' desde primera observación') : ''}</td><td>${fmt(s.rpm_max)}</td><td>${s.hourmeter_delta == null ? 'Sin dato validado' : `${fmt(s.hourmeter_delta)} h`}</td><td>${esc(s.status)}</td><td>${esc(s.quality)}</td><td><button type="button" data-session="${esc(s.session_id)}">Detalle</button></td></tr>`).join('') + '</tbody></table>' : 'Sin sesiones');
            if (changed) el.querySelectorAll('[data-session]').forEach(button => button.addEventListener('click', async () => {
                try { const d = await get('/api/j1939/engine/sessions/' + encodeURIComponent(button.dataset.session)); document.getElementById('engineDetail').textContent = `Sesión ${d.session_id}\nInicio: ${date(d.started_at_utc)}\nConfirmación START: ${d.start_event_id ? 'Automática' : 'No disponible'}\nPrimera observación: ${date(d.observed_from_utc)}\nParada confirmada: ${d.stop_event_id ? date(d.ended_at_utc) : 'No disponible'}\nRPM primera observación RUNNING: ${d.initial_rpm ?? 'Sin dato'} · máxima persistida: ${d.rpm_max ?? 'Sin dato'} · final: ${d.final_rpm ?? 'Sin dato'}\nRefrigerante inicial/final: ${hourObservation(d.coolant_observations?.first)} / ${hourObservation(d.coolant_observations?.last)} · máxima de muestras persistidas: ${hourObservation(d.coolant_observations?.maximum)}\nHorómetro asociado START/STOP: ${hours(d.hourmeter_observations?.start) ?? 'Sin dato'} / ${hours(d.hourmeter_observations?.stop) ?? 'Sin dato'} h · Horómetro previo/posterior: ${hourObservation(d.hourmeter_observations?.prior)} / ${hourObservation(d.hourmeter_observations?.posterior)} · diferencia: ${increment(d)} · continuidad: ${d.hourmeter_observations?.continuity ?? 'CONTINUIDAD_NO_DETERMINADA'}\nInforme externo: ${external(d)}\nTiempo transcurrido (${d.elapsed_reference === 'confirmed_start' ? 'START confirmado' : 'primera observación RUNNING'}): ${duration(d.elapsed_seconds)}\nTiempo verificado: ${duration(d.verified_seconds)} (${d.verified_seconds ?? 'Sin dato'} s) · Estado: ${d.status}\nInterrupciones vinculadas: ${d.observation_gaps.length} · Contexto previo no vinculado: ${(d.prior_observation_context || []).length} (${priorContext(d)}) · Evidencia: ${d.evidence.map(e => e.integrity).join(', ') || 'Sin dato'}\nVoltaje de batería inicial / mínimo / final: ${batteryObservation(d.dc_voltage_observations?.first)} / ${batteryObservation(d.dc_voltage_observations?.minimum)} / ${batteryObservation(d.dc_voltage_observations?.last)} · PGN FEF7, identificación confirmada para SAMEE200 Alkosto\nRefrigerante primera / última muestra en sesión: ${hourObservation(d.coolant_observations?.first_observed)} / ${hourObservation(d.coolant_observations?.last_observed)}\nEventos: ${(d.events || []).map(e => `${e.event_type}: ${date(e.timestamp_utc)} (SA ${e.source_address})`).join('; ') || 'Sin eventos'}\nLagunas: ${(d.observation_gaps || []).map(g => `${date(g.started_at_utc)} — ${date(g.recovered_at_utc)}`).join('; ') || 'Ninguna registrada'}\nAdvertencias: ${d.warnings.join(', ') || 'ninguna'}`; }
                catch (_) { document.getElementById('engineDetail').textContent = 'Detalle no disponible'; }
            }));
            if (offset === 0 && page.sessions.length) {
                const d = await get('/api/j1939/engine/sessions/' + encodeURIComponent(page.sessions[0].session_id));
                const lastText = `Inicio: ${d.started_at_utc ? date(d.started_at_utc) : 'Arranque no confirmado'} · Primera observación: ${date(d.observed_from_utc)} · Parada confirmada: ${d.stop_event_id ? date(d.ended_at_utc) : 'No disponible'} · RPM primera observación RUNNING / máxima registrada / final: ${d.initial_rpm ?? 'Sin dato'} / ${d.rpm_max ?? 'Sin dato'} / ${d.final_rpm ?? 'Sin dato'} · Refrigerante inicial / final: ${hours(d.coolant_observations?.first) ?? 'Sin dato'} / ${hours(d.coolant_observations?.last) ?? 'Sin dato'} °C · Horómetro observado previo / posterior: ${hourObservation(d.hourmeter_observations?.prior)} / ${hourObservation(d.hourmeter_observations?.posterior)} · incremento: ${increment(d)} · Tiempo transcurrido (${d.elapsed_reference === 'confirmed_start' ? 'START confirmado' : 'primera observación RUNNING'}): ${duration(d.elapsed_seconds)} · Tiempo verificado: ${duration(d.verified_seconds)} (${d.verified_seconds ?? 'Sin dato'} s) · Estado: ${d.status} · Interrupciones vinculadas: ${d.observation_gaps.length} · Contexto previo no vinculado: ${(d.prior_observation_context || []).length} (${priorContext(d)}) · Evidencia: ${(d.evidence || []).map(e => e.integrity).join(', ') || 'Sin dato'} · Advertencias: ${d.warnings.join(', ') || 'ninguna'}`;
                const compact = `${d.start_event_id && d.started_at_utc ? 'START confirmado: ' + date(d.started_at_utc) : 'Primera observación (inicio no confirmado): ' + date(d.observed_from_utc)} · Parada: ${d.stop_event_id ? date(d.ended_at_utc) : 'No confirmada'} · ${duration(d.duration_seconds ?? d.elapsed_seconds)} · ${esc(d.quality)}`;
                setHtml(document.getElementById('engineLastSession'), `<p>${compact}</p><details><summary>Ver detalles / Ocultar detalles</summary><p>${esc(lastText)}</p></details>`);
            }
        } catch (_) { rendered.delete(latest); latest.textContent = 'Historial o telemetría no disponible'; }
        finally { busy = false; }
    }
    document.getElementById('engineMore').addEventListener('click', () => { offset += 20; load(); });
    load(); setInterval(load, 30000);
})();
