/* Vista solar: todos los componentes y exportaciones usan el último rango consultado. */
(() => {
    const $ = id => document.getElementById(id);
    if (!$('solarFiltro')) return;
    const charts = {};
    let requestId = 0;
    let range = null;
    const fmt = value => value === null || value === undefined ? 'Sin datos' : Number(value).toLocaleString('es-CO', {maximumFractionDigits: 3});
    const quality = value => ({completo:'Completa',valido:'Válida',estimado:'Estimada',observada:'Observada',estimada:'Estimada',valido_provisional:'Lectura provisional',discontinuidad_metrologica_incierta:'Provisional: incertidumbre metrológica',provisional_discontinuidad_metrologica:'Provisional por incertidumbre metrológica',parcial:'Parcial',insuficiente:'Información insuficiente',sin_datos:'Sin datos',no_disponible:'No disponible',ausente_o_desactualizada:'Ausente o desactualizada',duplicado_conflictivo_o_invalido:'Lecturas conflictivas o inválidas',contador_decreciente:'Contador decreciente',contador_invalido:'Contador inválido',salto_anomalo:'Salto anómalo',laguna:'Laguna de datos',cobertura_desalineada:'Coberturas sin coincidencia',desalineado:'Lecturas desalineadas',sin_configuracion:'Sin configuración',no_configurado:'sin configurar',configurado:'configurado'})[value] || 'Estado no disponible';
    const date = ts => new Date(ts * 1000).toLocaleString('es-CO', {timeZone:'America/Bogota', year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false});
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
        clearCharts();
        if (window.solarEconomico) window.solarEconomico.clear();
        ['solarP29','solarP30','solarPT','solarE29','solarE30','solarET'].forEach(id => $(id).textContent = '--');
        ['solarPQ29','solarPQ30','solarPQT','solarEQ29','solarEQ30','solarEQT'].forEach(id => $(id).textContent = '');
        $('solarParticipation').textContent = 'Sin datos comparables.';
        $('solarEstado').textContent = message;
        $('solarCsv').disabled = $('solarExcel').disabled = true;
    }
    window.limpiarConsultaSolar = () => { requestId++; range = null; reset('Seleccione un período y pulse Consultar.'); };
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
        charts[canvas] = new Chart($(canvas), {type:'line', data:{datasets}, options:{responsive:true,maintainAspectRatio:false,animation:false,parsing:false,spanGaps:false,scales:{x:{type:'linear',ticks:{callback:value=>date(value),maxTicksLimit:6}},y:{title:{display:true,text:label}}},plugins:{tooltip:{callbacks:{title:items=>items.length ? date(items[0].parsed.x) : ''}}}}});
        return performance.now()-start;
    }
    const colors = ['#167eaa','#ee9b24','#133f61'];
    function draw(data) {
        clearCharts();
        const meters = data.dispositivos;
        const ids = data.ramas ? data.ramas.map(x => String(x.device_id)) : Object.keys(meters);
        for (const [index, id] of ids.entries()) {
            const slot = ['29', '30'][index];
            const meter=meters[id], energy=meter.generacion_periodo || meter.exportacion_periodo;
            $(`solarP${slot}`).textContent = `${fmt(meter.potencia_kw)}${meter.potencia_kw == null ? '' : ' kW'}`;
            $(`solarPQ${slot}`).textContent = `${quality(meter.potencia_quality)} · ${meter.potencia_timestamp_utc == null ? 'sin lectura' : date(meter.potencia_timestamp_utc)}`;
            $(`solarE${slot}`).textContent = `${fmt(energy.kwh)}${energy.kwh == null ? '' : ' kWh'}`;
            $(`solarEQ${slot}`).textContent = `${quality(energy.quality)} · cobertura ${energy.cobertura.completa ? 'completa' : `${date(energy.cobertura.inicio_utc)} — ${date(energy.cobertura.fin_utc)} (parcial)`} · control de saltos ${quality(energy.control_salto)}`;
        }
        $('solarPT').textContent = `${fmt(data.potencia_total_kw.valor)}${data.potencia_total_kw.valor == null ? '' : ' kW'}`;
        const powerTimes = ids.filter(id => meters[id].potencia_kw != null && meters[id].potencia_timestamp_utc != null).map(id => `${id === ids[0] ? 'ME337-1' : 'ME337-2'}: ${date(meters[id].potencia_timestamp_utc)}`);
        $('solarPQT').textContent = `${quality(data.potencia_total_kw.quality)}${powerTimes.length ? ' · Lecturas ' + powerTimes.join(' · ') : ' · Sin lectura vigente'}`;
        $('solarET').textContent = `${fmt((data.generacion_total_kwh || data.exportacion_total_kwh).valor)}${(data.generacion_total_kwh || data.exportacion_total_kwh).valor == null ? '' : ' kWh'}`;
        const totalCoverage = data.generacion_total_kwh && data.generacion_total_kwh.cobertura;
        $('solarEQT').textContent = `Calidad: ${quality((data.generacion_total_kwh || data.exportacion_total_kwh).quality)} · Cobertura: ${totalCoverage ? `${totalCoverage.completa ? 'completa' : 'parcial'} (${date(totalCoverage.inicio_utc)} — ${date(totalCoverage.fin_utc)})` : 'no disponible'} · Participación: ${quality(data.participacion_generacion_quality || data.participacion_quality)}`;
        const powerRows=[meters[ids[0]].potencia_serie_kw, meters[ids[1]].potencia_serie_kw, data.potencia_total_serie_kw];
        const power=powerRows.map((rows,i)=>({label:['ME337-1','ME337-2','Total'][i],data:(data.visualizacion ? seriesWithGaps(rows,data.politica.max_gap_s,true) : reduce(seriesWithGaps(rows,data.politica.max_gap_s))),borderColor:colors[i],pointRadius:0,borderWidth:2,spanGaps:false}));
        let duration=line('solarPower',power,'kW');
        const energy=(data.generacion_serie_kwh || data.exportacion_serie_kwh);
        const energySets=[...ids,'total'].map((id,i)=>({label:['ME337-1','ME337-2','Total'][i],data:reduce(energy.map(p=>({x:p.timestamp_utc,y:id==='total'?p.total_kwh:p.dispositivos_kwh[id]}))),borderColor:colors[i],pointRadius:0,borderWidth:2,spanGaps:false}));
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
        if (start === null || end === null || start >= end || end > Date.now()/1000 || end-start > 366*86400) { reset('Seleccione un rango válido de hasta 366 días, sin fechas futuras.'); return; }
        const id=++requestId; range=null; reset('Consultando…');
        try {
            if (window.solarEconomico && !window.solarEconomico.valid()) { $("solarEstado").textContent="Tarifa inválida."; return; }
            const extra = window.solarEconomico ? window.solarEconomico.query() : "";
            const response=await fetch(`/api/solar/consolidado?inicio=${start}&fin=${end}&visual=1${extra}`);
            if (!response.ok) throw new Error('No se pudo consultar el período.');
            const data=await response.json();
            if (id !== requestId) return;
            range={inicio:start,fin:end}; rangoSolarConsultado=range;
            $('solarPeriodo').textContent = `${date(start)} — ${date(end)} · Colombia · fin exclusivo`;
            const drawStarted=performance.now();
            const ms=draw(data);
            if (window.solarEconomico) window.solarEconomico.setData(data);
            $('solarEstado').dataset.renderMs = String(Math.round(ms));
            $('solarEstado').dataset.processMs = String(Math.round(Math.max(0, performance.now()-drawStarted-ms)));
            $('solarEstado').textContent = `Consulta cargada · participación ${quality(data.participacion_generacion_quality || data.participacion_quality)} · escala de potencia provisional`;
            $('solarCsv').disabled = $('solarExcel').disabled = Boolean(window.solarEconomico && !window.solarEconomico.valid());
            if (typeof actualizarTodo === 'function') actualizarTodo();
        } catch (error) { if (id===requestId) reset(error.message); }
    });
    ['fechaInicioReporte','fechaFinReporte'].forEach(id=>$(id).addEventListener('input',()=>{requestId++; range=null; rangoSolarConsultado=null; reset('Fechas editadas: pulse Consultar.');}));
    for (const [id,format] of [['solarCsv','csv'],['solarExcel','xlsx']]) $(id).addEventListener('click',()=>{
        if (range && (!window.solarEconomico || window.solarEconomico.valid())) {
            const extra=window.solarEconomico ? window.solarEconomico.exportQuery() : "";
            window.location.href=`/api/solar/exportar?inicio=${range.inicio}&fin=${range.fin}&formato=${format}${extra}`;
        }
    });
    const now=Date.now(); $('fechaInicioReporte').value=localInput(now-3600000); $('fechaFinReporte').value=localInput(now);
})();
