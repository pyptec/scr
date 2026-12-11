/* Reorganiza componentes existentes sin volver a consultar datos. */
(() => {
    const $ = id => document.getElementById(id);
    const solar = document.querySelector('.solar-panel');
    if (!solar || !$('solarFiltro')) return;
    const labels = ['Resumen energético', 'Detalle energético', 'Análisis económico', 'Calidad y diagnóstico', 'Reportes y exportaciones', 'Grupos electrógenos'];
    const ids = ['resumen', 'detalle', 'economico', 'calidad', 'reportes', 'grupos'];
    const section = location.pathname.split('/').filter(Boolean).pop();
    const initial = Math.max(0, ids.indexOf(section));
    const nav = document.createElement('nav');
    nav.className = 'vista-nav'; nav.id = 'dashboard-nav'; nav.setAttribute('aria-label', 'Secciones del dashboard');
    document.body.insertBefore(nav, document.querySelector('.container'));
    const toggle = document.querySelector('.menu-toggle');
    toggle.addEventListener('click', () => { const open = nav.classList.toggle('is-open'); toggle.setAttribute('aria-expanded', String(open)); });
    document.addEventListener('keydown', event => { if (event.key === 'Escape' && nav.classList.contains('is-open')) { nav.classList.remove('is-open'); toggle.setAttribute('aria-expanded', 'false'); toggle.focus(); } });
    const panes = ids.map((id, i) => {
        const pane = document.createElement('section');
        pane.id = `vista-${id}`; pane.className = 'vista-panel'; pane.hidden = i !== initial;
        pane.setAttribute('aria-labelledby', `tab-${id}`);
        const button = document.createElement('a'); button.href = `/dashboard/${id}`; button.id = `tab-${id}`;
        button.textContent = labels[i]; button.setAttribute('aria-controls', pane.id); if (i === initial) button.setAttribute('aria-current', 'page');
        button.addEventListener('click', () => { if (typeof rangoSolarConsultado !== 'undefined' && rangoSolarConsultado) { try { sessionStorage.setItem('samee08c14range', JSON.stringify([$('fechaInicioReporte').value, $('fechaFinReporte').value])); } catch (_) {} } }); nav.append(button); return pane;
    });
    {
        const networkLink = document.createElement('a');
        networkLink.href = '/dashboard/red';
        networkLink.textContent = 'Configuración de red';
        nav.append(networkLink);
    }
    const panels = document.createElement('div'); panels.className = 'vistas'; panels.append(...panes);
    const cards = solar.querySelector('.solar-cards');
    for (const id of ['solarV29','solarV30']) $(id).parentNode.append(document.createTextNode(' · cobertura común'));
    const grid = solar.querySelector('.solar-charts');
    const graphs = Array.from(grid.children);
    const container = document.querySelector('.container');
    solar.append(panels);
    solar.querySelector('#solarTitulo').hidden = true;
    solar.querySelector('#solarTitulo + p').hidden = true;
    solar.querySelectorAll(':scope > .solar-note').forEach(node => { node.hidden = true; });
    const intro = document.createElement('div'); intro.className = 'resumen-heading';
    intro.innerHTML = '<div><span class="vista-eyebrow">SAMEE200 · MONITOREO SOLAR</span><h2>Resumen energético</h2><p>Una vista del período consultado, su valoración y la calidad disponible.</p></div>';
    const kpis = document.createElement('div'); kpis.className = 'resumen-kpis';
    kpis.innerHTML = '<article><span>Generación del período</span><strong data-copy="solarET">Sin datos</strong><small>EPImp · intervalo común</small></article><article><span>Valor económico de referencia</span><strong data-copy="solarVT">Sin datos</strong><small>Referencia no certificada · consulte la calidad</small><small data-copy="solarEQT"></small></article><article><span>Potencia total</span><strong id="resumenPotenciaTotal">Sin datos</strong><small id="resumenPotenciaDetalle"></small></article><article><span>Calidad y cobertura</span><small data-copy="solarEQT">Sin consulta</small><small data-copy="solarTarifaEstado"></small></article>';
    const summaryGrid = document.createElement('div'); summaryGrid.className = 'resumen-graficas';
    const economicGraphTitle = graphs[2].querySelector('h3');
    if (economicGraphTitle) economicGraphTitle.textContent = 'Valor económico de referencia acumulado';
    graphs[0].classList.add('grafica-principal'); graphs[1].classList.add('grafica-principal');
    const econPie = document.createElement('div'); econPie.className = 'participacion-economica';
    econPie.innerHTML = '<h3>Participación económica de referencia</h3><p id="participacionEconomicaTexto">Sin datos comparables.</p><div class="solar-plot"><canvas id="participacionEconomica"></canvas></div><small>Con una tarifa común positiva, la participación coincide con la energética.</small>';
    summaryGrid.append(graphs[0], graphs[1], graphs[3], econPie);
    panes[0].append(intro, kpis, summaryGrid);
    const controls = document.createElement('div'); controls.className = 'consulta-solar';
    controls.append($('solarFiltro'), solar.querySelector('.solar-tarifa'), $('solarPeriodo'), $('solarEstado'));
    panels.before(controls);
    if (initial === 0) kpis.after(controls);
    if (initial === 5) controls.hidden = true;
    const detailTitle = document.createElement('div'); detailTitle.innerHTML = '<span class="vista-eyebrow">MEDICIÓN POR RAMA</span><h2>Detalle energético</h2><p>Potencia y generación positiva por dispositivo. El contador inverso se conserva separado.</p>';
    const detailTable = document.createElement('div');
    detailTable.className = 'tabla-box mt';
    detailTable.innerHTML = '<h3>Mediciones energéticas por rama</h3><p>Generación del período calculada desde EPImp; no es exportación neta a la red.</p><table class="tabla-valores"><thead><tr><th>Rama</th><th>Potencia actual</th><th>Generación del período</th><th>Calidad y cobertura</th></tr></thead><tbody><tr><td>ME337-1</td><td data-copy="solarP29">Sin datos</td><td data-copy="solarE29">Sin datos</td><td data-copy="solarEQ29">Sin datos</td></tr><tr><td>ME337-2</td><td data-copy="solarP30">Sin datos</td><td data-copy="solarE30">Sin datos</td><td data-copy="solarEQ30">Sin datos</td></tr></tbody></table>';
    const warning = document.createElement('p');
    warning.className = 'solar-note';
    warning.innerHTML = 'Mediciones en verificación. <a href="/dashboard/calidad">Consultar calidad y cobertura</a>.';
    const detailKpis = document.createElement('div'); detailKpis.className = 'resumen-kpis';
    detailKpis.innerHTML = '<article><span>Potencia máxima total del período</span><strong id="detalleMax">Sin datos</strong><small>Muestras comparables · kW</small></article><article><span>Potencia media total del período</span><strong id="detalleMedia">Sin datos</strong><small>Media aritmética de muestras comparables</small></article><article><span>Generación solar EPImp</span><strong data-copy="solarET">Sin datos</strong><small>Intervalo común</small></article><article><span>Generación específica</span><strong id="detalleEspecifica">Sin datos</strong><small>kWh/kWp · capacidad nominal 268,515 kWp</small></article><article><span>Valor económico de referencia</span><strong data-copy="solarVT">Sin datos</strong><small>Referencia no certificada</small></article>';
    const historical = document.createElement('div'); historical.className = 'resumen-kpis';
    historical.innerHTML = '<article><span>Última potencia registrada ME337-1</span><strong id="detalleUltima1">Sin datos</strong></article><article><span>Última potencia registrada ME337-2</span><strong id="detalleUltima2">Sin datos</strong></article>';
    const detailPlot = document.createElement('div'); detailPlot.className = 'participacion-economica';
    detailPlot.innerHTML = '<h3>Potencia activa por rama y total</h3><div class="solar-plot"><canvas id="solarPowerDetail"></canvas></div><small>kW · marcas de tiempo en Colombia</small>';
    panes[1].append(detailTitle, warning, detailKpis, cards, historical, detailPlot);
    const economicTitle = document.createElement('div'); economicTitle.innerHTML = '<span class="vista-eyebrow">VALORACIÓN DE REFERENCIA</span><h2>Análisis económico</h2><p>Valor de referencia de la generación; no representa necesariamente ahorro facturado ni ingresos.</p>';
    const economicCards = document.createElement('div'); economicCards.className = 'resumen-kpis economic-kpis';
    economicCards.innerHTML = '<article><span>ME337-1</span><strong data-copy="solarV29">Sin datos</strong><small data-copy="solarEQ29"></small></article><article><span>ME337-2</span><strong data-copy="solarV30">Sin datos</strong><small data-copy="solarEQ30"></small></article><article><span>Total de referencia</span><strong data-copy="solarVT">Sin datos</strong><small data-copy="solarTarifaEstado"></small></article>';
    const economicShare = document.createElement('div');
    economicShare.className = 'participacion-economica';
    economicShare.innerHTML = '<h3>Participación económica por rama</h3><p data-copy="participacionEconomicaTexto">Sin datos comparables.</p><small>Con tarifa común positiva coincide con la participación energética válida.</small>';
    panes[2].append(economicTitle, economicCards, economicShare, graphs[2]);
    const qualityTitle = document.createElement('div'); qualityTitle.innerHTML = '<span class="vista-eyebrow">ESTADO Y COBERTURA</span><h2>Calidad y diagnóstico</h2><p>Las ausencias o lagunas no confirman una falla física. Las lecturas antiguas no representan potencia actual.</p>';
    const quality = document.createElement('div'); quality.className = 'resumen-kpis';
    quality.innerHTML = '<article><span>ME337-1 · última lectura disponible</span><strong id="diagnosticoRama1">Sin consulta</strong><small id="diagnosticoDetalle1"></small></article><article><span>ME337-2 · última lectura disponible</span><strong id="diagnosticoRama2">Sin consulta</strong><small id="diagnosticoDetalle2"></small></article>';
    const meterTitle = document.createElement('h3'); meterTitle.textContent = 'Estado de los medidores';
    const communication = document.createElement('p'); communication.textContent = 'Datos registrados en el período consultado. Comunicación Modbus actual: no verificada.';
    const totalTitle = document.createElement('h3'); totalTitle.textContent = 'Energía consolidada';
    const totalCard = document.createElement('div'); totalCard.className = 'resumen-kpis';
    totalCard.innerHTML = '<article><span>Energía calculada desde contador</span><strong id="diagnosticoTotal">Sin consulta</strong><small id="diagnosticoTotalDetalle"></small></article>';
    const coverageTitle = document.createElement('h3'); coverageTitle.textContent = 'Cobertura del período';
    const coverage = document.createElement('div'); coverage.className = 'resumen-kpis';
    coverage.innerHTML = '<article><span>Período solicitado · Colombia</span><strong data-copy="solarPeriodo">Sin consulta</strong><small>Fin exclusivo.</small></article><article><span>Cobertura energética · tramo seleccionado</span><strong id="diagnosticoCobertura">Sin consulta</strong><progress id="diagnosticoProgreso" max="100" value="0" aria-label="Porcentaje temporal del tramo seleccionado frente al período solicitado" hidden></progress><small>Cobertura de adquisición no verificada; no es porcentaje de muestras válidas.</small></article>';
    panes[3].append(qualityTitle, meterTitle, communication, quality, totalTitle, totalCard, coverageTitle, coverage);
    const findings = document.createElement('section'); findings.className = 'calidad-hallazgos';
    findings.innerHTML = '<h3>Alertas y hallazgos</h3><p id="diagnosticoHallazgos" role="status">Sin consulta.</p>';
    panes[3].append(findings);
    const diagnosticDetails = document.createElement('details');
    diagnosticDetails.className = 'calidad-avanzada';
    diagnosticDetails.innerHTML = '<summary>Diagnóstico técnico avanzado</summary><details><summary>Continuidad energética</summary><p id="diagnosticoIntervalos">Sin consulta.</p></details><details><summary>Contadores y fronteras</summary><p id="diagnosticoContadores">Sin consulta.</p></details><details><summary>Escalas y validación metrológica</summary><p>Escala de potencia pendiente de validación; calibración e identificación de variables Modbus pendientes de acreditación. La comparación puntual de corriente con pinza no valida todas las magnitudes.</p></details><details id="diagnosticoGateway"><summary>Procedencia histórica del gateway</summary></details>';
    panes[3].append(diagnosticDetails);
    function renderDiagnostic() {
        const data = window.solarDatosConsultados;
        const set = (id, text) => { $(id).textContent = text; };
        if (!data) {
            ['diagnosticoRama1','diagnosticoRama2','diagnosticoTotal','diagnosticoCobertura'].forEach(id => set(id, 'Sin consulta'));
            ['diagnosticoDetalle1','diagnosticoDetalle2','diagnosticoTotalDetalle'].forEach(id => set(id, ''));
            set('diagnosticoIntervalos', 'Sin consulta.'); set('diagnosticoContadores', 'Sin consulta.'); set('diagnosticoHallazgos', 'Sin consulta.'); $('diagnosticoProgreso').hidden = true; return;
        }
        const validTime = ts => Number.isFinite(ts) && ts > 0 && Number.isFinite(new Date(ts * 1000).getTime());
        const date = ts => validTime(ts) ? new Date(ts * 1000).toLocaleString('es-CO', {timeZone:'America/Bogota'}) : 'No disponible';
        const start = Date.parse($('fechaInicioReporte').value + ':00-05:00') / 1000;
        const end = Date.parse($('fechaFinReporte').value + ':00-05:00') / 1000;
        const duration = seconds => `${(seconds / 3600).toLocaleString('es-CO', {maximumFractionDigits:2})} h`;
        const state = value => ({valido_provisional:'datos registrados',ausente_o_desactualizada:'ausente o desactualizada',valido:'datos registrados',estimado:'frontera interpolada',parcial:'parcial',insuficiente:'insuficiente',sin_datos:'sin datos',no_configurado:'sin configurar',configurado:'configurado',contador_decreciente:'contador decreciente o reinicio',salto_anomalo:'salto anómalo',discontinuidad_metrologica_incierta:'incertidumbre metrológica',duplicado_conflictivo_o_invalido:'lecturas conflictivas o inválidas'})[value] || value || 'no disponible';
        const span = (energy, value) => {
            const c = energy && energy.cobertura;
            if (value == null || !c || !Number.isFinite(start) || !Number.isFinite(end) || !validTime(c.inicio_utc) || !validTime(c.fin_utc) || c.inicio_utc < start || c.fin_utc > end || c.fin_utc <= c.inicio_utc || end <= start) return 'Tramo seleccionado no disponible';
            const seconds = c.fin_utc - c.inicio_utc;
            return `${date(c.inicio_utc)} — ${date(c.fin_utc)} · ${duration(seconds)} / ${duration(end-start)} (${(100*seconds/(end-start)).toLocaleString('es-CO',{maximumFractionDigits:2})} % del tiempo solicitado) · excluido ${duration(end-start-seconds)} (antes ${duration(c.inicio_utc-start)}, después ${duration(end-c.fin_utc)})`;
        };
        const ids = Array.isArray(data.ramas) ? data.ramas.filter(x => x && x.device_id != null).map(x => String(x.device_id)) : Object.keys(data.dispositivos || {});
        const intervalLines = [], counterLines = [], alerts = [];
        [1,2].forEach(i => { set(`diagnosticoRama${i}`, 'Medidor no disponible'); set(`diagnosticoDetalle${i}`, 'Sin metadatos de esta rama.'); });
        ids.slice(0,2).forEach((id, i) => {
            const m = (data.dispositivos || {})[id] || {}, e = m.generacion_periodo || {};
            const ts = m.potencia_timestamp_utc, age = validTime(ts) && ts <= Date.now()/1000 ? Math.floor(Date.now()/1000-ts) : null;
            const point = (Array.isArray(m.potencia_serie_kw) ? m.potencia_serie_kw : []).find(p => p && p.timestamp_utc === ts && Number.isFinite(p.valor));
            const value = Number.isFinite(m.potencia_kw) ? m.potencia_kw : point && point.valor;
            set(`diagnosticoRama${i+1}`, !validTime(ts) ? 'Sin lectura de potencia con fecha válida' : `${Number.isFinite(value) ? `${value.toLocaleString('es-CO',{maximumFractionDigits:3})} kW` : 'Valor de potencia no disponible'} · ${date(ts)}`);
            set(`diagnosticoDetalle${i+1}`, `Antigüedad: ${age == null ? 'no disponible' : duration(age)} · ${state(m.potencia_quality)}`);
            const gaps = e.lagunas_internas;
            const intervals = (items, reason=false) => Array.isArray(items) ? (items.length ? items.map(s => `${date(s.inicio_utc)} — ${date(s.fin_utc)}${reason ? ` (${state(s.motivo)})` : ''}`).join('; ') : 'ninguno informado') : 'no disponibles';
            const c = e.cobertura || {};
            const boundary = e.metodo === 'interpolacion_lineal' ? `Interpolación de fronteras: ${validTime(c.primera_muestra_utc) && validTime(c.ultima_muestra_utc) ? [c.inicio_utc !== c.primera_muestra_utc ? 'inicio' : null,c.fin_utc !== c.ultima_muestra_utc ? 'fin' : null].filter(Boolean).join(' y ') || 'detalle no disponible' : 'inicio o fin; detalle no disponible'}.` : e.metodo === 'observado' ? 'Fronteras observadas.' : 'Método de fronteras no disponible.';
            intervalLines.push(`ME337-${i+1}: continuidad ${state(e.quality)}. Lagunas internas: ${intervals(gaps)}; tramos admisibles: ${intervals(e.segmentos_disponibles)}; tramos rechazados: ${intervals(e.segmentos_rechazados, true)}.`);
            counterLines.push(`ME337-${i+1}: último contador EPImp ${date(m.contador_positivo_timestamp_utc)}. ${boundary} Control de saltos: ${state(e.control_salto)}.`);
            if (Array.isArray(gaps) && gaps.length) alerts.push(`ME337-${i+1}: ${gaps.length} laguna(s) interna(s) informada(s).`);
            if (e.metodo === 'interpolacion_lineal') alerts.push(`ME337-${i+1}: se interpoló al menos una frontera.`);
            if (e.control_salto === 'no_configurado') alerts.push(`ME337-${i+1}: control de saltos sin configurar.`);
            if (['contador_decreciente','salto_anomalo'].includes(e.quality)) alerts.push(`ME337-${i+1}: ${state(e.quality)}.`);
            if (Array.isArray(e.segmentos_rechazados)) e.segmentos_rechazados.forEach(s => { if (s && ['contador_decreciente','salto_anomalo'].includes(s.motivo)) alerts.push(`ME337-${i+1}: tramo rechazado por ${state(s.motivo)}.`); });
            if (e.quality === 'discontinuidad_metrologica_incierta') alerts.push(`ME337-${i+1}: incertidumbre metrológica en el período.`);
        });
        const total = data.generacion_total_kwh || {};
        set('diagnosticoTotal', total.valor == null ? 'Energía no disponible' : `${Number(total.valor).toLocaleString('es-CO')} kWh`);
        const common = data.generacion_comun_por_rama || {};
        const methods = ids.slice(0,2).map(id => common[id]).filter(Boolean);
        set('diagnosticoTotalDetalle', total.valor == null ? `No hay un tramo común admisible: ${state(total.quality)}.` : `ME337-1 y ME337-2 · ${state(total.quality)}${methods.some(e => e.metodo === 'interpolacion_lineal') ? ' · incluye frontera interpolada' : methods.length === 2 && methods.every(e => e.metodo === 'observado') ? ' · fronteras observadas' : ' · método de fronteras sin detalle'} · ${date((total.cobertura || {}).inicio_utc)} — ${date((total.cobertura || {}).fin_utc)}`);
        set('diagnosticoCobertura', span(total,total.valor));
        const selected = total.cobertura || {};
        const coverageValid = total.valor != null && validTime(selected.inicio_utc) && validTime(selected.fin_utc) && Number.isFinite(start) && Number.isFinite(end) && end > start && selected.inicio_utc >= start && selected.fin_utc <= end && selected.fin_utc > selected.inicio_utc;
        const progress = $('diagnosticoProgreso'); progress.hidden = !coverageValid;
        if (coverageValid) { progress.value = 100 * (selected.fin_utc-selected.inicio_utc)/(end-start); if (selected.inicio_utc > start || selected.fin_utc < end) alerts.push('Hay tiempo fuera del tramo común seleccionado; puede contener otras lecturas válidas.'); }
        const excluded = Array.isArray(total.intervalos_no_incluidos) ? total.intervalos_no_incluidos.map(s => `${date(s.inicio_utc)} — ${date(s.fin_utc)}`).join('; ') || 'ninguno informado' : 'no disponibles';
        set('diagnosticoIntervalos', intervalLines.join('\n') + `\nZonas fuera del tramo común: ${excluded}. El tiempo excluido puede contener otras lecturas válidas.`);
        set('diagnosticoContadores', counterLines.join('\n') || 'No hay metadatos de contadores.');
        alerts.push('Escala de potencia pendiente de validación metrológica.');
        set('diagnosticoHallazgos', alerts.join('\n'));
    }
    const reportsTitle = document.createElement('div'); reportsTitle.innerHTML = '<span class="vista-eyebrow">DATOS Y DESCARGAS</span><h2>Reportes y exportaciones</h2><p>Las descargas solares usan el último período consultado y la tarifa seleccionada.</p>';
    const exportsPanel = document.createElement('div');
    exportsPanel.innerHTML = '<h3>Exportaciones del período</h3><p>CSV y Excel: máximo 1 día. Una exportación a la vez. Valoración de referencia, no contractual.</p><p id="exportacionEstado" role="status"></p><div class="solar-filter"><button type="button" id="descargarEnergiaCsv" disabled>CSV energético</button><button type="button" id="descargarEnergiaExcel" disabled>Excel energético</button><button type="button" id="descargarEconomicoCsv" disabled>CSV económico</button><button type="button" id="descargarEconomicoExcel" disabled>Excel económico</button></div>';
    const reportSummary = document.createElement('div');
    reportSummary.className = 'resumen-kpis';
    reportSummary.innerHTML = '<article><span>Per\u00edodo consultado</span><strong data-copy="solarPeriodo">Sin consulta</strong><small>Hora Colombia</small></article><article><span>ME337-1 \u00b7 generaci\u00f3n EPImp</span><strong data-copy="solarE29">Sin datos</strong><small data-copy="solarEQ29"></small></article><article><span>ME337-2 \u00b7 generaci\u00f3n EPImp</span><strong data-copy="solarE30">Sin datos</strong><small data-copy="solarEQ30"></small></article><article><span>Generaci\u00f3n total EPImp</span><strong data-copy="solarET">Sin datos</strong><small data-copy="solarEQT"></small></article><article><span>Energ\u00eda inversa EPExp</span><strong id="reporteInversa">Sin datos</strong><small>No equivale a generaci\u00f3n fotovoltaica</small></article><article><span>Potencia total vigente</span><strong data-copy="solarPT">Sin datos</strong><small data-copy="solarPQT"></small></article><article><span>Valor econ\u00f3mico de referencia</span><strong data-copy="solarVT">Sin datos</strong><small data-copy="solarTarifaEstado"></small></article>';
    const reportWarning = document.createElement('p');
    reportWarning.className = 'solar-note';
    reportWarning.textContent = 'Mediciones en verificaci\u00f3n. La valoraci\u00f3n es una referencia, no un ahorro contractual.';
    panes[4].append(reportsTitle, reportWarning, reportSummary, exportsPanel);
    const exportButtons = ['descargarEnergiaCsv','descargarEnergiaExcel','descargarEconomicoCsv','descargarEconomicoExcel'];
    function syncExports() { exportButtons.forEach(id => { $(id).disabled = $('solarCsv').disabled; }); }
    new MutationObserver(syncExports).observe($('solarCsv'), {attributes:true,attributeFilter:['disabled']});
    for (const [id, format] of [['descargarEnergiaCsv','csv'],['descargarEnergiaExcel','xlsx']]) {
        $(id).addEventListener('click', () => {
            if (typeof rangoSolarConsultado !== 'undefined' && rangoSolarConsultado && !$('solarCsv').disabled) {
                window.descargarSolar(format, false);
            }
        });
    }
    $('descargarEconomicoCsv').addEventListener('click', () => $('solarCsv').click());
    $('descargarEconomicoExcel').addEventListener('click', () => $('solarExcel').click());
    syncExports();
    const move = (selector, pane) => { const node = container.querySelector(selector); if (node) pane.append(node); };
    // Mantener el gráfico genérico para el selector de reportes, fuera del detalle solar.
    const legacyCards = container.querySelector('.cards');
    if (legacyCards) legacyCards.hidden = true;
    // Los controles históricos no describen las dos ramas solares.
    container.querySelectorAll('.panel-graficas, .chart-box.mt, :scope > .panel-reportes, :scope > .tabla-box.mt').forEach(node => { node.hidden = true; });
    const shortcuts = container.querySelector(':scope > .panel-graficas');
    if (shortcuts) {
        shortcuts.hidden = false;
        const buttons = shortcuts.querySelector('.chart-selector');
        buttons.innerHTML = '';
        for (const [tipo, label] of [['corrientes','Corrientes por fase'],['voltajes','Voltajes L-N'],['potencia','Potencia activa'],['factor','Factor de potencia']]) {
            const button = document.createElement('button');
            button.type = 'button'; button.textContent = label;
            button.addEventListener('click', () => mostrarGraficaRapida(tipo));
            buttons.appendChild(button);
        }
        const status = document.createElement('p'); status.id = 'estadoGraficaRapida'; status.setAttribute('role','status');
        status.textContent = 'Seleccione un acceso rápido o una variable individual.';
        shortcuts.appendChild(status); panes[4].append(shortcuts);
    }
    for (const selector of [':scope > .panel-reportes', ':scope > .chart-box.mt']) {
        const node = container.querySelector(selector);
        if (node) {
            node.hidden = false;
            if (selector.includes('panel-reportes')) {
                const note = document.createElement('p');
                note.textContent = 'El Excel de variables usa el reporte histórico y admite hasta un día por descarga. Sus indicadores económicos son provisionales y no certifican ahorro.';
                node.prepend(note);
                const filter = document.createElement('input'); filter.type = 'search'; filter.id = 'buscarVariableGrafica';
                filter.placeholder = 'Buscar por dispositivo, variable o unidad'; filter.setAttribute('aria-label','Buscar variable para graficar');
                const select = node.querySelector('#selectVariable');
                if (select) { select.before(filter); filter.addEventListener('input', () => cargarSelectorVariables()); }
            }
            panes[4].append(node);
        }
    }
    if (initial === 4 && typeof window.cargarCatalogoVariables === 'function') window.cargarCatalogoVariables();
    move('.estado-gateway-box', $('diagnosticoGateway'));
    const gatewayBox = $('diagnosticoGateway').querySelector('.estado-gateway-box');
    if (gatewayBox) {
        gatewayBox.querySelector('h2').textContent = 'Gateway · registros históricos';
        const note = document.createElement('details');
        note.innerHTML = '<summary>Procedencia y limitaciones</summary><p>Identidad según configuración y catálogo histórico; equipo físico sin acreditar. Estado y última medición corresponden a toda la base. CPU, RAM, IP y Connected Meter son históricos sin fecha individual. Connected Meter no determina la comunicación de los ME337. Servicio, almacenamiento y módem: estado no disponible.</p>';
        gatewayBox.insertBefore(note, gatewayBox.querySelector('.estado-grid'));
    }
    const groupTitle = document.createElement('div');
    groupTitle.innerHTML = '<span class="vista-eyebrow">MONITOREO J1939</span><h2>Grupos electrógenos</h2>';
    panes[5].append(groupTitle);
    if (container.querySelector('#j1939Section')) {
        move('#j1939Section', panes[5]);
    } else {
        const message = document.createElement('p');
        message.textContent = document.querySelector('.demo-banner')
            ? 'Cargando demostración J1939 independiente. No se consultan datos reales.'
            : 'El servicio J1939 no está habilitado. No hay datos de grupo disponibles.';
        panes[5].append(message);
        if (initial === 5 && document.querySelector('.demo-banner')) {
            fetch('/api/demo/j1939').then(response => { if (!response.ok) throw new Error('demo unavailable'); return response.json(); }).then(data => {
                if (data.mode !== 'SYNTHETIC_08C16') throw new Error('invalid demo');
                message.textContent = 'DEMOSTRACIÓN J1939 — DATOS SIMULADOS. Valores y umbrales no representan el equipo real.';
                const summary = document.createElement('p');
                summary.textContent = `Muestras RPM: ${data.samples.length} · Eventos: ${data.events.length} · Sesiones: ${data.sessions.length}`;
                const note = document.createElement('p'); note.textContent = 'Reproducción histórica sintética; batería, tensiones, frecuencia y alarma son valores de ejemplo sin PGN validado.';
                const chooser = document.createElement('label'); chooser.textContent = 'Instante simulado ';
                const select = document.createElement('select'); select.setAttribute('aria-label', 'Instante simulado');
                data.samples.forEach((sample, index) => { const option = document.createElement('option'); option.value = index; option.textContent = `${new Date(sample.timestamp_utc).toLocaleTimeString('es-CO', {timeZone:'America/Bogota'})} · ${sample.rpm} rpm`; select.append(option); });
                chooser.append(select);
                const indicators = document.createElement('div'); indicators.className = 'resumen-kpis';
                const names = ['RPM','Estado simulado','Batería simulada','Frecuencia simulada','L1–L2','L2–L3','L3–L1','L1–N','L2–N','L3–N','Sobrevelocidad simulada','Comunicación'];
                const values = names.map(name => { const card = document.createElement('article'); const label = document.createElement('span'); label.textContent = name; const value = document.createElement('strong'); card.append(label,value); indicators.append(card); return value; });
                function showSample() {
                    const sample = data.samples[Number(select.value)], electric = data.electrical[Number(select.value)];
                    if (!sample) return;
                    const show = x => x == null ? 'Sin datos' : x;
                    const readings = [sample.rpm + ' rpm', sample.rpm >= 600 ? 'Funcionando' : sample.rpm === 0 ? 'Detenido' : 'Transición', electric ? electric.battery_v + ' V' : null, electric ? electric.frequency_hz + ' Hz' : null, ...['ll12','ll23','ll31','ln1','ln2','ln3'].map(k => electric ? electric[k] + ' V' : null), electric?.overspeed, 'Muestra histórica'];
                    values.forEach((node,index) => { node.textContent = show(readings[index]); });
                }
                select.addEventListener('change', showSample);
                select.value = String(Math.min(8, data.samples.length - 1)); showSample();
                const plot = document.createElement('div'); plot.className = 'solar-plot';
                const canvas = document.createElement('canvas'); canvas.setAttribute('aria-label', 'RPM simuladas'); plot.append(canvas);
                const table = document.createElement('div'); table.className = 'tabla-box';
                const heading = document.createElement('h3'); heading.textContent = 'Eventos y sesiones simulados'; table.append(heading);
                const totals = document.createElement('p');
                const validDurations = data.sessions.filter(s => s.quality === 'CONFIRMED' && Number.isFinite(s.duration_seconds));
                const seconds = validDurations.reduce((sum, s) => sum + s.duration_seconds, 0);
                totals.textContent = `Arranques confirmados en esta muestra: ${data.events.filter(e => e.event_type === 'START').length} · Duración de sesiones completas: ${seconds} s (${validDurations.length} sesiones); no equivale al horómetro.`;
                table.append(totals);
                for (const event of data.events) {
                    const line = document.createElement('p');
                    line.textContent = `${new Date(event.timestamp_utc).toLocaleString('es-CO', {timeZone:'America/Bogota'})} · ${event.event_type} · ${event.rpm == null ? 'sin RPM' : event.rpm + ' rpm'} · ${event.evidence_quality}`;
                    table.append(line);
                }
                for (const session of data.sessions) {
                    const line = document.createElement('p');
                    line.textContent = `Sesión ${session.status} · duración ${session.duration_seconds == null ? 'indeterminada' : session.duration_seconds + ' s'} · ${session.quality}`;
                    table.append(line);
                }
                const batteryPlot = document.createElement('div'); batteryPlot.className = 'solar-plot';
                const batteryCanvas = document.createElement('canvas'); batteryCanvas.setAttribute('aria-label', 'Batería simulada'); batteryPlot.append(batteryCanvas);
                panes[5].append(summary, note, chooser, indicators, plot, batteryPlot, table);
                if (window.Chart) new Chart(canvas, {type:'line', data:{labels:data.samples.map(x => new Date(x.timestamp_utc).toLocaleTimeString('es-CO', {timeZone:'America/Bogota'})), datasets:[{label:'RPM simuladas',data:data.samples.map(x => x.rpm),borderColor:'#167eaa'}]},options:{responsive:true,maintainAspectRatio:false}});
                if (window.Chart && data.electrical.length) new Chart(batteryCanvas, {type:'line', data:{labels:data.electrical.map(x => new Date(x.timestamp_utc).toLocaleTimeString('es-CO', {timeZone:'America/Bogota'})), datasets:[{label:'Batería simulada (V)',data:data.electrical.map(x => x.battery_v),borderColor:'#ee9b24'}]},options:{responsive:true,maintainAspectRatio:false}});
            }).catch(() => { message.textContent = 'Demostración J1939 no disponible: configure una base sintética marcada.'; });
        }
    }
    const maintenance = document.createElement('section');
    maintenance.id = 'maintenanceHistory';
    panes[5].append(maintenance);

    let economicChart = null;
    function sync() {
        renderDiagnostic();
        document.querySelectorAll('[data-copy]').forEach(node => { const source = $(node.dataset.copy); if (source) node.textContent = source.textContent || 'Sin datos'; });
        const source = window.Chart && Chart.getChart('solarPie');
        const text = $('participacionEconomicaTexto');
        const input = $('solarTarifa');
        const rate = input && input.value.trim().replace(/\./g, '').replace(',', '.');
        const usableRate = input && window.solarEconomico && window.solarEconomico.valid() && Number(rate) > 0 && ['solarV29','solarV30','solarVT'].every(id => $(id).textContent.startsWith('COP '));
        if (economicChart) { economicChart.destroy(); economicChart = null; }
        if (!source || !usableRate) { text.textContent = 'Participación no disponible: cobertura insuficiente, tarifa cero o valor fuera de rango.'; economicShare.querySelector('p').textContent = text.textContent; return; }
        text.textContent = `ME337-1: ${$('solarV29').textContent}; ME337-2: ${$('solarV30').textContent}. ${$('solarParticipation').textContent}`;
        economicShare.querySelector('p').textContent = text.textContent;
        economicChart = new Chart($('participacionEconomica'), {type:'doughnut',data:{labels:source.data.labels.slice(),datasets:[{data:source.data.datasets[0].data.slice(),backgroundColor:['#167eaa','#ee9b24']}]},options:{responsive:true,maintainAspectRatio:false,animation:false,plugins:{tooltip:{callbacks:{label:context => context.label + ': ' + $(context.dataIndex === 0 ? 'solarV29' : 'solarV30').textContent}}}}});
    }
    function activate(index) {
        panes.forEach((pane, i) => { pane.hidden = i !== index; nav.children[i].setAttribute('aria-pressed', String(i === index)); });
        requestAnimationFrame(() => { if (window.Chart) panes[index].querySelectorAll('canvas').forEach(canvas => { const chart = Chart.getChart(canvas); if (chart) chart.resize(); }); });
    }
    const observer = new MutationObserver(sync);
    ['solarET','solarEQT','solarVT','solarPT','solarPQT','solarP29','solarPQ29','solarE29','solarEQ29','solarV29','solarP30','solarPQ30','solarE30','solarEQ30','solarV30','solarTarifaEstado','solarParticipation','solarEstado','solarPeriodo'].forEach(id => { const node=$(id); if (node) observer.observe(node,{childList:true,characterData:true,subtree:true}); });
    sync();
    try {
        const saved = sessionStorage.getItem('samee08c14range');
        const demo = document.querySelector('.demo-banner');
        let range = saved ? JSON.parse(saved) : null;
        if (saved) sessionStorage.removeItem('samee08c14range');
        if (!range && demo && demo.dataset.start && demo.dataset.end) {
            const local = ts => {
                const parts = new Intl.DateTimeFormat('en-CA', {timeZone:'America/Bogota',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).formatToParts(new Date(Number(ts)*1000));
                const x = Object.fromEntries(parts.map(p => [p.type,p.value]));
                return `${x.year}-${x.month}-${x.day}T${x.hour}:${x.minute}`;
            };
            range = [local(demo.dataset.start),local(demo.dataset.end)];
        }
        if (Array.isArray(range) && range.length === 2) { $('fechaInicioReporte').value = range[0]; $('fechaFinReporte').value = range[1]; $('solarFiltro').requestSubmit(); }
    } catch (_) { /* rango anterior no disponible */ }
})();
