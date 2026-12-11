const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function fixture(options={}) {
    const source = fs.readFileSync('static/js/dashboard.js','utf8');
    const code = source.slice(source.indexOf('let solicitudGraficaVariable'),source.indexOf('/* =========================\n   SELECTOR VARIABLE'));
    const range = {inicio:1796619600,fin:1796706000}, charts=[], calls=[];
    const solar = {ramas:[{gateway_id:17,device_id:60},{gateway_id:17,device_id:61}],politica:{max_gap_s:1200},potencia_total_serie_kw:[{timestamp_utc:range.inicio+10,valor:7}],visualizacion:{modo:'seleccion_extremos'}};
    const catalog=[];
    for (const branch of solar.ramas) for (const id of [7,8,9,10,11,12,61,70,71,72,73]) if (!(options.missing && options.missing(branch.device_id,id))) catalog.push({gateway_id:17,device_id:String(branch.device_id),source_type:'device',unit_id:id});
    const status={textContent:''}, title={textContent:''}, canvas={getContext:()=>({})};
    const ctx={window:{solarDatosConsultados:solar},document:{getElementById:id=>id==='estadoGraficaRapida'?status:id==='tituloGrafica'?title:canvas},obtenerRangoReporte:()=>range,obtenerCatalogoVariables:async()=>catalog,URLSearchParams,AbortController,setTimeout,clearTimeout,alert:()=>{},destruirGraficaActual:()=>{},formatearHoraColombia:String,Chart:function(_,config){charts.push(config)},console,fetch:async url=>{calls.push(url);const params=new URL(url,'http://test').searchParams;const series={};for(const id of params.get('ids').split(',')){series[id]=options.empty?[]:[{timestamp_utc:range.inicio+10,valor:1},{timestamp_utc:range.inicio+2500,valor:2}];if(options.truncate) series[id]=Array.from({length:1000},(_,n)=>({timestamp_utc:range.inicio+n,valor:n}));}return {ok:true,json:async()=>({series})};},range};
    vm.createContext(ctx); vm.runInContext('let rangoSolarConsultado=range, graficaActual, chartPrincipal;\n'+code+'\nfunction cambiarRango(v){rangoSolarConsultado=v;}',ctx);
    return {ctx,charts,calls,status,title,solar,range};
}

test('cuatro accesos consultan ambos medidores, unidades y leyendas',async()=>{
    for (const [kind,ids,unit,count] of [['corrientes','10,11,12','A',6],['voltajes','7,8,9','V',6],['potencia','61','kW',3],['factor','70,71,72,73','sin unidad',8]]) {
        const f=fixture(); await f.ctx.mostrarGraficaRapida(kind);
        assert.equal(f.calls.length,2,kind);
        for (const url of f.calls) { const q=new URL(url,'http://test').searchParams; assert.equal(q.get('ids'),ids); assert.equal(q.get('inicio'),String(f.range.inicio)); assert.equal(q.get('fin'),String(f.range.fin)); }
        const data=f.charts[0].data.datasets;
        assert.equal(data.length,count,kind); assert.match(data[0].label,/ME337-1/); assert.ok(data.some(d=>d.label.includes('ME337-2')));
        assert.match(f.title.textContent,new RegExp(unit));
        assert.ok(data[0].data.some(p=>p.y===null),'laguna sin conexión');
        if(kind==='potencia') assert.ok(data.some(d=>d.label.includes('Total · muestras comparables')));
    }
});

test('ausencia parcial y límite de muestras son visibles',async()=>{
    const f=fixture({missing:(device,id)=>device===61 && id===12,truncate:true});
    await f.ctx.mostrarGraficaRapida('corrientes');
    assert.equal(f.charts[0].data.datasets.length,5);
    assert.match(f.status.textContent,/ME337-2 L3/);
    assert.match(f.status.textContent,/primeras 1000 muestras/);
});

test('ausencia completa no crea curvas ni eje temporal falso',async()=>{
    const f=fixture({missing:()=>true}); await f.ctx.mostrarGraficaRapida('factor');
    assert.equal(f.calls.length,0); assert.equal(f.charts[0].data.datasets.length,0);
    assert.equal(f.charts[0].options.scales.x.display,false);
    assert.match(f.status.textContent,/Cobertura parcial o ausente/);
});

test('filtra fin exclusivo y valores nulos, preserva cortes',()=>{
    const f=fixture(); const p=f.ctx.puntosElectricos([{timestamp_utc:null,valor:4},{timestamp_utc:f.range.inicio+10,valor:1},{timestamp_utc:f.range.inicio+2500,valor:null},{timestamp_utc:f.range.fin,valor:9}],f.range,1200);
    assert.equal(p.length,3); assert.equal(p[1].y,null); assert.equal(p[2].y,null); assert.ok(p.every(x=>x.x<f.range.fin));
});
