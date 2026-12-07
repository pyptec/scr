/* Valoración local de energía ya consultada; no accede a SQLite. */
(() => {
    const input = document.getElementById('solarTarifa');
    if (!input) return;
    const status = document.getElementById('solarTarifaEstado');
    const key = 'samee_solar_tarifa_cop_kwh';
    const colors = ['#167eaa', '#ee9b24', '#133f61'];
    let data = null, chart = null, rate = null, inputValid = true;
    const maxRate = BigInt(input.dataset.max || '100000');
    const maxCents = BigInt(input.dataset.maxCentavos || '9999999999999');
    function parse(text) {
        text = String(text).trim();
        if (text.includes(',')) {
            if (!/^(?:\d{1,3}(?:\.\d{3})*|\d+),\d{1,6}$/.test(text)) return null;
            text = text.replace(/\./g, '').replace(',', '.');
        }
        if (!/^\d{1,10}(?:\.\d{1,6})?$/.test(text)) return null;
        const [whole, fraction=''] = text.split('.');
        if (BigInt(whole) * 1000000n + BigInt((fraction || '').padEnd(6, '0') || '0') > maxRate * 1000000n) return null;
        return BigInt(whole).toString() + (fraction ? '.' + fraction : '');
    }
    const defaultRate = parse(input.dataset.default);
    function cents(value) {
        if (value == null || rate === null) return null;
        const match = String(value).toLowerCase().match(/^(\d+)(?:\.(\d+))?(?:e([+-]?\d+))?$/);
        if (!match) return 'fuera_de_rango';
        const [pesos, decimal=''] = rate.split('.');
        const tariff = BigInt(pesos + decimal);
        const exponent = Number(match[3] || 0) - (match[2] || '').length - decimal.length;
        let numerator = BigInt(match[1] + (match[2] || '')) * tariff * 100n;
        let divisor = 1n;
        if (exponent >= 0) numerator *= 10n ** BigInt(exponent);
        else divisor = 10n ** BigInt(-exponent);
        const amount = (numerator + divisor / 2n) / divisor;
        return amount > maxCents ? 'fuera_de_rango' : amount;
    }

    function display(value) {
        const amount = cents(value);
        if (amount === null) return 'Sin datos';
        if (amount === 'fuera_de_rango') return 'Fuera de rango monetario';
        return `COP ${(amount / 100n).toLocaleString('es-CO')},${String(amount % 100n).padStart(2, '0')}`;
    }
    function draw() {
        const ids = data ? (data.ramas ? data.ramas.map(x => String(x.device_id)) : Object.keys(data.dispositivos)) : ['29','30'];
        const common = data && data.generacion_comun_por_rama || {};
        const provisional = !!(data && data.generacion_total_kwh && data.generacion_total_kwh.quality === 'discontinuidad_metrologica_incierta' && inputValid && rate !== null && Number(rate) > 0 && ids.every(id => common[id] && common[id].kwh != null && ['valido','estimado','discontinuidad_metrologica_incierta'].includes(common[id].quality)) && ids.some(id => common[id].quality === 'discontinuidad_metrologica_incierta'));
        const generationAllowed = !data || !data.generacion_total_kwh || data.generacion_total_kwh.quality === 'completo' || provisional;
        for (const [id, meter] of [['solarV29',ids[0]],['solarV30',ids[1]],['solarVT','total']]) {
            const period = !data ? null : meter === 'total' ? (data.generacion_total_kwh || data.exportacion_total_kwh) : (common[meter] || data.dispositivos[meter].generacion_periodo || data.dispositivos[meter].exportacion_periodo);
            const energy = !period || !generationAllowed || (data.generacion_total_kwh && meter !== 'total' && !['valido','estimado','discontinuidad_metrologica_incierta'].includes(period.quality)) ? null : (meter === 'total' ? period.valor : period.kwh);
            document.getElementById(id).textContent = display(energy);
        }
        if (chart) { chart.destroy(); chart = null; }
        if (!data || rate === null) return;
        const datasets = [...ids,'total'].map((meter,index) => ({
            label:['ME337-1','ME337-2','Total'][index],
            data:(data.generacion_serie_kwh || data.exportacion_serie_kwh).map(point => {
                const value = !generationAllowed ? null : (meter === 'total' ? point.total_kwh : point.dispositivos_kwh[meter]);
                const amount = cents(value);
                return {x:point.timestamp_utc, y:typeof amount === 'bigint' ? Number(amount)/100 : null, quality:point.quality};
            }), borderColor:colors[index], pointRadius:0, borderWidth:2, spanGaps:false
        }));
        chart = new Chart(document.getElementById('solarEconomic'), {
            type:'line', data:{datasets}, options:{
                responsive:true, maintainAspectRatio:false, animation:false, parsing:false, spanGaps:false,
                scales:{x:{type:'linear',ticks:{maxTicksLimit:6,callback:v=>new Date(v*1000).toLocaleString('es-CO',{timeZone:'America/Bogota'})}},y:{title:{display:true,text:'COP'}}},
                plugins:{tooltip:{callbacks:{title:items=>items.length?new Date(items[0].parsed.x*1000).toLocaleString('es-CO',{timeZone:'America/Bogota'}):'',afterLabel:item=>`Calidad: ${item.raw.quality}`}}}
            }
        });
    }
    function change(save=true) {
        const candidate = parse(input.value);
        inputValid = candidate !== null;
        if (inputValid) rate = candidate;
        status.textContent = !inputValid ? 'Tarifa inválida: use un valor entre 0 y 100000 con hasta 6 decimales; se conserva la última tarifa válida.' : `Tarifa aplicada: ${rate.replace('.', ',')} COP/kWh · preferencia local del navegador.`;
        if (save && inputValid) { try { localStorage.setItem(key, rate); } catch (_) {} }
        document.getElementById('solarCsv').disabled = document.getElementById('solarExcel').disabled = !data || !inputValid;
        draw();
    }
    let saved = null;
    try { saved = localStorage.getItem(key); } catch (_) {}
    input.value = (parse(saved || '') || defaultRate || '').replace('.', ',');
    input.addEventListener('input', () => change());
    document.getElementById('solarTarifaRestablecer').addEventListener('click', () => { input.value=(defaultRate || '').replace('.', ','); change(); });
    window.solarEconomico = {
        setData(value) { data = value; change(false); },
        clear() { data = null; change(false); },
        valid() { return inputValid; },
        query() { return !inputValid || rate === defaultRate ? '' : `&tarifa_cop_kwh=${encodeURIComponent(rate)}`; },
        exportQuery() { return `&economico=1${this.query()}`; }
    };
    change(false);
})();
