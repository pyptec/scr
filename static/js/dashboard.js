let chartPrincipal = null;
let graficaActual = 'potencia';
let rangoActual = 'hoy';
let rangoSolarConsultado = null;
let ultimosValores = [];
let variablesDisponibles = [];
let variablesDisponiblesReporte = [];

let configDashboard = {
    gateway_id: null,
    device_id: "",
    source_type: "device",
    medidor_nombre: "Medidor principal",
    gateway_nombre: "Gateway"
};

if (document.querySelector('.demo-banner')) {
    configDashboard.gateway_id = 10;
    configDashboard.device_id = '29';
    configDashboard.medidor_nombre = 'ME337-1 SIMULADO';
}

async function cargarConfigDashboard() {
    try {
        const resp = await fetch("/api/config_dashboard");

        if (!resp.ok) {
            throw new Error("No se pudo cargar /api/config_dashboard");
        }

        const data = await resp.json();

        configDashboard.gateway_id = data.gateway_id ?? null;
        configDashboard.device_id = String(data.device_id ?? "");
        configDashboard.source_type = data.source_type || "device";
        configDashboard.medidor_nombre = data.medidor_nombre || "Medidor principal";
        configDashboard.gateway_nombre = data.gateway_nombre || "Gateway";

        console.log("[CONFIG DASHBOARD]", configDashboard);

    } catch (error) {
        console.warn("[CONFIG DASHBOARD] No se pudo cargar configuración desde YAML", error);
    }
}

function urlSerieMedidorPrincipal(unitId, rango, limite = 200) {
    const params = new URLSearchParams({
        inicio: rango.inicio,
        fin: rango.fin,
        limite: limite,
        source_type: configDashboard.source_type
    });

    if (configDashboard.gateway_id !== null && configDashboard.gateway_id !== undefined) {
        params.append("gateway_id", configDashboard.gateway_id);
    }

    if (configDashboard.device_id) {
        params.append("device_id", configDashboard.device_id);
    }

    return `/api/serie/${unitId}?${params.toString()}`;
}

function urlSeriesMedidorPrincipal(ids, rango, limite = 200) {
    const params = new URLSearchParams({
        ids: ids,
        inicio: rango.inicio,
        fin: rango.fin,
        limite: limite,
        source_type: configDashboard.source_type
    });

    if (configDashboard.gateway_id !== null && configDashboard.gateway_id !== undefined) {
        params.append("gateway_id", configDashboard.gateway_id);
    }

    if (configDashboard.device_id) {
        params.append("device_id", configDashboard.device_id);
    }

    return `/api/series?${params.toString()}`;
}

/* =========================
   FORMATO DE FECHAS
========================= */

function formatearHoraColombia(timestampUtc) {
    if (!timestampUtc) return '';

    let fecha;

    if (!isNaN(timestampUtc)) {
        fecha = new Date(Number(timestampUtc) * 1000);
    } else {
        fecha = new Date(timestampUtc);
    }

    return fecha.toLocaleString('es-CO', {
        timeZone: 'America/Bogota',
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
        hour12: false
    });
}

function formatoDatetimeLocal(fecha) {
    const year = fecha.getFullYear();
    const month = String(fecha.getMonth() + 1).padStart(2, '0');
    const day = String(fecha.getDate()).padStart(2, '0');
    const hour = String(fecha.getHours()).padStart(2, '0');
    const minute = String(fecha.getMinutes()).padStart(2, '0');

    return `${year}-${month}-${day}T${hour}:${minute}`;
}

function fechaLocalColombiaAUnixUtc(valorDatetimeLocal) {
    if (!valorDatetimeLocal) {
        return null;
    }

    const fecha = new Date(`${valorDatetimeLocal}:00-05:00`);
    return Math.floor(fecha.getTime() / 1000);
}

/* =========================
   RANGOS
========================= */

function obtenerRangoUnix() {
    if (rangoSolarConsultado) return rangoSolarConsultado;
    const ahora = Math.floor(Date.now() / 1000);
    const fecha = new Date();

    let inicio = 0;
    let fin = ahora;

    if (rangoActual === 'hora') {
        inicio = ahora - 3600;
    } else if (rangoActual === 'hoy') {
        fecha.setHours(0, 0, 0, 0);
        inicio = Math.floor(fecha.getTime() / 1000);
    } else if (rangoActual === 'semana') {
        inicio = ahora - (7 * 24 * 3600);
    } else if (rangoActual === 'mes') {
        inicio = ahora - (30 * 24 * 3600);
    } else if (rangoActual === 'anio') {
        inicio = ahora - (365 * 24 * 3600);
    } else if (rangoActual === 'todo') {
        inicio = 0;
        fin = 9999999999;
    }

    return { inicio, fin };
}

async function cambiarRangoTiempo() {
    rangoSolarConsultado = null;
    if (typeof limpiarConsultaSolar === 'function') limpiarConsultaSolar();
    rangoActual = document.getElementById('rangoTiempo').value;
    await actualizarTodo();
}

function obtenerRangoReporte() {
    if (rangoSolarConsultado) return rangoSolarConsultado;
    alert('Primero seleccione el período y pulse Consultar.');
    return null;
}

function inicializarFechasReporte() {
    const ahora = new Date();

    const inicio = new Date();
    inicio.setHours(0, 0, 0, 0);

    document.getElementById('fechaInicioReporte').value =
        formatoDatetimeLocal(inicio);

    document.getElementById('fechaFinReporte').value =
        formatoDatetimeLocal(ahora);
}

/* =========================
   KPIs DASHBOARD
========================= */

async function cargarDashboard() {
    const rango = obtenerRangoUnix();

    const res = await fetch(
        `/api/dashboard?inicio=${rango.inicio}&fin=${rango.fin}`
    );

    const data = await res.json();

    document.getElementById('potencia').innerText =
        data.potencia_actual_kw !== null && data.potencia_actual_kw !== undefined
            ? Number(data.potencia_actual_kw).toLocaleString('es-CO', {
                minimumFractionDigits: 2,
                maximumFractionDigits: 2
            })
            : '--';

    document.getElementById('generacion').innerText =
        data.generacion_kwh !== null && data.generacion_kwh !== undefined
            ? Number(data.generacion_kwh).toLocaleString('es-CO', {
                minimumFractionDigits: 2,
                maximumFractionDigits: 2
            })
            : '--';

    document.getElementById('consumo').innerText =
        data.consumo_kwh !== null && data.consumo_kwh !== undefined
            ? Number(data.consumo_kwh).toLocaleString('es-CO', {
                minimumFractionDigits: 2,
                maximumFractionDigits: 2
            })
            : '--';

    document.getElementById('ahorro').innerText =
        data.ahorro_cop == null ? '--' : Number(data.ahorro_cop).toLocaleString('es-CO');

    document.getElementById('co2').innerText =
        data.co2_evitado_kg !== null && data.co2_evitado_kg !== undefined
            ? Number(data.co2_evitado_kg).toLocaleString('es-CO', {
                minimumFractionDigits: 2,
                maximumFractionDigits: 2
            })
            : '--';
}

/* =========================
   GRÁFICAS
========================= */

function destruirGraficaActual() {
    if (chartPrincipal) {
        chartPrincipal.destroy();
        chartPrincipal = null;
    }
}

async function mostrarGrafica(tipo) {
    graficaActual = tipo;
    destruirGraficaActual();

    const ctx = document.getElementById('chartPrincipal').getContext('2d');
    const rango = obtenerRangoUnix();

    if (tipo === 'potencia') {
        document.getElementById('tituloGrafica').innerText =
            `Potencia Activa Total - ${configDashboard.medidor_nombre}`;

        const res = await fetch(
            urlSerieMedidorPrincipal(61, rango, 200)
        );

        const data = await res.json();

        destruirGraficaActual();
        chartPrincipal = new Chart(ctx, {
            type: 'line',
            data: {
                labels: data.serie.map(x => formatearHoraColombia(x.timestamp_utc)),
                datasets: [{
                    label: 'Potencia kW',
                    data: data.serie.map(x => Number(x.valor) / (document.querySelector('.demo-banner') ? 1 : 1000)),
                    tension: 0.25
                }]
            }
        });
    }

    if (tipo === 'energia') {
        document.getElementById('tituloGrafica').innerText =
            'Generación Diaria';

        const res = await fetch(
            `/api/energia/dia?inicio=${rango.inicio}&fin=${rango.fin}&limite=30`
        );

        const data = await res.json();

        destruirGraficaActual();
        chartPrincipal = new Chart(ctx, {
            type: 'bar',
            data: {
                labels: data.datos.map(x => x.dia),
                datasets: [{
                    label: 'Generación kWh/día',
                    data: data.datos.map(x => x.kwh)
                }]
            }
        });
    }

    if (tipo === 'voltajes') {
        document.getElementById('tituloGrafica').innerText =
            `Voltajes Línea-Neutro - ${configDashboard.medidor_nombre}`;

        const res = await fetch(
            urlSeriesMedidorPrincipal("7,8,9", rango, 200)
        );

        const data = await res.json();

        const s7 = data.series["7"] || [];
        const s8 = data.series["8"] || [];
        const s9 = data.series["9"] || [];

        destruirGraficaActual();
        chartPrincipal = new Chart(ctx, {
            type: 'line',
            data: {
                labels: s7.map(x => formatearHoraColombia(x.timestamp_utc)),
                datasets: [
                    {
                        label: 'VL1',
                        data: s7.map(x => x.valor),
                        tension: 0.25
                    },
                    {
                        label: 'VL2',
                        data: s8.map(x => x.valor),
                        tension: 0.25
                    },
                    {
                        label: 'VL3',
                        data: s9.map(x => x.valor),
                        tension: 0.25
                    }
                ]
            }
        });
    }

    if (tipo === 'corrientes') {
        document.getElementById('tituloGrafica').innerText =
            `Corrientes por Fase - ${configDashboard.medidor_nombre}`;

        const res = await fetch(
            urlSeriesMedidorPrincipal("10,11,12", rango, 200)
        );

        const data = await res.json();

        const s10 = data.series["10"] || [];
        const s11 = data.series["11"] || [];
        const s12 = data.series["12"] || [];

        destruirGraficaActual();
        chartPrincipal = new Chart(ctx, {
            type: 'line',
            data: {
                labels: s10.map(x => formatearHoraColombia(x.timestamp_utc)),
                datasets: [
                    {
                        label: 'I1',
                        data: s10.map(x => x.valor),
                        tension: 0.25
                    },
                    {
                        label: 'I2',
                        data: s11.map(x => x.valor),
                        tension: 0.25
                    },
                    {
                        label: 'I3',
                        data: s12.map(x => x.valor),
                        tension: 0.25
                    }
                ]
            }
        });
    }
}

let solicitudGraficaVariable = 0;
function puntosElectricos(rows, rango, maxGap) {
    const values = rows.filter(p=>p && p.timestamp_utc !== null && p.timestamp_utc !== undefined && p.timestamp_utc !== '')
        .map(p => ({x:Number(p.timestamp_utc), y:p.valor == null || p.valor === '' ? null : Number(p.valor)}))
        .filter(p => Number.isFinite(p.x) && p.x >= Number(rango.inicio) && p.x < Number(rango.fin))
        .sort((a,b)=>a.x-b.x);
    const points = [];
    values.forEach((p, i) => {
        if (i && p.x-values[i-1].x > maxGap) points.push({x:values[i-1].x+1,y:null});
        points.push({x:p.x,y:Number.isFinite(p.y) ? p.y : null});
    });
    return points;
}
async function graficarVariableSeleccionada(mostrarAlertas = true) {
    graficaActual = 'variable';

    const select = obtenerElementoPorIds([
        'selectVariable',
        'selectorVariable'
    ]);

    if (!select || !select.value) {
        if (mostrarAlertas) {
            alert('Seleccione una variable');
        }
        return;
    }

    const opt = select.options[select.selectedIndex];

    const unitId = opt.dataset.unitId;
    const gatewayId = opt.dataset.gatewayId;
    const sourceType = opt.dataset.sourceType;
    const deviceId = opt.dataset.deviceId;

    const variableInfo = variablesDisponibles[Number(select.value)];

    if (!variableInfo) {
        if (mostrarAlertas) {
            alert('No se encontró la información de la variable seleccionada');
        }
        return;
    }

    const rango = document.querySelector('.solar-panel') ? obtenerRangoReporte() : obtenerRangoUnix();
    if (!rango) return;
    const solicitud = ++solicitudGraficaVariable;

    const params = new URLSearchParams({
        inicio: rango.inicio,
        fin: rango.fin,
        limite: 1000
    });

    if (gatewayId) {
        params.append('gateway_id', gatewayId);
    }

    if (sourceType) {
        params.append('source_type', sourceType);
    }

    if (deviceId) {
        params.append('device_id', deviceId);
    }

    const url = `/api/serie/${unitId}?${params.toString()}`;

    try {
        const res = await fetch(url);

        if (!res.ok) {
            throw new Error(`HTTP ${res.status} consultando ${url}`);
        }

        const data = await res.json();
        if (solicitud !== solicitudGraficaVariable || (document.querySelector('.solar-panel') && rangoSolarConsultado !== rango)) return;
        const serie = data.serie || [];

        if (!serie.length) {
            if (mostrarAlertas) {
                alert('No hay datos para la variable seleccionada en el periodo elegido');
            }
            return;
        }

        destruirGraficaActual();

        const maxGap = (typeof window !== 'undefined' && window.solarDatosConsultados?.politica?.max_gap_s) || 1200;
        const valores = puntosElectricos(serie, rango, maxGap);
        if (!valores.some(point => point.y !== null)) {
            destruirGraficaActual();
            document.getElementById('tituloGrafica').textContent = 'Sin lecturas válidas dentro del período';
            if (mostrarAlertas) alert('No hay lecturas válidas dentro del período seleccionado.');
            return;
        }

        const canvas = document.getElementById('chartPrincipal');
        const ctx = canvas.getContext('2d');

        const nombreGateway =
            variableInfo.gateway || `Gateway ${variableInfo.gateway_id || ''}`;

        const nombreDispositivo =
            variableInfo.source_type === 'gateway'
                ? 'Gateway'
                : (variableInfo.dispositivo || `Device ${deviceId || ''}`);

        const nombreVariable =
            variableInfo.variable || `Unit ID ${unitId}`;

        const unidad = variableInfo.simbolo || '';

        destruirGraficaActual();
        chartPrincipal = new Chart(ctx, {
            type: 'line',
            data: {
                datasets: [{
                    label: `${nombreDispositivo} - Unit ID ${unitId} - ${nombreVariable}`,
                    data: valores,
                    borderWidth: 2,
                    tension: 0,
                    pointRadius: 1
                }]
            },
            options: {
                responsive: true,
                parsing: false,
                spanGaps: false,
                maintainAspectRatio: true,
                animation: false,
                plugins: {
                    legend: {
                        display: true
                    }
                },
                scales: {
                    x: {type:'linear',ticks:{callback:value=>formatearHoraColombia(value)}},
                    y: {
                        title: {
                            display: unidad !== '',
                            text: unidad
                        }
                    }
                }
            }
        });

        document.getElementById('tituloGrafica').innerText =
            `${nombreGateway} | ${nombreDispositivo} | Unit ID ${unitId} | ${nombreVariable} ${unidad ? '(' + unidad + ')' : ''} · ${formatearHoraColombia(valores[0].x)} — ${formatearHoraColombia(valores[valores.length-1].x)}${serie.length >= 1000 ? ' · primeras 1000 muestras; cobertura parcial' : ''}`;

    } catch (error) {
        console.error('Error graficando variable:', error);

        if (mostrarAlertas) {
            alert('Error al graficar la variable seleccionada');
        }
    }
}

const ACCESOS_ELECTRICOS = {
    corrientes:{titulo:'Corrientes por fase',unidad:'A',variables:[[10,'L1'],[11,'L2'],[12,'L3']]},
    voltajes:{titulo:'Voltajes línea-neutro',unidad:'V',variables:[[7,'L1-N'],[8,'L2-N'],[9,'L3-N']]},
    potencia:{titulo:'Potencia activa',unidad:'kW (escala pendiente de validación)',variables:[[61,'total por medidor']]},
    factor:{titulo:'Factor de potencia',unidad:'sin unidad',variables:[[70,'L1'],[71,'L2'],[72,'L3'],[73,'total por medidor']]}
};

async function mostrarGraficaRapida(tipo) {
    const spec = ACCESOS_ELECTRICOS[tipo];
    const rango = obtenerRangoReporte();
    const solar = window.solarDatosConsultados;
    if (!spec || !rango || !solar || !Array.isArray(solar.ramas) || solar.ramas.length !== 2) {
        if (rango) alert('Consulte primero un período con dos ramas configuradas.');
        return;
    }
    const request = ++solicitudGraficaVariable;
    const status = document.getElementById('estadoGraficaRapida');
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 15000);
    if (status) status.textContent = 'Consultando variables eléctricas…';
    try {
        const catalog = await obtenerCatalogoVariables();
        if (request !== solicitudGraficaVariable || rangoSolarConsultado !== rango) return;
        const missing = [], requests = [];
        for (const [index, branch] of solar.ramas.entries()) {
            const ids = spec.variables.filter(([unit, phase]) => {
                const found = catalog.some(v => Number(v.gateway_id) === Number(branch.gateway_id) && String(v.device_id) === String(branch.device_id) && v.source_type === 'device' && Number(v.unit_id) === unit);
                if (!found) missing.push(`ME337-${index+1} ${phase}`);
                return found;
            }).map(([unit]) => unit);
            if (!ids.length) continue;
            const params = new URLSearchParams({ids:ids.join(','),inicio:rango.inicio,fin:rango.fin,limite:'1000',gateway_id:branch.gateway_id,device_id:branch.device_id,source_type:'device'});
            requests.push(fetch(`/api/series?${params}`, {signal:controller.signal}).then(async response => {
                if (!response.ok) throw Error(`HTTP ${response.status} consultando series`);
                const result = await response.json();
                if (!result || !result.series || typeof result.series !== 'object') throw Error('Respuesta de series inválida');
                return {index, ids, series:result.series};
            }));
        }
        const answers = await Promise.all(requests);
        if (request !== solicitudGraficaVariable || rangoSolarConsultado !== rango) return;
        const maxGap = solar.politica?.max_gap_s || 1200, colors=['#167eaa','#ee9b24','#6841a8','#b54848','#31845a','#9a611c','#37577b','#a33772'];
        const datasets = []; let truncated = false, gap = false, partial = false;
        for (const answer of answers) {
            for (const unit of answer.ids) {
                const rows = answer.series[String(unit)];
                if (!Array.isArray(rows)) throw Error('Serie ausente en la respuesta');
                if (rows.length >= 1000) truncated = true;
                const points = puntosElectricos(rows, rango, maxGap);
                if (points.some(p=>p.y===null)) gap = true;
                const valid = points.filter(p=>p.y!==null);
                if (valid.length && (valid[0].x > Number(rango.inicio) || valid[valid.length-1].x < Number(rango.fin)-1)) partial = true;
                const phase = spec.variables.find(v=>v[0]===unit)[1];
                if (!points.some(p=>p.y!==null)) missing.push(`ME337-${answer.index+1} ${phase}: sin lecturas`);
                datasets.push({label:`ME337-${answer.index+1} · ${phase}`,data:points,borderColor:colors[datasets.length%colors.length],pointRadius:1,borderWidth:2,tension:0,spanGaps:false});
            }
        }
        if (tipo === 'potencia' && !missing.some(x=>x.includes('total por medidor')) && Array.isArray(solar.potencia_total_serie_kw)) {
            const total = puntosElectricos(solar.potencia_total_serie_kw, rango, maxGap);
            if (total.some(p=>p.y!==null)) datasets.push({label:'Total · muestras comparables',data:total,borderColor:'#133f61',pointRadius:1,borderWidth:3,tension:0,spanGaps:false});
        }
        destruirGraficaActual();
        document.getElementById('tituloGrafica').textContent = `${spec.titulo} · ${spec.unidad}`;
        const hasData = datasets.some(d=>d.data.some(p=>p.y!==null));
        chartPrincipal = new Chart(document.getElementById('chartPrincipal').getContext('2d'),{type:'line',data:{datasets},options:{responsive:true,animation:false,parsing:false,spanGaps:false,plugins:{title:{display:!hasData,text:'Sin lecturas para las variables seleccionadas'}},scales:{x:{type:'linear',display:hasData,ticks:{callback:value=>formatearHoraColombia(value)}},y:{display:hasData,title:{display:true,text:spec.unidad}}}}});
        if (status) status.textContent = [missing.length ? `Cobertura parcial o ausente: ${missing.join(', ')}.` : 'Series disponibles.',partial ? 'Cobertura parcial en los extremos del período.' : '',gap ? 'Hay lagunas sin conectar.' : '',truncated ? 'Se muestran las primeras 1000 muestras por variable; intervalo truncado.' : '',tipo === 'potencia' && solar.visualizacion ? 'Total: muestras seleccionadas, sin promediar; escala pendiente de validación.' : '', 'Las leyendas permiten mostrar u ocultar cada serie.'].filter(Boolean).join(' ');
    } catch (error) {
        if (request === solicitudGraficaVariable && rangoSolarConsultado === rango && status) status.textContent = controller.signal.aborted ? 'Tiempo de espera agotado al consultar series.' : `No se pudo graficar: ${error.message}`;
    } finally {
        clearTimeout(timer);
    }
}
/* =========================
   SELECTOR VARIABLE PARA GRÁFICA
========================= */
function normalizarRespuestaVariables(data) {
    if (Array.isArray(data)) {
        return data;
    }

    if (data && Array.isArray(data.variables)) {
        return data.variables;
    }

    if (data && Array.isArray(data.datos)) {
        return data.datos;
    }

    if (data && Array.isArray(data.data)) {
        return data.data;
    }

    throw new Error('Respuesta de variables con estructura inválida');
}

let catalogoVariablesPromise = null;
let catalogoVariablesCache = null;
function obtenerCatalogoVariables() {
    if (catalogoVariablesCache) return Promise.resolve(catalogoVariablesCache);
    if (catalogoVariablesPromise) return catalogoVariablesPromise;
    const controller = new AbortController();
    let timer;
    const timeout = new Promise((_, reject) => {
        timer = setTimeout(() => { controller.abort(); reject(new Error('Tiempo de espera agotado al cargar variables')); }, 15000);
    });
    catalogoVariablesPromise = Promise.race([fetch('/api/variables', {signal: controller.signal}).then(async resp => {
        if (!resp.ok) throw new Error(`HTTP ${resp.status} al consultar variables`);
        let data;
        try { data = await resp.json(); } catch (_) { throw new Error('JSON inválido en catálogo de variables'); }
        if (controller.signal.aborted) throw new Error('Tiempo de espera agotado al cargar variables');
        const rows = normalizarRespuestaVariables(data);
        if (!rows.every(v => v && typeof v === 'object' && v.unit_id != null)) throw new Error('Catálogo de variables inválido');
        catalogoVariablesCache = rows;
        return rows;
    }), timeout]).finally(() => { clearTimeout(timer); catalogoVariablesPromise = null; });
    return catalogoVariablesPromise;
}

function reintentarCatalogoVariables() {
    catalogoVariablesCache = null;
    cargarSelectorVariables();
    cargarVariablesReporte();
}

function obtenerElementoPorIds(ids) {
    for (const id of ids) {
        const elemento = document.getElementById(id);
        if (elemento) {
            return elemento;
        }
    }

    return null;
}

async function cargarSelectorVariables() {
    try {
        variablesDisponibles = await obtenerCatalogoVariables();

        const selector = obtenerElementoPorIds([
            'selectVariable',
            'selectorVariable'
        ]);

        if (!selector) {
            console.error('No existe el selector de variables. Revise el id en dashboard.html');
            return;
        }

        selector.innerHTML = '';

        const optDefault = document.createElement('option');
        optDefault.value = '';
        optDefault.textContent = 'Seleccione una variable...';
        selector.appendChild(optDefault);

        if (!variablesDisponibles.length) {
            const optVacio = document.createElement('option');
            optVacio.value = '';
            optVacio.textContent = 'No hay variables disponibles';
            selector.appendChild(optVacio);
            return;
        }

        const grupos = {};

        const filtro = document.getElementById('buscarVariableGrafica')?.value.trim().toLocaleLowerCase('es-CO') || '';
        variablesDisponibles.forEach((v, index) => {
            if (filtro && ![v.gateway,v.gateway_id,v.dispositivo,v.device_id,v.unit_id,v.variable,v.simbolo].some(value => String(value ?? '').toLocaleLowerCase('es-CO').includes(filtro))) return;
            const gateway = v.gateway || `Gateway ${v.gateway_id || ''}`;

            let origen = '';
            if (v.source_type === 'gateway') {
                origen = 'Gateway';
            } else {
                origen = v.dispositivo || `Dispositivo ${v.device_id || ''}`;
            }

            const unit = Number(v.unit_id);
            const magnitud = [7,8,9,29,30,31].includes(unit) ? 'Voltaje' : [10,11,12].includes(unit) ? 'Corriente' : [58,59,60,61].includes(unit) ? 'Potencia activa' : [70,71,72,73].includes(unit) ? 'Factor de potencia' : 'Otras variables';
            const grupoNombre = `${gateway} / ${origen} / ${magnitud}`;

            if (!grupos[grupoNombre]) {
                grupos[grupoNombre] = [];
            }

            grupos[grupoNombre].push({
                ...v,
                index: index
            });
        });

        Object.keys(grupos).sort().forEach(nombreGrupo => {
            const optgroup = document.createElement('optgroup');
            optgroup.label = nombreGrupo;

            grupos[nombreGrupo]
                .sort((a, b) => Number(a.unit_id || 0) - Number(b.unit_id || 0))
                .forEach(v => {
                    const option = document.createElement('option');

                    const gatewayId = v.gateway_id || '';
                    const sourceType = v.source_type || '';
                    const deviceId = v.device_id || '';
                    const unitId = v.unit_id || '';

                    option.value = String(v.index);

                    option.dataset.gatewayId = gatewayId;
                    option.dataset.sourceType = sourceType;
                    option.dataset.deviceId = deviceId;
                    option.dataset.unitId = unitId;

                    const unidad = v.simbolo ? ` ${v.simbolo}` : '';
                    const deviceTxt = sourceType === 'gateway'
                        ? 'Gateway'
                        : `Device ${deviceId}`;

                    option.textContent =
                        `Unit ${unitId} | ${v.variable || 'Variable'}${unidad} | ${deviceTxt}`;

                    optgroup.appendChild(option);
                });

            selector.appendChild(optgroup);
        });

        if (!Object.keys(grupos).length) {
            const empty = document.createElement('option'); empty.value = ''; empty.textContent = 'No hay coincidencias'; selector.appendChild(empty);
        }

        console.log(`Selector de variables cargado: ${variablesDisponibles.length} variables`);

    } catch (error) {
        console.error('Error cargando selector de variables:', error);
        const selector = obtenerElementoPorIds(['selectVariable', 'selectorVariable']);
        if (selector) {
            selector.innerHTML = '';
            const option = document.createElement('option');
            option.value = '';
            option.textContent = `Error: ${error.message}. Use Reintentar.`;
            selector.appendChild(option);
        }
    }
}
/* =========================
   VARIABLES PARA REPORTE
========================= */
async function cargarVariablesReporte() {
    const contenedor = obtenerElementoPorIds([
        'variablesReporte',
        'contenedorVariablesReporte',
        'listaVariablesReporte',
        'variablesReporteLista'
    ]);

    try {
        if (!contenedor) {
            console.error('No existe el contenedor de variables para reporte. Revise el id en dashboard.html');
            return;
        }

        contenedor.innerHTML = 'Cargando variables...';

        const variables = await obtenerCatalogoVariables();

        variablesDisponiblesReporte = variables;

        contenedor.innerHTML = '';

        if (!variables.length) {
            contenedor.innerHTML = `
                <div class="mensaje-reporte">
                    No hay variables disponibles para reporte.
                </div>
            `;
            return;
        }

        const grupos = {};

        variables.forEach(v => {
            const gateway = v.gateway || `Gateway ${v.gateway_id || ''}`;

            let origen = '';
            if (v.source_type === 'gateway') {
                origen = 'Gateway';
            } else {
                origen = v.dispositivo || `Dispositivo ${v.device_id || ''}`;
            }

            const grupoNombre = `${gateway} / ${origen}`;

            if (!grupos[grupoNombre]) {
                grupos[grupoNombre] = [];
            }

            grupos[grupoNombre].push(v);
        });

        Object.keys(grupos).sort().forEach(nombreGrupo => {
            const bloque = document.createElement('div');
            bloque.className = 'grupo-variables-reporte';

            const titulo = document.createElement('h4');
            titulo.textContent = nombreGrupo;
            bloque.appendChild(titulo);

            grupos[nombreGrupo]
                .sort((a, b) => Number(a.unit_id || 0) - Number(b.unit_id || 0))
                .forEach(v => {
                    const gatewayId = v.gateway_id || '';
                    const sourceType = v.source_type || '';
                    const deviceId = v.device_id || '';
                    const unitId = v.unit_id || '';

                    const label = document.createElement('label');
                    label.className = 'label-variable-reporte';

                    const chk = document.createElement('input');
                    chk.type = 'checkbox';
                    chk.name = 'variables_reporte';
                    chk.className = 'chk-variable-reporte';

                    chk.value = `${gatewayId}|${sourceType}|${deviceId}|${unitId}`;

                    chk.dataset.gatewayId = gatewayId;
                    chk.dataset.sourceType = sourceType;
                    chk.dataset.deviceId = deviceId;
                    chk.dataset.unitId = unitId;

                    const unidad = v.simbolo ? ` ${v.simbolo}` : '';
                    const deviceTxt = sourceType === 'gateway'
                        ? 'Gateway'
                        : `Device ${deviceId}`;

                    label.appendChild(chk);
                    label.appendChild(
                        document.createTextNode(
                            ` Unit ${unitId} | ${v.variable || 'Variable'}${unidad} | ${deviceTxt}`
                        )
                    );

                    bloque.appendChild(label);
                });

            contenedor.appendChild(bloque);
        });

        console.log(`Variables de reporte cargadas: ${variables.length} variables`);

    } catch (error) {
        console.error('Error cargando variables para reporte:', error);

        if (contenedor) {
            contenedor.innerHTML = '';
            const message = document.createElement('div');
            message.className = 'mensaje-error-reporte';
            message.textContent = `Error cargando variables: ${error.message}. `;
            const retry = document.createElement('button');
            retry.type = 'button'; retry.textContent = 'Reintentar';
            retry.addEventListener('click', reintentarCatalogoVariables);
            message.appendChild(retry);
            contenedor.appendChild(message);
        }
    }
}

function seleccionarVariablesReporteBase() {
    const base = [
        61,
        100,
        104,
        58, 59, 60,
        97, 98, 99,
        101, 102, 103,
        7, 8, 9,
        10, 11, 12,
        27,
        135, 136, 137, 144,
        53
    ];

    document
        .querySelectorAll('input.chk-variable-reporte')
        .forEach(chk => {
            const unitId = Number(chk.dataset.unitId);
            chk.checked = base.includes(unitId);
        });
}

function seleccionarTodasVariablesReporte() {
    document
        .querySelectorAll('input.chk-variable-reporte')
        .forEach(chk => {
            chk.checked = true;
        });
}

function limpiarVariablesReporte() {
    document
        .querySelectorAll('input.chk-variable-reporte')
        .forEach(chk => {
            chk.checked = false;
        });
}

function obtenerVariablesSeleccionadasReporte() {
    const seleccionadas = [];

    document
        .querySelectorAll('input.chk-variable-reporte:checked')
        .forEach(chk => {
            seleccionadas.push(chk.value);
        });

    return seleccionadas;
}
function generarReporteExcelSeleccionadas() {
    const rango = obtenerRangoReporte();

    if (!rango) {
        return;
    }
    if (document.querySelector('.solar-panel') && rango.fin - rango.inicio > 86400) {
        alert('El reporte de variables admite hasta un día por descarga. Seleccione un intervalo menor.');
        return;
    }

    const variables = obtenerVariablesSeleccionadasReporte();

    if (variables.length === 0) {
        alert('Seleccione al menos una variable para el reporte');
        return;
    }

    const variablesParam = variables.join(',');

    const url =
        `/api/reporte/excel?inicio=${rango.inicio}&fin=${rango.fin}&variables=${variablesParam}`;

    window.location.href = url;
}

/* =========================
   ÚLTIMOS VALORES
========================= */

async function cargarUltimosValores() {
    const res = await fetch('/api/ultimos');
    const data = await res.json();

    ultimosValores = data.datos || [];

    pintarTablaUltimos(ultimosValores);
}

function pintarTablaUltimos(datos) {
    const tbody = document.getElementById('tablaUltimos');
    tbody.innerHTML = '';

    if (!datos || datos.length === 0) {
        tbody.innerHTML = `
            <tr>
                <td colspan="9">No hay datos para mostrar</td>
            </tr>
        `;
        return;
    }

    datos.forEach(item => {
        const tr = document.createElement('tr');

        const origen =
            item.source_type === 'gateway'
                ? 'Gateway'
                : item.source_type === 'device'
                    ? 'Dispositivo'
                    : 'Desconocido';

        const dispositivo =
            item.source_type === 'gateway'
                ? 'Gateway'
                : (item.dispositivo || 'Sin dispositivo');

        tr.innerHTML = `
            <td>${item.gateway || `Gateway ${item.gateway_id || ''}`}</td>
            <td>${origen}</td>
            <td>${item.device_id || ''}</td>
            <td>${dispositivo}</td>
            <td>${item.unit_id}</td>
            <td>${item.variable || 'Sin nombre'}</td>
            <td>${formatearValorVariable(item)}</td>
            <td>${item.simbol || ''}</td>
            <td>${formatearHoraColombia(item.timestamp_utc)}</td>
        `;

        tbody.appendChild(tr);
    });
}

function filtrarTablaUltimos() {
    const texto = document
        .getElementById('buscarTabla')
        .value
        .toLowerCase()
        .trim();

    if (!texto) {
        pintarTablaUltimos(ultimosValores);
        return;
    }

    const filtrados = ultimosValores.filter(item => {
        const gateway = String(item.gateway || '').toLowerCase();
        const gatewayId = String(item.gateway_id || '').toLowerCase();
        const sourceType = String(item.source_type || '').toLowerCase();
        const deviceId = String(item.device_id || '').toLowerCase();
        const dispositivo = String(item.dispositivo || '').toLowerCase();
        const tipoDispositivo = String(item.tipo_dispositivo || '').toLowerCase();
        const unitId = String(item.unit_id || '').toLowerCase();
        const variable = String(item.variable || '').toLowerCase();
        const simbolo = String(item.simbol || '').toLowerCase();
        const valor = String(item.valor || '').toLowerCase();

        return (
            gateway.includes(texto) ||
            gatewayId.includes(texto) ||
            sourceType.includes(texto) ||
            deviceId.includes(texto) ||
            dispositivo.includes(texto) ||
            tipoDispositivo.includes(texto) ||
            unitId.includes(texto) ||
            variable.includes(texto) ||
            simbolo.includes(texto) ||
            valor.includes(texto)
        );
    });

    pintarTablaUltimos(filtrados);
}

function exportarUltimosCSV() {
    if (!ultimosValores || ultimosValores.length === 0) {
        alert('No hay datos para exportar');
        return;
    }

    const textoBusqueda = document
        .getElementById('buscarTabla')
        .value
        .toLowerCase()
        .trim();

    let datosExportar = ultimosValores;

    if (textoBusqueda) {
        datosExportar = ultimosValores.filter(item => {
            const gateway = String(item.gateway || '').toLowerCase();
            const gatewayId = String(item.gateway_id || '').toLowerCase();
            const sourceType = String(item.source_type || '').toLowerCase();
            const deviceId = String(item.device_id || '').toLowerCase();
            const dispositivo = String(item.dispositivo || '').toLowerCase();
            const tipoDispositivo = String(item.tipo_dispositivo || '').toLowerCase();
            const unitId = String(item.unit_id || '').toLowerCase();
            const variable = String(item.variable || '').toLowerCase();
            const simbolo = String(item.simbol || '').toLowerCase();
            const valor = String(item.valor || '').toLowerCase();

            return (
                gateway.includes(textoBusqueda) ||
                gatewayId.includes(textoBusqueda) ||
                sourceType.includes(textoBusqueda) ||
                deviceId.includes(textoBusqueda) ||
                dispositivo.includes(textoBusqueda) ||
                tipoDispositivo.includes(textoBusqueda) ||
                unitId.includes(textoBusqueda) ||
                variable.includes(textoBusqueda) ||
                simbolo.includes(textoBusqueda) ||
                valor.includes(textoBusqueda)
            );
        });
    }

    const encabezados = [
        'Gateway ID',
        'Gateway',
        'Cliente',
        'Source Type',
        'Device ID',
        'Dispositivo',
        'Tipo Dispositivo',
        'Unit ID',
        'Variable',
        'Valor',
        'Unidad',
        'Timestamp UTC',
        'Hora Colombia'
    ];

    const filas = datosExportar.map(item => [
        item.gateway_id || '',
        item.gateway || '',
        item.cliente || '',
        item.source_type || '',
        item.device_id || '',
        item.dispositivo || '',
        item.tipo_dispositivo || '',
        item.unit_id,
        item.variable || '',
        formatearValorVariable(item),
        item.simbol || '',
        item.timestamp_utc || '',
        formatearHoraColombia(item.timestamp_utc)
    ]);

    const csv = [
        encabezados,
        ...filas
    ]
    .map(fila =>
        fila.map(campo =>
            `"${String(campo).replace(/"/g, '""')}"`
        ).join(';')
    )
    .join('\n');

    const blob = new Blob([csv], {
        type: 'text/csv;charset=utf-8;'
    });

    const url = URL.createObjectURL(blob);

    const enlace = document.createElement('a');
    enlace.href = url;

    const fecha = new Date()
        .toISOString()
        .slice(0, 19)
        .replace(/:/g, '-');

    enlace.download = `samee100_ultimos_valores_${fecha}.csv`;

    document.body.appendChild(enlace);
    enlace.click();
    document.body.removeChild(enlace);

    URL.revokeObjectURL(url);
}
/* =========================
   ACTUALIZACIÓN GENERAL
========================= */

async function actualizarTodo() {
    if (document.querySelector('.solar-panel')) {
        await cargarEstadoGateway();
        return;
    }
    await cargarDashboard();
    await cargarEstadoGateway();
    await cargarUltimosValores();

    if (graficaActual === 'variable') {
        await graficarVariableSeleccionada(false);
        return;
    }

    if (graficaActual) {
        await mostrarGrafica(graficaActual);
    }
}

function formatearValorVariable(item) {
    const variable = String(item.variable || '').toLowerCase();
    const unitId = Number(item.unit_id);
    const valor = item.valor;

    // Variables tipo IP
if (
    unitId === 137 ||
    unitId === 144 ||
    variable.includes('ip_') ||
    variable.includes('ip ')
) {
    return formatearIpDesdeValor(valor);
}

    // Valores numéricos normales
    const numero = Number(valor);

    if (!Number.isNaN(numero)) {
        return numero.toLocaleString('es-CO');
    }

    return String(valor ?? '');
}

/* =========================
   ESTADO DEL GATEWAY
========================= */

function formatearEdadSegundos(segundos) {
    if (segundos === null || segundos === undefined) {
        return '--';
    }

    const s = Number(segundos);

    if (s < 60) {
        return `${s} s`;
    }

    if (s < 3600) {
        return `${Math.floor(s / 60)} min`;
    }

    return `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min`;
}

function limpiarDigitosIp(valor) {
    if (valor === null || valor === undefined) {
        return '';
    }

    let texto = String(valor).trim();

    const numero = Number(texto);

    if (Number.isFinite(numero)) {
        texto = String(Math.trunc(numero));
    }

    return texto.replace(/\D/g, '');
}

function reconstruirIpv4DesdeDigitos(digitos) {
    const resultados = [];

    function backtrack(pos, partes) {
        if (partes.length === 4) {
            if (pos === digitos.length) {
                resultados.push(partes.join('.'));
            }
            return;
        }

        const restantes = digitos.length - pos;
        const partesRestantes = 4 - partes.length;

        if (restantes < partesRestantes || restantes > partesRestantes * 3) {
            return;
        }

        for (let len = 1; len <= 3; len++) {
            const segmento = digitos.slice(pos, pos + len);

            if (!segmento) {
                continue;
            }

            if (segmento.length > 1 && segmento.startsWith('0')) {
                continue;
            }

            const numero = Number(segmento);

            if (numero < 0 || numero > 255) {
                continue;
            }

            backtrack(pos + len, [...partes, segmento]);
        }
    }

    backtrack(0, []);

    if (!resultados.length) {
        return null;
    }

    const privadas = resultados.filter(ip =>
        ip.startsWith('192.168.') ||
        ip.startsWith('10.') ||
        /^172\.(1[6-9]|2\d|3[0-1])\./.test(ip)
    );

    return privadas[0] || resultados[0];
}

function formatearIpDesdeValor(valor) {
    if (valor === null || valor === undefined) {
        return '--';
    }

    const digitos = limpiarDigitosIp(valor);

    if (!digitos) {
        return '--';
    }

    if (digitos === '0') {
        return 'Valor registrado 0; dirección no verificable';
    }

    const ip = reconstruirIpv4DesdeDigitos(digitos);

    if (ip) {
        return ip;
    }

    return String(valor);
}

function pintarEstadoTexto(id, valor, claseEstado = '') {
    const el = document.getElementById(id);
    if (!el) return;

    el.innerText = valor ?? '--';

    el.classList.remove('estado-ok', 'estado-alerta', 'estado-error');

    if (claseEstado) {
        el.classList.add(claseEstado);
    }
}

async function cargarEstadoGateway() {
    try {
        const res = await fetch('/api/estado');

        if (!res.ok) {
            throw new Error(`HTTP ${res.status}`);
        }

        const data = await res.json();

        const estadoDatosClase =
            data.estado_datos === 'OK'
                ? 'estado-ok'
                : 'estado-alerta';

        const estadoMedidor =
            data.estado_medidor_principal || data.estado_medidor_31 || 'SIN DATOS';

        const estadoMedidorClase =
            estadoMedidor === 'OK'
                ? 'estado-ok'
                : 'estado-alerta';

        pintarEstadoTexto(
            'estadoGateway',
            `${data.gateway || data.gateway_nombre || 'Gateway'} ID ${data.gateway_id || ''}`
        );

        pintarEstadoTexto(
            'estadoDatos',
            data.estado_datos || '--',
            estadoDatosClase
        );

        pintarEstadoTexto(
            'estadoUltimaMedicion',
            data.ultima_medicion_utc
                ? formatearHoraColombia(data.ultima_medicion_utc)
                : '--'
        );

        pintarEstadoTexto(
            'estadoEdadDato',
            formatearEdadSegundos(data.edad_segundos),
            estadoDatosClase
        );

        pintarEstadoTexto(
            'estadoMedidor31',
            estadoMedidor,
            estadoMedidorClase
        );

        pintarEstadoTexto(
            'estadoConnectedMeter',
            data.connected_meter ?? '--'
        );

        pintarEstadoTexto(
            'estadoRam',
            data.ram !== null && data.ram !== undefined ? `${data.ram} %` : '--'
        );

        pintarEstadoTexto(
            'estadoCpu',
            data.cpu !== null && data.cpu !== undefined ? `${data.cpu} %` : '--'
        );

        pintarEstadoTexto(
            'estadoIpUsb0',
            formatearIpDesdeValor(data.ip_usb0)
        );

        pintarEstadoTexto(
            'estadoIpEth',
            formatearIpDesdeValor(data.ip_ethernet)
        );

    } catch (error) {
        console.error('Error cargando estado del gateway:', error);

        ['estadoGateway','estadoUltimaMedicion','estadoEdadDato','estadoConnectedMeter','estadoRam','estadoCpu','estadoIpUsb0','estadoIpEth'].forEach(id => pintarEstadoTexto(id, 'No disponible'));
        pintarEstadoTexto('estadoDatos', 'ERROR', 'estado-error');
        pintarEstadoTexto('estadoMedidor31', 'ERROR', 'estado-error');
    }
}

/* =========================
   INICIO
========================= */

inicializarFechasReporte();
if (!document.querySelector('.solar-panel')) {
    cargarSelectorVariables();
    cargarVariablesReporte();
}
window.cargarCatalogoVariables = reintentarCatalogoVariables;
actualizarTodo();

setInterval(actualizarTodo, 30000);

/* =========================
   J1939 PASIVO
========================= */
let j1939Timer = null;
let j1939Busy = false;
const j1939Monitor = new J1939Diagnostics.RpmMonitor();
let j1939SelectedSource = null;
let j1939LastStatus = null;
let j1939Unavailable = true;
const j1939Kpis = new Map();
const j1939KpiInvalid = new Set();
const j1939KpiSpecs = [
    ['engine_speed', 'RPM del motor', 'rpm', 15],
    ['coolant_temperature', 'Temperatura del refrigerante', '°C', 60],
    ['dc_voltage_field_1', 'Voltaje DC (provisional)', 'V', 60],
    ['engine_total_hours', 'Horas del motor', 'h', 120]
];

function j1939RenderKpis(signals, unavailable) {
    const container = document.getElementById('j1939Signals');
    if (!container) return;
    const now = Date.now();
    for (const signal of signals) {
        const spec = j1939KpiSpecs.find(item => item[0] === signal.key);
        if (!spec) continue;
        const expectedPgn = {engine_speed: 'F004', coolant_temperature: 'FEEE', dc_voltage_field_1: 'FEF7', engine_total_hours: 'FEE5'}[signal.key];
        if (String(signal.pgn).toUpperCase() !== expectedPgn || signal.unit !== spec[2]
            || !/^[0-9a-f]{2}$/i.test(signal.sourceAddress || '')
            || (signal.key === 'engine_speed' && j1939SelectedSource && signal.sourceAddress.toUpperCase() !== j1939SelectedSource)) continue;
        const age = J1939Diagnostics.signedAgeSeconds(signal.timestampUtc, now);
        const old = j1939Kpis.get(signal.key);
        if (!J1939Diagnostics.validNumber(signal) || (signal.key === 'engine_speed' && (signal.value < 0 || signal.value > 3000))) {
            j1939KpiInvalid.add(signal.key); continue;
        }
        if (age !== null && (!old || Date.parse(signal.timestampUtc) >= Date.parse(old.timestampUtc)
            || (J1939Diagnostics.signedAgeSeconds(old.timestampUtc, now) < -2 && age >= 0))) {
            j1939Kpis.set(signal.key, signal);
            j1939KpiInvalid.delete(signal.key);
        }
    }
    if (!container.dataset.kpisReady) {
        container.replaceChildren();
        for (const [key, label] of j1939KpiSpecs) {
            const card = document.createElement('article');
            card.className = 'j1939-signal';
            card.dataset.signalKey = key;
            const title = document.createElement('span'); title.textContent = label;
            const value = document.createElement('strong');
            const quality = document.createElement('small');
            card.append(title, value, quality); container.append(card);
        }
        container.dataset.kpisReady = 'true';
    }
    for (const [key, , unit, stale] of j1939KpiSpecs) {
        const card = container.querySelector(`[data-signal-key="${key}"]`);
        const signal = j1939Kpis.get(key);
        const age = signal ? J1939Diagnostics.signedAgeSeconds(signal.timestampUtc, now) : null;
        const recent = !unavailable && !j1939KpiInvalid.has(key) && age !== null && age >= 0 && age <= stale
            && (key !== 'engine_speed' || !j1939SelectedSource || signal.sourceAddress.toUpperCase() === j1939SelectedSource);
        const value = signal ? `${key === 'dc_voltage_field_1' || key === 'engine_total_hours' ? signal.value.toFixed(2) : signal.value} ${unit}` : 'SIN DATOS';
        const local = signal ? new Intl.DateTimeFormat('es-CO', {timeZone: 'America/Bogota', dateStyle: 'short', timeStyle: 'medium'}).format(new Date(signal.timestampUtc)) : '';
        const state = age !== null && age < 0 ? 'Registrado · vigencia no verificable' : recent ? 'Actual' : 'Desactualizado';
        const quality = signal ? `${state} · ${age === null ? 'edad desconocida' : `${Math.floor(age)} s`} · ${local} Colombia · SA ${signal.sourceAddress}${key === 'dc_voltage_field_1' ? ' · identificación pendiente' : ''}` : 'Sin lectura válida';
        if (card.children[1].textContent !== value) card.children[1].textContent = value;
        if (card.children[2].textContent !== quality) card.children[2].textContent = quality;
    }
}

function j1939Esc(value) {
    return String(value ?? '').replace(/[&<>'"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c]));
}

async function j1939Request(path, options = {}) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 3500);
    try {
        const response = await fetch(path, {headers: {'Content-Type': 'application/json'}, ...options, signal: controller.signal});
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
        return data;
    } finally { clearTimeout(timeout); }
}

function j1939RenderDiagnostics() {
    const section = document.getElementById('j1939Section');
    if (!section) return;
    const rpmDiagnostics = document.getElementById('j1939RpmSource')?.closest?.('.j1939-diagnostics');
    if (rpmDiagnostics && !rpmDiagnostics.parentElement?.matches('details[data-rpm-advanced]')) {
        const details = document.createElement('details');
        details.dataset.rpmAdvanced = 'true';
        const summary = document.createElement('summary'); summary.textContent = 'Diagnóstico avanzado de comunicación y relojes';
        rpmDiagnostics.before(details); details.append(summary, rpmDiagnostics);
    }
    section.querySelectorAll?.('.j1939-signal').forEach(card => {
        const title = card.querySelector('span');
        if (title && title.textContent === 'Voltaje de batería') {
            title.textContent = 'Campo de voltaje DC 1';
            const note = card.querySelector('small');
            if (note) note.textContent = 'Identidad física pendiente de validación.';
        }
    });
    const staleSeconds = Number(section.dataset.staleSeconds) || 15;
    const now = Date.now();
    const select = document.getElementById('j1939RpmSource');
    const sources = [...j1939Monitor.sources.keys()].sort();
    if (j1939SelectedSource === null && sources.length) j1939SelectedSource = sources[0];
    select.innerHTML = sources.length ? sources.map(sa =>
        `<option value="${sa}"${sa === j1939SelectedSource ? ' selected' : ''}>SA ${sa}</option>`
    ).join('') : '<option value="">Sin origen observado</option>';
    const view = j1939Monitor.view(j1939SelectedSource, now, staleSeconds, j1939Unavailable);
    const text = (id, value) => { document.getElementById(id).textContent = value; };
    text('j1939RpmValue', view.rpm === null ? 'Sin dato válido reciente' : `${view.rpm} rpm`);
    text('j1939RpmTimestamp', J1939Diagnostics.signedAgeSeconds(view.timestampUtc, now) === null ? '--' : new Intl.DateTimeFormat('es-CO', {timeZone: 'America/Bogota', dateStyle: 'short', timeStyle: 'medium'}).format(new Date(view.timestampUtc)) + ' Colombia');
    text('j1939RpmPgnSpn', `PGN ${view.pgn} / SPN ${view.spn}`);
    text('j1939RpmAge', view.lastValidAge === null ? 'Sin muestra válida observada' : `${view.lastValidAge.toFixed(1)} s`);
    text('j1939RpmQuality', view.quality);
    text('j1939RpmCommunication', view.communication);
    const bus = j1939Unavailable ? 'API no disponible' : J1939Diagnostics.busState(j1939LastStatus, now, staleSeconds);
    text('j1939BusState', bus === 'Relojes desfasados' ? 'Vigencia no verificable' : bus);
    text('j1939CanCell', bus);
}

async function actualizarJ1939() {
    const section = document.getElementById('j1939Section');
    if (!section || document.hidden || j1939Busy) return;
    j1939Busy = true;
    try {
        const [status, signalsData, framesData, capture, filesData] = await Promise.all([
            j1939Request('/api/j1939/status'), j1939Request('/api/j1939/signals'),
            j1939Request('/api/j1939/frames/recent'), j1939Request('/api/j1939/capture/status'),
            j1939Request('/api/j1939/captures')
        ]);
        section.hidden = false;
        j1939Unavailable = false;
        j1939LastStatus = status;
        document.getElementById('j1939FrameCount').textContent = status.framesReceived ?? 0;
        const frames = framesData.frames || [], last = frames[frames.length - 1];
        const lastStamp = status.lastFrameAt || last?.timestampUtc;
        document.getElementById('j1939LastFrame').textContent = J1939Diagnostics.signedAgeSeconds(lastStamp, Date.now()) === null ? '--' : new Intl.DateTimeFormat('es-CO', {timeZone: 'America/Bogota', dateStyle: 'short', timeStyle: 'medium'}).format(new Date(lastStamp)) + ' Colombia';
        document.getElementById('j1939LastPgn').textContent = last?.pgn || '--';
        document.getElementById('j1939LastSa').textContent = last?.sourceAddress || '--';
        const signals = Array.isArray(signalsData.signals) ? signalsData.signals : [];
        j1939Monitor.observe(signals, Date.now());
        j1939RenderKpis(signals, false);
        document.getElementById('j1939CaptureStatus').textContent = capture.captureActive
            ? `CAPTURANDO · ${capture.capturedFrames} frames · ${capture.droppedCaptureFrames} descartados · ${capture.captureElapsedSeconds}s`
            : `Captura inactiva${capture.captureLimitReason ? ` · ${capture.captureLimitReason}` : ''}`;
        document.getElementById('j1939CaptureFiles').innerHTML = (filesData.captures || []).map(f =>
            `<a class="j1939-download" href="/api/j1939/captures/${encodeURIComponent(f.captureId)}/download">Descargar ${j1939Esc(f.fileName)} (${f.sizeBytes} bytes)</a>`
        ).join('');
    } catch (error) {
        j1939Unavailable = true;
        if (error.message === 'J1939_DISABLED') {
            section.hidden = true;
            if (j1939Timer) { clearInterval(j1939Timer); j1939Timer = null; }
        } else {
            section.hidden = false;
            j1939RenderKpis([], true);
            document.getElementById('j1939CaptureStatus').textContent = 'Estado de captura no actualizado';
        }
    } finally {
        j1939Busy = false;
        j1939RenderDiagnostics();
    }
}

async function j1939CaptureAction(action, body = {}) {
    try {
        await j1939Request(`/api/j1939/capture/${action}`, {method: 'POST', body: JSON.stringify(body)});
        await actualizarJ1939();
    } catch (error) { alert(`J1939: ${error.message}`); }
}

function j1939StartCapture() {
    j1939CaptureAction('start', {note: document.getElementById('j1939CaptureNote').value,
        durationSeconds: Number(document.getElementById('j1939CaptureDuration').value)});
}
function j1939StopCapture() { j1939CaptureAction('stop'); }
function j1939MarkCapture() {
    const note = prompt('Descripción del evento observado:');
    if (note) j1939CaptureAction('marker', {note});
}

function j1939SyncPolling() {
    if (j1939Timer) { clearInterval(j1939Timer); j1939Timer = null; }
    if (!document.hidden) {
        j1939Timer = setInterval(actualizarJ1939, 5000);
        actualizarJ1939();
    }
}
if (document.getElementById('j1939Section')) {
    document.getElementById('j1939RpmSource').addEventListener('change', event => {
        j1939SelectedSource = event.target.value || null;
        j1939RenderDiagnostics();
    });
    document.addEventListener('visibilitychange', j1939SyncPolling);
    j1939SyncPolling();
}
