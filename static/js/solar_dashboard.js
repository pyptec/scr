/* Vista solar: todos los componentes y exportaciones usan el último rango consultado. */
(() => {
    const $ = id => document.getElementById(id);
    if (!$('solarFiltro')) return;
    const charts = {};
    let requestId = 0;
    let range = null;
    let powerSummaryCache = null;
    const fmt = value => value === null || value === undefined ? 'Sin datos' : Number(value).toLocaleString('es-CO', {maximumFractionDigits: 3});
    const quality = value => ({completo:'Ambas ramas disponibles',valido:'Datos registrados',estimado:'Frontera interpolada',observada:'Observada',estimada:'Con interpolación',valido_provisional:'Dato registrado; escala pendiente de validación',discontinuidad_metrologica_incierta:'Incertidumbre metrológica',provisional_discontinuidad_metrologica:'Incertidumbre metrológica',parcial:'Parcial',insuficiente:'Información insuficiente',sin_datos:'Sin datos',no_disponible:'No disponible',ausente_o_desactualizada:'Ausente o desactualizada',duplicado_conflictivo_o_invalido:'Lecturas conflictivas o inválidas',contador_decreciente:'Contador decreciente',contador_invalido:'Contador inválido',salto_anomalo:'Salto anómalo',laguna:'Laguna de datos',cobertura_desalineada:'Coberturas sin coincidencia',desalineado:'Lecturas desalineadas',sin_configuracion:'Sin configuración',no_configurado:'sin configurar',configurado:'configurado'})[value] || 'Estado no disponible';
    const validTime = ts => typeof ts === 'number' && Number.isFinite(ts) && ts > 0 && Number.isFinite(new Date(ts * 1000).getTime());
    const date = ts => validTime(ts) ? new Date(ts * 1000).toLocaleString('es-CO', {timeZone:'America/Bogota', year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}) : 'Sin fecha';
    const localInput = ms => {
        const parts = new Intl.DateTimeFormat('en-CA', {timeZone:'America/Bogota',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).formatToParts(new Date(ms));
        const p = Object.fromEntries(parts.map(x => [x.type, x.value]));
        return `${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}`;
    };
    function parseLocal(value) {
        if (!/^\d{4}-\d\d-\d\dT\d\d:\d\d$/.test(value)) return null;
        const ms = Date.parse(`${value}:00-05:00`);
        if (!Number.isFinite(ms) || localInput(ms) !== value) return null;
        return ms / 1000;
    }
    function clearCharts() {
        Object.values(charts).forEach(chart => chart.destroy());
        Object.keys(charts).forEach(key => delete charts[key]);
    }
    function reset(message) {
        window.solarDatosConsultados = null;
        powerSummaryCache = null;
        clearCharts();
        if (window.solarEconomico) window.solarEconomico.clear();
        ['solarP29','solarP30','solarPT','solarE29','solarE30','solarET'].forEach(id => $(id).textContent = '--');
        if ($('resumenPotenciaTotal')) $('resumenPotenciaTotal').textContent = 'Sin datos';
        if ($('resumenPotenciaDetalle')) $('resumenPotenciaDetalle').textContent = message;
        ['solarPQ29','solarPQ30','solarPQT','solarEQ29','solarEQ30','solarEQT'].forEach(id => $(id).textContent = '');
        $('solarParticipation').textContent = 'Sin datos comparables.';
        if ($('reporteInversa')) $('reporteInversa').textContent = 'Sin datos';
        ['detalleMax','detalleMedia','detalleEspecifica','detalleUltima1','detalleUltima2'].forEach(id => { if ($(id)) $(id).textContent = 'Sin datos'; });
        $('solarEstado').textContent = message;
        $('solarCsv').disabled = $('solarExcel').disabled = true;
    }
    window.limpiarConsultaSolar = () => { requestId++; range = null; reset('Seleccione un período y pulse Consultar.'); };
    let powerRefreshBusy = false;
    async function refreshSummaryPower() {
        if (!range || document.hidden || !$('resumenPotenciaTotal')) return;
        if (powerSummaryCache) {
            const cached = powerSummaryCache;
            const elapsed = Math.max(0, Math.floor((Date.now() - cached.savedAt)/1000));
            resumenPotencia({...cached.data, potencia_referencia_utc:cached.data.potencia_referencia_utc + elapsed}, cached.ids, cached.meters, false);
        }
        if (powerRefreshBusy) return;
        const snapshot = range, id = requestId, now = Math.floor(Date.now()/1000);
        // Never extend the selected interval; bound background work to its last 40 minutes.
        if (now - snapshot.fin > 1200 || snapshot.inicio > now) return;
        const end = Math.min(snapshot.fin, now + 1);
        const start = Math.max(snapshot.inicio, end - 2400);
        if (start >= end) return;
        powerRefreshBusy = true;
        try {
            const response = await fetch(`/api/solar/consolidado?inicio=${start}&fin=${end}&visual=1`);
            if (!response.ok) return;
            const data = await response.json();
            if (id !== requestId || range !== snapshot || !data || !data.dispositivos || !data.potencia_total_kw) return;
            const ids = Array.isArray(data.ramas) ? data.ramas.map(x => String(x.device_id)) : Object.keys(data.dispositivos);
            resumenPotencia(data, ids, data.dispositivos);
        } catch (_) { /* Se conserva el resultado explícitamente consultado. */ }
        finally { powerRefreshBusy = false; }
    }
    setInterval(refreshSummaryPower, 30000);
    function seriesWithGaps(rows, maxGap, explicitGaps=false) {
        const out = [];
        rows.forEach((p, n) => {
            if (!explicitGaps && n && p.timestamp_utc - rows[n-1].timestamp_utc > maxGap) out.push({x:rows[n-1].timestamp_utc + 1, y:null});
            out.push({x:p.timestamp_utc, y:p.valor});
        });
        return out;
    }
    // Agrupar para dibujar conserva extremos, picos, valles y todos los cortes null.
    function reduce(points, target=1800) {
        if (points.length <= target) return points;
        const step = Math.ceil(points.length / (target / 4));
        const selected = new Set([0, points.length - 1]);
        for (let begin=0; begin<points.length; begin+=step) {
            const end=Math.min(begin+step,points.length);
            let min=null,max=null;
            selected.add(begin); selected.add(end-1);
            for (let i=begin; i<end; i++) {
                if (points[i].y == null) { selected.add(i); continue; }
                if (min===null || points[i].y < points[min].y) min=i;
                if (max===null || points[i].y > points[max].y) max=i;
            }
            if (min!==null) selected.add(min);
            if (max!==null) selected.add(max);
        }
        return [...selected].sort((a,b)=>a-b).map(i=>points[i]);
    }
    function line(canvas, datasets, label) {
        const start = performance.now();
        const hasPoints = datasets.some(set => set.data.some(p => validTime(p.x) && typeof p.y === 'number' && Number.isFinite(p.y)));
        charts[canvas] = new Chart($(canvas), {type:'line', data:{datasets}, options:{responsive:true,maintainAspectRatio:false,animation:false,parsing:false,spanGaps:false,scales:{x:{type:'linear',display:hasPoints,ticks:{callback:value=>date(value),maxTicksLimit:6}},y:{display:hasPoints,title:{display:true,text:label}}},plugins:{title:{display:!hasPoints,text:'Sin datos de energía o potencia para el intervalo'},tooltip:{callbacks:{title:items=>items.length ? date(items[0].parsed.x) : ''}}}}});
        return performance.now()-start;
    }
    const colors = ['#167eaa','#ee9b24','#133f61'];
    function resumenPotencia(data, ids, meters, remember=true) {
        const valueNode = $('resumenPotenciaTotal'), detailNode = $('resumenPotenciaDetalle');
        if (!valueNode || !detailNode) return;
        if (remember && validTime(data.potencia_referencia_utc)) powerSummaryCache = {data, ids, meters, savedAt:Date.now()};
        const pair = data.ultima_potencia_comparable, now = data.potencia_referencia_utc;
        const policy = data.politica || {}, rows = pair && pair.ramas;
        const samples = ids.map(id => rows && rows[id]);
        const valid = ids.length === 2 && validTime(now) && Number.isFinite(policy.max_skew_s) && policy.max_skew_s >= 0 &&
            pair && Number.isFinite(pair.valor) && validTime(pair.timestamp_utc) &&
            samples.every(p => p && Number.isFinite(p.valor) && validTime(p.timestamp_utc) && p.timestamp_utc <= now && p.timestamp_utc >= range.inicio && p.timestamp_utc < range.fin) &&
            Math.abs(samples[0].timestamp_utc - samples[1].timestamp_utc) <= policy.max_skew_s &&
            pair.timestamp_utc === Math.max(...samples.map(p => p.timestamp_utc));
        if (!valid) {
            valueNode.textContent = 'Sin consolidado comparable';
            detailNode.textContent = 'Falta una rama o no hay lecturas con tiempos compatibles en el período.';
            return;
        }
        const current = data.potencia_total_kw.quality === 'completo' && Number.isFinite(policy.max_age_s) &&
            samples.every((p,i) => now - p.timestamp_utc <= policy.max_age_s && meters[ids[i]] && meters[ids[i]].potencia_timestamp_utc === p.timestamp_utc && Number.isFinite(meters[ids[i]].potencia_kw));
        valueNode.textContent = current ? `${fmt(pair.valor)} kW` : `Última potencia registrada: ${fmt(pair.valor)} kW`;
        detailNode.textContent = `${current ? 'Lectura actual' : 'Lectura histórica del período; no es actual'} · ${date(pair.timestamp_utc)} · ME337-1: ${date(samples[0].timestamp_utc)} · ME337-2: ${date(samples[1].timestamp_utc)}`;
    }
    function draw(data) {
        clearCharts();
        const meters = data.dispositivos;
        const ids = data.ramas ? data.ramas.map(x => String(x.device_id)) : Object.keys(meters);
        for (const [index, id] of ids.entries()) {
            const slot = ['29', '30'][index];
            const meter=meters[id], energy=meter.generacion_periodo || meter.exportacion_periodo;
            $(`solarP${slot}`).textContent = meter.potencia_kw == null ? 'Sin lectura vigente' : `${fmt(meter.potencia_kw)} kW`;
            $(`solarPQ${slot}`).textContent = `${quality(meter.potencia_quality)} · ${meter.potencia_timestamp_utc == null ? 'sin lectura' : date(meter.potencia_timestamp_utc)}`;
            $(`solarE${slot}`).textContent = `${fmt(energy.kwh)}${energy.kwh == null ? '' : ' kWh'}`;
            $(`solarEQ${slot}`).textContent = `${quality(energy.quality)}${energy.metodo === 'interpolacion_lineal' && energy.quality !== 'estimado' ? ' · frontera interpolada' : ''} · tramo energético ${energy.kwh == null ? 'no disponible' : `${date(energy.cobertura.inicio_utc)} — ${date(energy.cobertura.fin_utc)}`}${energy.motivo_parcial === 'laguna_interna_tramo_continuo_seleccionado' ? ' · otras zonas excluidas' : ''}`;
            const historical = (meter.potencia_serie_kw || []).filter(p => p.valor != null).at(-1);
            const historicalNode = $(`detalleUltima${index+1}`);
            if (historicalNode) historicalNode.textContent = historical ? `${fmt(historical.valor)} kW · ${date(historical.timestamp_utc)}` : 'Sin datos';
        }
        $('solarPT').textContent = data.potencia_total_kw.valor == null ? 'Sin lectura vigente' : `${fmt(data.potencia_total_kw.valor)} kW`;
        const powerTimes = ids.filter(id => meters[id].potencia_kw != null && meters[id].potencia_timestamp_utc != null).map(id => `${id === ids[0] ? 'ME337-1' : 'ME337-2'}: ${date(meters[id].potencia_timestamp_utc)}`);
        $('solarPQT').textContent = `${quality(data.potencia_total_kw.quality)}${powerTimes.length ? ' · Lecturas ' + powerTimes.join(' · ') : ' · Sin lectura vigente'}`;
        resumenPotencia(data, ids, meters);
        $('solarET').textContent = `${fmt((data.generacion_total_kwh || data.exportacion_total_kwh).valor)}${(data.generacion_total_kwh || data.exportacion_total_kwh).valor == null ? '' : ' kWh'}`;
        const reverse = data.exportacion_total_kwh || {};
        if ($('reporteInversa')) $('reporteInversa').textContent = reverse.valor == null ? 'Sin datos' : `${fmt(reverse.valor)} kWh \u00b7 ${quality(reverse.quality)}`;
        const totalCoverage = data.generacion_total_kwh && data.generacion_total_kwh.cobertura;
        const commonMethods = Object.values(data.generacion_comun_por_rama || {});
        $('solarEQT').textContent = `Calidad: ${quality((data.generacion_total_kwh || data.exportacion_total_kwh).quality)}${commonMethods.some(x => x && x.metodo === 'interpolacion_lineal') ? ' · frontera interpolada' : ''} · Tramo energético común: ${totalCoverage ? `${date(totalCoverage.inicio_utc)} — ${date(totalCoverage.fin_utc)}` : 'no disponible'}${(data.generacion_total_kwh || {}).motivo_parcial ? ' · tramo común continuo; otras zonas excluidas' : ''} · Participación: ${quality(data.participacion_generacion_quality || data.participacion_quality)}`;
        const stats = data.potencia_periodo || {};
        if ($('detalleMax')) $('detalleMax').textContent = stats.maximo_kw == null ? 'Sin datos' : `${fmt(stats.maximo_kw)} kW`;
        if ($('detalleMedia')) $('detalleMedia').textContent = stats.media_muestras_kw == null ? 'Sin datos' : `${fmt(stats.media_muestras_kw)} kW (${stats.muestras_comparables} muestras)`;
        const generation = data.generacion_total_kwh && data.generacion_total_kwh.valor;
        const alkostoBranches = data.gateway_id === 17 && ids.length === 2 && ids.includes('60') && ids.includes('61');
        if ($('detalleEspecifica')) $('detalleEspecifica').textContent = generation == null || !alkostoBranches ? 'Sin datos' : `${fmt(generation / 268.515)} kWh/kWp`;
        const powerRows=[meters[ids[0]].potencia_serie_kw, meters[ids[1]].potencia_serie_kw, data.potencia_total_serie_kw];
        const power=powerRows.map((rows,i)=>({label:['ME337-1','ME337-2','Total'][i],data:(data.visualizacion ? seriesWithGaps(rows,data.politica.max_gap_s,true) : reduce(seriesWithGaps(rows,data.politica.max_gap_s))),borderColor:colors[i],pointRadius:i === 2 ? 3 : 0,borderWidth:2,spanGaps:false}));
        let duration=line('solarPower',power,'kW');
        if ($('solarPowerDetail')) duration+=line('solarPowerDetail',power,'kW');
        const energy=(data.generacion_serie_kwh || data.exportacion_serie_kwh);
        const energySets=[...ids,'total'].map((id,i)=>({label:['ME337-1','ME337-2','Total'][i],data:reduce(energy.filter(p=>validTime(p.timestamp_utc)).sort((a,b)=>a.timestamp_utc-b.timestamp_utc).map(p=>({x:p.timestamp_utc,y:id==='total'?p.total_kwh:p.dispositivos_kwh[id]}))),borderColor:colors[i],pointRadius:0,borderWidth:2,spanGaps:false}));
        duration+=line('solarEnergy',energySets,'kWh');
        const shares=(data.participacion_generacion_porcentaje || data.participacion_porcentaje);
        const shareQuality = quality(data.participacion_generacion_quality || data.participacion_quality);
        const common = data.generacion_comun_por_rama || {};
        if (shares[ids[0]] !== null && shares[ids[1]] !== null) {
            $('solarParticipation').textContent = `Cobertura común · ME337-1: ${fmt((common[ids[0]] || meters[ids[0]].generacion_periodo || meters[ids[0]].exportacion_periodo).kwh)} kWh (${fmt(shares[ids[0]])} %) · ME337-2: ${fmt((common[ids[1]] || meters[ids[1]].generacion_periodo || meters[ids[1]].exportacion_periodo).kwh)} kWh (${fmt(shares[ids[1]])} %) · ${shareQuality}`;
            charts.solarPie = new Chart($('solarPie'), {type:'doughnut',data:{labels:['ME337-1','ME337-2'],datasets:[{data:[shares[ids[0]],shares[ids[1]]],backgroundColor:colors.slice(0,2)}]},options:{responsive:true,maintainAspectRatio:false,animation:false}});
        } else $('solarParticipation').textContent = 'Participación no disponible: cobertura insuficiente o total cero.';
        return duration;
    }
    $('solarFiltro').addEventListener('submit', async event => {
        event.preventDefault();
        const start=parseLocal($('fechaInicioReporte').value), end=parseLocal($('fechaFinReporte').value);
        if (start === null || end === null || start >= end || end-start > 366*86400) { reset('Seleccione un rango válido de hasta 366 días.'); return; }
        const id=++requestId; range=null; reset('Consultando…');
        try {
            if (window.solarEconomico && !window.solarEconomico.valid()) { $("solarEstado").textContent="Tarifa inválida."; return; }
            const extra = window.solarEconomico ? window.solarEconomico.query() : "";
            const response=await fetch(`/api/solar/consolidado?inicio=${start}&fin=${end}&visual=1${extra}`);
            if (!response.ok) throw new Error('No se pudo consultar el período.');
            const data=await response.json();
            if (id !== requestId) return;
            if (!data || typeof data !== 'object' || !data.dispositivos || typeof data.dispositivos !== 'object' || !data.potencia_total_kw || !(data.generacion_total_kwh || data.exportacion_total_kwh) || !(data.participacion_generacion_porcentaje || data.participacion_porcentaje) || !data.politica) throw new Error('Respuesta solar incompleta.');
            range={inicio:start,fin:end}; rangoSolarConsultado=range;
            window.solarDatosConsultados = data;
            $('solarPeriodo').textContent = `${date(start)} — ${date(end)} · Colombia · fin exclusivo`;
            const drawStarted=performance.now();
            const ms=draw(data);
            if (window.solarEconomico) window.solarEconomico.setData(data);
            $('solarEstado').dataset.renderMs = String(Math.round(ms));
            $('solarEstado').dataset.processMs = String(Math.round(Math.max(0, performance.now()-drawStarted-ms)));
            $('solarEstado').textContent = `Consulta cargada · participación ${quality(data.participacion_generacion_quality || data.participacion_quality)} · escala de potencia pendiente de validación`;
            $('solarCsv').disabled = $('solarExcel').disabled = Boolean(window.solarEconomico && !window.solarEconomico.valid());
            if (typeof actualizarTodo === 'function') actualizarTodo();
        } catch (error) { if (id===requestId) reset(error instanceof TypeError ? 'Respuesta solar incompleta.' : (error.message || 'No se pudo consultar el período.')); }
    });
    ['fechaInicioReporte','fechaFinReporte'].forEach(id=>$(id).addEventListener('input',()=>{requestId++; range=null; rangoSolarConsultado=null; reset('Fechas editadas: pulse Consultar.');}));
    window.descargarSolar = async (format, economic=true) => {
        if (!range || (window.solarEconomico && !window.solarEconomico.valid())) return;
        const status = $('exportacionEstado') || $('solarEstado');
        status.textContent = 'Generando exportación…';
        try {
            const extra = economic && window.solarEconomico ? window.solarEconomico.exportQuery() : '';
            const response = await fetch(`/api/solar/exportar?inicio=${range.inicio}&fin=${range.fin}&formato=${format}${extra}`);
            if (!response.ok) {
                const data = await response.json().catch(() => ({}));
                throw new Error(data.error || 'No se pudo generar la exportación.');
            }
            const blob = await response.blob();
            const url = URL.createObjectURL(blob);
            const link = document.createElement('a'); link.href = url;
            link.download = `solar_${economic ? 'economico' : 'energetico'}_${range.inicio}_${range.fin}.${format}`;
            document.body.append(link); link.click(); link.remove();
            setTimeout(() => URL.revokeObjectURL(url), 1000);
            status.textContent = 'Exportación lista.';
        } catch (error) { status.textContent = error.message || 'No se pudo generar la exportación.'; }
    };
    for (const [id,format] of [['solarCsv','csv'],['solarExcel','xlsx']]) $(id).addEventListener('click',()=>window.descargarSolar(format));
    const now=Date.now(); $('fechaInicioReporte').value=localInput(now-3600000); $('fechaFinReporte').value=localInput(now);
})();
