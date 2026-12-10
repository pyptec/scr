const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');

test('generación provisional usa intervalo común y tarifa positiva',()=>{
    const ids=['solarTarifa','solarTarifaEstado','solarTarifaRestablecer','solarCsv','solarExcel','solarV29','solarV30','solarVT','solarEconomic'];
    const el=Object.fromEntries(ids.map(id=>[id,{value:'',textContent:'',disabled:false,dataset:{},handlers:{},addEventListener(n,f){this.handlers[n]=f}}]));
    el.solarTarifa.dataset.default='863.61'; const window={};
    const ctx={window,document:{getElementById:id=>el[id]},localStorage:{getItem:()=>null,setItem:()=>{}},Chart:function(){this.destroy=()=>{}},Intl,Date,BigInt,Number,String};
    vm.createContext(ctx); vm.runInContext(fs.readFileSync('static/js/solar_economico.js','utf8'),ctx);
    const common={'60':{kwh:62,quality:'discontinuidad_metrologica_incierta'},'61':{kwh:115,quality:'discontinuidad_metrologica_incierta'}};
    const data={dispositivos:{'60':{generacion_periodo:{kwh:70,quality:'discontinuidad_metrologica_incierta'}},'61':{generacion_periodo:{kwh:120,quality:'discontinuidad_metrologica_incierta'}}},generacion_comun_por_rama:common,generacion_total_kwh:{valor:177,quality:'discontinuidad_metrologica_incierta'},generacion_serie_kwh:[]};
    window.solarEconomico.setData(data);
    assert.equal(el.solarV29.textContent,'COP 53.543,82');
    assert.equal(el.solarVT.textContent,'COP 152.858,97');
    el.solarTarifa.value='0'; el.solarTarifa.handlers.input(); assert.match(el.solarVT.textContent,/^Sin datos/);
    el.solarTarifa.value='-1'; el.solarTarifa.handlers.input(); assert.match(el.solarVT.textContent,/^Sin datos/);
    el.solarTarifa.value='863,61'; el.solarTarifa.handlers.input(); common['60'].quality='salto_anomalo'; window.solarEconomico.setData(data); assert.match(el.solarVT.textContent,/^Sin datos/);
});

test('referencia parcial y fecha vacía sin epoch',()=>{
    const ids=['solarTarifa','solarTarifaEstado','solarTarifaRestablecer','solarCsv','solarExcel','solarV29','solarV30','solarVT','solarEconomic'];
    const el=Object.fromEntries(ids.map(id=>[id,{value:'',textContent:'',disabled:false,dataset:{},handlers:{},addEventListener(n,f){this.handlers[n]=f}}]));
    el.solarTarifa.dataset.default='863.61'; const charts=[]; const window={};
    const ctx={window,document:{getElementById:id=>el[id]},localStorage:{getItem:()=>null,setItem:()=>{}},Chart:function(e,c){this.destroy=()=>{};charts.push(c)},Intl,Date,BigInt,Number,String};
    vm.createContext(ctx); vm.runInContext(fs.readFileSync('static/js/solar_economico.js','utf8'),ctx);
    const common={'60':{kwh:8,quality:'valido'},'61':{kwh:8.292,quality:'estimado'}};
    window.solarEconomico.setData({dispositivos:{'60':{generacion_periodo:common['60']},'61':{generacion_periodo:common['61']}},generacion_comun_por_rama:common,generacion_total_kwh:{valor:16.292,quality:'parcial'},generacion_serie_kwh:[{timestamp_utc:null,dispositivos_kwh:{'60':1,'61':2},total_kwh:3}]});
    assert.equal(el.solarVT.textContent,'COP 14.069,93');
    assert.equal(charts.at(-1).options.scales.x.display,false);
    assert.equal(charts.at(-1).options.plugins.title.display,true);
    assert.equal(charts.at(-1).data.datasets[0].data.length,0);
});

test('tarifa colombiana, cálculo, calidad, persistencia y restauración',()=>{
    const ids=['solarTarifa','solarTarifaEstado','solarTarifaRestablecer','solarCsv','solarExcel','solarV29','solarV30','solarVT','solarEconomic'];
    const el=Object.fromEntries(ids.map(id=>[id,{value:'',textContent:'',disabled:false,dataset:{},handlers:{},addEventListener(n,f){this.handlers[n]=f}}]));
    el.solarTarifa.dataset.default='863.61';
    const store={}; const charts=[]; const window={};
    const ctx={window,document:{getElementById:id=>el[id]},localStorage:{getItem:k=>store[k],setItem:(k,v)=>store[k]=v},Chart:function(e,c){this.destroy=()=>{};charts.push(c)},Intl,Date,BigInt,Number,String};
    vm.createContext(ctx); vm.runInContext(fs.readFileSync('static/js/solar_economico.js','utf8'),ctx);
    assert.equal(el.solarTarifa.value,'863,61');
    const data={dispositivos:{'29':{exportacion_periodo:{kwh:3.584}},'30':{exportacion_periodo:{kwh:2.096}}},exportacion_total_kwh:{valor:5.68},exportacion_serie_kwh:[{timestamp_utc:1,dispositivos_kwh:{'29':3.584,'30':null},total_kwh:null,quality:'insuficiente'}]};
    window.solarEconomico.setData(data);
    assert.equal(el.solarV29.textContent,'COP 3.095,18');
    assert.equal(el.solarV30.textContent,'COP 1.810,13');
    assert.equal(el.solarVT.textContent,'COP 4.905,30');
    assert.equal(charts.at(-1).data.datasets[1].data[0].y,null);
    el.solarTarifa.value='1.000,00'; el.solarTarifa.handlers.input();
    assert.equal(el.solarVT.textContent,'COP 5.680,00');
    assert.equal(window.solarEconomico.exportQuery(),'&economico=1&tarifa_cop_kwh=1000.00');
    assert.equal(store.samee_solar_tarifa_cop_kwh,'1000.00');
    for (const value of ['0,000001','863,123456','100000','100000,000000']) { el.solarTarifa.value=value; el.solarTarifa.handlers.input(); assert.equal(window.solarEconomico.valid(),true,value); }
    for (const value of ['100000,000001','100001','1,1234567','1e3','NaN']) { el.solarTarifa.value=value; el.solarTarifa.handlers.input(); assert.equal(window.solarEconomico.valid(),false,value); }
    el.solarTarifa.value='1'; el.solarTarifa.handlers.input(); data.exportacion_total_kwh.valor=100000000000; window.solarEconomico.setData(data); assert.equal(el.solarVT.textContent,'Fuera de rango monetario'); data.exportacion_total_kwh.valor=5.68;
    el.solarTarifa.value='0'; el.solarTarifa.handlers.input(); assert.equal(el.solarVT.textContent,'COP 0,00');
    el.solarTarifa.value='-1'; el.solarTarifa.handlers.input(); assert.equal(el.solarCsv.disabled,true); assert.equal(el.solarVT.textContent,'COP 0,00');
    el.solarTarifaRestablecer.handlers.click(); assert.equal(el.solarTarifa.value,'863,61'); assert.equal(el.solarVT.textContent,'COP 4.905,30');
    window.solarEconomico.clear(); assert.equal(el.solarVT.textContent,'Sin datos');
});

test('limites monetarios y acumulados conservan nulos y fuera de rango',()=>{
    const ids=['solarTarifa','solarTarifaEstado','solarTarifaRestablecer','solarCsv','solarExcel','solarV29','solarV30','solarVT','solarEconomic'];
    const el=Object.fromEntries(ids.map(id=>[id,{value:'',textContent:'',disabled:false,dataset:{},handlers:{},addEventListener(n,f){this.handlers[n]=f}}]));
    el.solarTarifa.dataset.default='863.61'; const charts=[]; const window={};
    const ctx={window,document:{getElementById:id=>el[id]},localStorage:{getItem:()=>null,setItem:()=>{}},Chart:function(e,c){this.destroy=()=>{};charts.push(c)},Intl,Date,BigInt,Number,String};
    vm.createContext(ctx); vm.runInContext(fs.readFileSync('static/js/solar_economico.js','utf8'),ctx);
    // Expected values independently rounded using Decimal ROUND_HALF_UP.
    const cases=[[null,0,'1','Sin datos',null],[0,0,'1','COP 0,00',0],[0.005,0,'1','COP 0,01',0.01],[99999999999.98,0,'1','COP 99.999.999.999,98',99999999999.98],[99999999999.99,0,'1','COP 99.999.999.999,99',99999999999.99],[100000000000,0,'1','Fuera de rango monetario',null],[50000000000,50000000000,'1','Fuera de rango monetario',null],[1,0,'0.000001','COP 0,00',0],[3.584,0,'863.61','COP 3.095,18',3095.18],[1,0,'100000','COP 100.000,00',100000]];
    for(const [a,b,rate,label,chartValue] of cases){
        el.solarTarifa.value=rate; el.solarTarifa.handlers.input(); const total=a===null?null:a+b;
        const data={dispositivos:{'29':{exportacion_periodo:{kwh:a}},'30':{exportacion_periodo:{kwh:b}}},exportacion_total_kwh:{valor:total},exportacion_serie_kwh:[{timestamp_utc:1600,dispositivos_kwh:{'29':a,'30':b},total_kwh:total,quality:a===null?'insuficiente':'valido'}]};
        window.solarEconomico.setData(data); assert.equal(el.solarVT.textContent,label); assert.equal(charts.at(-1).data.datasets[2].data[0].y,chartValue);
    }
});
test('serie acumulada cruza el limite sin alterar calidad ni energia',()=>{
    const ids=['solarTarifa','solarTarifaEstado','solarTarifaRestablecer','solarCsv','solarExcel','solarV29','solarV30','solarVT','solarEconomic'];
    const el=Object.fromEntries(ids.map(id=>[id,{value:'',textContent:'',disabled:false,dataset:{},handlers:{},addEventListener(n,f){this.handlers[n]=f}}]));
    el.solarTarifa.dataset.default='1'; const charts=[]; const window={};
    const ctx={window,document:{getElementById:id=>el[id]},localStorage:{getItem:()=>null,setItem:()=>{}},Chart:function(e,c){this.destroy=()=>{};charts.push(c)},Intl,Date,BigInt,Number,String};
    vm.createContext(ctx); vm.runInContext(fs.readFileSync('static/js/solar_economico.js','utf8'),ctx);
    const values=[99999999999.98,99999999999.99,100000000000];
    const data={dispositivos:{'29':{exportacion_periodo:{kwh:null,quality:'laguna'}},'30':{exportacion_periodo:{kwh:0,quality:'valido'}}},exportacion_total_kwh:{valor:0,quality:'parcial'},exportacion_serie_kwh:values.map((v,i)=>({timestamp_utc:1001+i,dispositivos_kwh:{'29':v,'30':0},total_kwh:v,quality:'estimado'}))};
    window.solarEconomico.setData(data);
    assert.equal(el.solarV29.textContent,'Sin datos'); assert.equal(el.solarV30.textContent,'COP 0,00'); assert.equal(el.solarVT.textContent,'COP 0,00');
    for(const index of [0,2]){const points=charts.at(-1).data.datasets[index].data; assert.deepEqual(Array.from(points,p=>p.y),[99999999999.98,99999999999.99,null]); assert.deepEqual(Array.from(points,p=>p.quality),['estimado','estimado','estimado']); assert.deepEqual(Array.from(points,p=>p.x),[1001,1002,1003]);}
    assert.deepEqual(data.exportacion_serie_kwh.map(p=>p.total_kwh),values);
});
test('matriz de calidad por ambas ramas conserva valores y participacion',()=>{
    const ids=['solarTarifa','solarTarifaEstado','solarTarifaRestablecer','solarCsv','solarExcel','solarV29','solarV30','solarVT','solarEconomic'];
    const el=Object.fromEntries(ids.map(id=>[id,{value:'',textContent:'',disabled:false,dataset:{},handlers:{},addEventListener(n,f){this.handlers[n]=f}}]));
    el.solarTarifa.dataset.default='1'; const charts=[]; const window={};
    const ctx={window,document:{getElementById:id=>el[id]},localStorage:{getItem:()=>null,setItem:()=>{}},Chart:function(e,c){this.destroy=()=>{};charts.push(c)},Intl,Date,BigInt,Number,String};
    vm.createContext(ctx); vm.runInContext(fs.readFileSync('static/js/solar_economico.js','utf8'),ctx);
    const cases=[
        ['ambas validas',2,'valido',3,'estimado',5,'completo',['COP 2,00','COP 3,00','COP 5,00']],
        ['ambas cero',0,'valido',0,'valido',0,'completo',['COP 0,00','COP 0,00','COP 0,00']],
        ['29 insuficiente',null,'insuficiente',3,'valido',3,'parcial',['Sin datos','COP 3,00','COP 3,00']],
        ['30 laguna',2,'valido',null,'laguna',2,'parcial',['COP 2,00','Sin datos','COP 2,00']],
        ['29 fuera de rango',100000000000,'valido',0,'valido',100000000000,'completo',['Fuera de rango monetario','COP 0,00','Fuera de rango monetario']],
        ['30 fuera de rango',0,'valido',100000000000,'valido',100000000000,'completo',['COP 0,00','Fuera de rango monetario','Fuera de rango monetario']]
    ];
    for(const [name,a,qa,b,qb,total,qt,labels] of cases){
        const data={dispositivos:{'29':{exportacion_periodo:{kwh:a,quality:qa}},'30':{exportacion_periodo:{kwh:b,quality:qb}}},exportacion_total_kwh:{valor:total,quality:qt},participacion_porcentaje:{'29':40,'30':60},exportacion_serie_kwh:[{timestamp_utc:1600,dispositivos_kwh:{'29':a,'30':b},total_kwh:total,quality:qt}]};
        const original=JSON.stringify(data); window.solarEconomico.setData(data);
        assert.deepEqual([el.solarV29.textContent,el.solarV30.textContent,el.solarVT.textContent],labels,name);
        assert.equal(JSON.stringify(data),original,name+' preserva datos');
        const datasets=charts.at(-1).data.datasets;
        for(const dataset of datasets){const point=dataset.data[0]; assert.equal(point.quality,qt,name); assert.ok(point.y===null||Number.isFinite(point.y),name);}
        assert.equal(datasets[0].data[0].y,a===null||a>99999999999.99?null:a,name);
        assert.equal(datasets[1].data[0].y,b===null||b>99999999999.99?null:b,name);
        assert.equal(datasets[2].data[0].y,total>99999999999.99?null:total,name);
    }
});
