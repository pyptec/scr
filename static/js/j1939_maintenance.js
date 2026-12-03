/* Read-only session history and CSV; never commands or changes the recorder. */
(() => {
    if (!location.pathname.endsWith('/grupos')) return;
    const root = document.getElementById('maintenanceHistory');
    if (!root) return;
    const demo = !!document.querySelector('.demo-banner');
    const endpoint = demo ? '/api/demo/j1939/maintenance' : '/api/j1939/engine/maintenance';
    root.className = 'j1939-diagnostics';
    root.innerHTML = '<h3>Historial de mantenimiento</h3><p>Filtro por fecha de arranque confirmado o primera observación, en hora de Colombia.</p><form class="solar-filter" id="maintenanceFilter"><label>Desde<input type="date" id="maintenanceFrom"></label><label>Hasta<input type="date" id="maintenanceTo"></label><button type="submit">Consultar historial</button><button type="button" id="maintenanceCsv" disabled>Exportar CSV</button></form><p id="maintenanceStatus" role="status">Sin consulta</p><div class="tabla-box"><table class="tabla-valores"><thead><tr><th>Electrógeno</th><th>Arranque</th><th>Parada</th><th>Duración</th><th>Estado</th><th>Calidad</th></tr></thead><tbody id="maintenanceRows"></tbody></table></div>';
    const $ = id => document.getElementById(id);
    const date = value => value ? new Date(value).toLocaleString('es-CO', {timeZone:'America/Bogota', hour12:false}) : 'No confirmado';
    const safeCsv = value => {
        let text = value == null ? '' : String(value);
        if (/^[\s\u0000-\u001f]*[=+@-]/.test(text)) text = "'" + text;
        return '"' + text.replace(/"/g, '""') + '"';
    };
    let result = null, requestId = 0;
    async function load() {
        const id = ++requestId, from = $('maintenanceFrom').value, to = $('maintenanceTo').value;
        result = null; $('maintenanceCsv').disabled = true;
        $('maintenanceRows').replaceChildren();
        if (from && to && from > to) { $('maintenanceStatus').textContent = 'La fecha inicial debe ser anterior o igual a la final.'; return; }
        $('maintenanceStatus').textContent = 'Consultando…';
        const params = new URLSearchParams(); if (from) params.set('from',from); if (to) params.set('to',to);
        try {
            const response = await fetch(endpoint + '?' + params.toString());
            const data = await response.json();
            if (!response.ok) throw new Error(data.error || 'Historial no disponible');
            if (id !== requestId) return;
            if (demo && data.mode !== 'SYNTHETIC_08C16') throw new Error('Origen de demostración no válido');
            result = data;
            $('maintenanceStatus').textContent = `${demo ? 'SIMULACIÓN · ' : ''}${data.sessions.length} sesiones · ${data.confirmed_starts} arranques confirmados · ${data.verified_seconds} s verificados (no es horómetro)`;
            for (const row of data.sessions) {
                const tr = document.createElement('tr');
                for (const value of [row.equipment_id, date(row.started_at_utc), date(row.ended_at_utc), row.duration_seconds == null ? 'Indeterminada' : row.duration_seconds + ' s', row.status, row.quality]) {
                    const td = document.createElement('td'); td.textContent = value ?? 'Sin datos'; tr.append(td);
                }
                $('maintenanceRows').append(tr);
            }
            $('maintenanceCsv').disabled = false;
        } catch (error) {
            if (id === requestId) $('maintenanceStatus').textContent = `Historial no disponible: ${error.message}`;
        }
    }
    $('maintenanceFilter').addEventListener('submit', event => { event.preventDefault(); load(); });
    for (const id of ['maintenanceFrom','maintenanceTo']) $(id).addEventListener('change', () => { requestId++; result = null; $('maintenanceCsv').disabled = true; $('maintenanceStatus').textContent = 'Filtros cambiados; consulte de nuevo.'; });
    $('maintenanceCsv').addEventListener('click', () => {
        if (!result) return;
        const lines = [['origen','electrogeno','arranque_colombia','arranque_utc','parada_colombia','parada_utc','duracion_segundos','estado','calidad','tiempo_verificado_segundos']];
        for (const row of result.sessions) lines.push([demo ? 'SIMULADO' : 'J1939', row.equipment_id, date(row.started_at_utc), row.started_at_utc, date(row.ended_at_utc), row.ended_at_utc, row.duration_seconds, row.status, row.quality, row.verified_seconds]);
        const blob = new Blob(['\ufeff' + lines.map(line => line.map(safeCsv).join(',')).join('\r\n') + '\r\n'], {type:'text/csv;charset=utf-8'});
        const url = URL.createObjectURL(blob), link = document.createElement('a'); link.href = url; link.download = demo ? 'historial_j1939_simulado.csv' : 'historial_j1939.csv'; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
    load();
})();
