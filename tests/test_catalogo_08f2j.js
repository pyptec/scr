const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function setup(fetch, timer = setTimeout) {
    const source = fs.readFileSync('static/js/dashboard.js', 'utf8');
    const section = source.slice(source.indexOf('function normalizarRespuestaVariables'), source.indexOf('function seleccionarVariablesReporteBase'));
    function node() { return {children: [], dataset: {}, textContent:'', value:'', appendChild(child) { this.children.push(child); }, addEventListener(n, fn) { this[n] = fn; }, set innerHTML(v) { this.children = []; this.textContent = v; }}; }
    const nodes = {selectVariable: node(), listaVariablesReporte: node()};
    const context = {fetch, AbortController, Promise, setTimeout:timer, clearTimeout, console:{error(){},log(){}}, document:{getElementById:id=>nodes[id],createElement:node,createTextNode:text=>({textContent:text})}};
    vm.createContext(context);
    vm.runInContext('let variablesDisponibles=[]; let variablesDisponiblesReporte=[];\n'+section,context);
    return {context,nodes};
}
const row={gateway_id:17, source_type:'device',device_id:'60',unit_id:100,variable:'EPImp'};
const ok = rows => ({ok:true,json:async()=>({variables:rows})});

test('catálogo compartido, respuesta lenta y reintento después de HTTP', async()=>{
    let count=0, finish;
    const {context,nodes}=setup(()=>{count++; return count===1 ? new Promise(resolve=>{finish=resolve}) : Promise.resolve(ok([row]));});
    const a=context.cargarSelectorVariables(), b=context.cargarVariablesReporte();
    assert.equal(count,1);
    finish({ok:false,status:503}); await Promise.all([a,b]);
    assert.match(nodes.selectVariable.children[0].textContent,/503/);
    assert.match(nodes.listaVariablesReporte.children[0].textContent,/503/);
    assert.equal(typeof nodes.listaVariablesReporte.children[0].children[0].click,'function');
    const c=context.cargarSelectorVariables(), d=context.cargarVariablesReporte(); await Promise.all([c,d]);
    assert.equal(count,2); assert.equal(nodes.selectVariable.children.length,2);
    assert.equal(nodes.listaVariablesReporte.children.length,1);
    await context.cargarSelectorVariables(); assert.equal(count,2);
});

test('HTTP 500, JSON inválido, estructura inválida y catálogo vacío', async()=>{
    for (const response of [{ok:false,status:500},{ok:true,json:async()=>{throw Error('bad')}},ok({bad:true}),ok([])]) {
        const {context,nodes}=setup(async()=>response);
        await Promise.all([context.cargarSelectorVariables(),context.cargarVariablesReporte()]);
        if (Array.isArray(response.variables)) continue;
        if (nodes.selectVariable.children.length===1) assert.match(nodes.selectVariable.children[0].textContent,/Error/);
        else assert.match(nodes.selectVariable.children[1].textContent,/No hay variables/);
    }
});

test('timeout termina incluso si fetch no responde', async()=>{
    const {context,nodes}=setup(()=>new Promise(()=>{}), fn=>setTimeout(fn,1));
    await Promise.all([context.cargarSelectorVariables(),context.cargarVariablesReporte()]);
    assert.match(nodes.selectVariable.children[0].textContent,/Tiempo de espera/);
    assert.equal(typeof nodes.listaVariablesReporte.children[0].children[0].click,'function');
});

test('gráfica y Excel usan el período consultado y la variable seleccionada', async()=>{
    const source=fs.readFileSync('static/js/dashboard.js','utf8');
    const graph=source.slice(source.indexOf('let solicitudGraficaVariable'),source.indexOf('/* =========================\n   SELECTOR VARIABLE'));
    const excel=source.slice(source.indexOf('function obtenerVariablesSeleccionadasReporte'),source.indexOf('/* =========================\n   ÚLTIMOS VALORES'));
    const urls=[], alerts=[], charts=[];
    const range={inicio:1800000000,fin:1800003600};
    const select={value:'0',selectedIndex:0,options:[{dataset:{unitId:'100',gatewayId:'17',sourceType:'device',deviceId:'60'}}]};
    const title={innerText:''}; const win={location:{href:''}};
    const ctx={window:win,document:{querySelector:()=>({}),querySelectorAll:()=>[{value:'17|device|60|100'}],getElementById:id=>id==='tituloGrafica'?title:{getContext:()=>({})}},obtenerElementoPorIds:()=>select,obtenerRangoReporte:()=>range,obtenerRangoUnix:()=>range,URLSearchParams,alert:x=>alerts.push(x),destruirGraficaActual:()=>{},formatearHoraColombia:x=>String(x),Chart:function(_,c){charts.push(c)},fetch:async url=>{urls.push(url);return {ok:true,json:async()=>({serie:[{timestamp_utc:range.inicio+600,valor:12}]})}},console};
    vm.createContext(ctx);
    vm.runInContext("let graficaActual, chartPrincipal; let rangoSolarConsultado=obtenerRangoReporte(); let variablesDisponibles=[{gateway_id:17,device_id:'60',source_type:'device',variable:'EPImp',simbolo:'kWh'}];\n"+graph+'\n'+excel,ctx);
    await ctx.graficarVariableSeleccionada();
    assert.match(urls[0],/\/api\/serie\/100\?/); assert.match(urls[0],/inicio=1800000000/);
    assert.equal(charts.length,1); assert.match(title.innerText,/1800000600/);
    ctx.generarReporteExcelSeleccionadas();
    assert.match(win.location.href,/\/api\/reporte\/excel\?/); assert.match(win.location.href,/17\|device\|60\|100/);
    range.fin=range.inicio+86401; ctx.generarReporteExcelSeleccionadas();
    assert.match(alerts[0],/hasta un día/);
});

test('cambios rápidos 00:00 y 09:00 no dibujan una respuesta antigua', async()=>{
    const source=fs.readFileSync('static/js/dashboard.js','utf8');
    const graph=source.slice(source.indexOf('let solicitudGraficaVariable'),source.indexOf('/* =========================\n   SELECTOR VARIABLE'));
    const requests=[], resolvers=[], charts=[];
    const select={value:'0',selectedIndex:0,options:[{dataset:{unitId:'100',gatewayId:'17',sourceType:'device',deviceId:'60'}}]};
    const ctx={document:{querySelector:()=>({}),getElementById:id=>id==='tituloGrafica'?{}:{getContext:()=>({})}},obtenerElementoPorIds:()=>select,obtenerRangoReporte:()=>ctx.range,URLSearchParams,alert:()=>{},destruirGraficaActual:()=>{},formatearHoraColombia:String,Chart:function(_,c){charts.push(c)},fetch:url=>{requests.push(url);return new Promise(resolve=>resolvers.push(resolve));},console,range:{inicio:1796619600,fin:1796948100}};
    vm.createContext(ctx);
    vm.runInContext("let graficaActual, chartPrincipal; let rangoSolarConsultado=range; let variablesDisponibles=[{gateway_id:17,device_id:'60',source_type:'device',variable:'EPImp'}];\n"+graph+'\nfunction changeRange(v){rangoSolarConsultado=v;}',ctx);
    const first=ctx.graficarVariableSeleccionada();
    ctx.range={inicio:1796652000,fin:1796948100}; ctx.changeRange(ctx.range);
    const second=ctx.graficarVariableSeleccionada();
    const response=value=>({ok:true,json:async()=>({serie:[{timestamp_utc:1796700000,valor:value}]})});
    resolvers[1](response(2)); await second;
    resolvers[0](response(1)); await first;
    assert.match(requests[0],/inicio=1796619600/); assert.match(requests[1],/inicio=1796652000/);
    assert.equal(charts.length,1); assert.equal(charts[0].data.datasets[0].data[0].y,2);
});
