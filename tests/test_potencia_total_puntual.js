const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

test('resumen distingue pareja vigente, histórica y ausencia comparable', () => {
    const source=fs.readFileSync('static/js/solar_dashboard.js','utf8');
    const start=source.indexOf('    function resumenPotencia('), end=source.indexOf('    function draw(',start);
    assert.ok(start >= 0 && end > start);
    const nodes={resumenPotenciaTotal:{},resumenPotenciaDetalle:{}};
    const range={inicio:1000,fin:4000};
    const context={ $:id=>nodes[id], validTime:t=>typeof t==='number'&&Number.isFinite(t)&&t>0, fmt:v=>String(v), date:t=>`fecha-${t}`, range, Number, Math, Date, powerSummaryCache:null };
    vm.createContext(context); vm.runInContext(source.slice(start,end),context);
    const ids=['60','61'];
    const meters={'60':{potencia_timestamp_utc:2999,potencia_kw:30.3},'61':{potencia_timestamp_utc:3000,potencia_kw:38.6}};
    const data={potencia_referencia_utc:3000,politica:{max_age_s:1200,max_skew_s:120},potencia_total_kw:{quality:'completo'},ultima_potencia_comparable:{valor:68.9,timestamp_utc:3000,ramas:{'60':{valor:30.3,timestamp_utc:2999},'61':{valor:38.6,timestamp_utc:3000}}}};
    const render=()=>context.resumenPotencia(data,ids,meters);
    render(); assert.equal(nodes.resumenPotenciaTotal.textContent,'68.9 kW'); assert.match(nodes.resumenPotenciaDetalle.textContent,/Lectura actual/);
    data.potencia_referencia_utc=5000; data.potencia_total_kw.quality='sin_datos';
    render(); assert.match(nodes.resumenPotenciaTotal.textContent,/Última potencia registrada: 68.9 kW/); assert.match(nodes.resumenPotenciaDetalle.textContent,/no es actual/);
    delete data.ultima_potencia_comparable.ramas['61']; render(); assert.match(nodes.resumenPotenciaTotal.textContent,/Sin consolidado/);
    data.ultima_potencia_comparable.ramas['61']={valor:38.6,timestamp_utc:3500}; data.ultima_potencia_comparable.timestamp_utc=3500;
    render(); assert.match(nodes.resumenPotenciaTotal.textContent,/Sin consolidado/);
    data.ultima_potencia_comparable.ramas['61'].timestamp_utc=NaN; render(); assert.match(nodes.resumenPotenciaTotal.textContent,/Sin consolidado/);
    data.ultima_potencia_comparable.ramas['61'].timestamp_utc=6000; data.ultima_potencia_comparable.timestamp_utc=6000; render(); assert.match(nodes.resumenPotenciaTotal.textContent,/Sin consolidado/);
    data.ultima_potencia_comparable.ramas['61'].timestamp_utc=3000; data.ultima_potencia_comparable.timestamp_utc=3000;
    range.fin=2500; render(); assert.match(nodes.resumenPotenciaTotal.textContent,/Sin consolidado/);
    range.fin=4000; data.potencia_referencia_utc=3000; data.potencia_total_kw.quality='completo'; render(); assert.equal(nodes.resumenPotenciaTotal.textContent,'68.9 kW');
});

test('actualización acotada recupera la pareja y descarta respuestas obsoletas', async () => {
    const source=fs.readFileSync('static/js/solar_dashboard.js','utf8');
    const start=source.indexOf('    let powerRefreshBusy = false;'), end=source.indexOf('    setInterval(refreshSummaryPower',start);
    assert.ok(start>=0 && end>start);
    const now=Math.floor(Date.now()/1000), calls=[], renders=[];
    const range={inicio:now-86400,fin:now+60};
    let data={ramas:[{device_id:60},{device_id:61}],dispositivos:{60:{},61:{}},potencia_total_kw:{quality:'completo'}};
    const ctx={range,requestId:1,document:{hidden:false},$:()=>({}),Date,Math,Object,Array,powerSummaryCache:null,
        fetch:async url=>{calls.push(url);return {ok:true,json:async()=>data}},resumenPotencia:(d,ids)=>renders.push({d,ids})};
    vm.createContext(ctx); vm.runInContext(source.slice(start,end),ctx);
    await ctx.refreshSummaryPower();
    assert.equal(renders.length,1);
    const params=new URLSearchParams(calls[0].split('?')[1]);
    assert.ok(Number(params.get('fin'))<=now+2);
    assert.ok(Number(params.get('fin'))-Number(params.get('inicio'))<=2400);
    ctx.fetch=async()=>({ok:true,json:async()=>{ctx.requestId++; return data;}});
    await ctx.refreshSummaryPower(); assert.equal(renders.length,1);
    ctx.range={inicio:now-10000,fin:now-1300};
    await ctx.refreshSummaryPower(); assert.equal(renders.length,1);
});
