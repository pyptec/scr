const assert = require('assert');
const elements = Object.fromEntries(['engineLatest','engineHistory','engineLastSession','engineDetail','engineMore'].map(id => [id,{innerHTML:'',textContent:'',addEventListener(){},querySelectorAll(){return []}}]));
global.document={getElementById:id=>elements[id]||null};global.setInterval=()=>0;
const item={session_id:'s',observed_from_utc:'2032-01-01T00:00:00Z',status:'INDETERMINADA',verified_seconds:0,observation_gaps:[],warnings:[],evidence:[],hourmeter_observations:{estimated_delta:0.5,continuity:'CONTINUIDAD_NO_DETERMINADA'},external_reports:[],external_reported_delta:null};
global.fetch=async url=>({ok:true,json:async()=>url.endsWith('/latest')?{signals:[],engine:{state:'UNKNOWN'}}:url.includes('?')?{sessions:[item]}:item});
require('../static/js/j1939_history.js');
setTimeout(()=>{assert(elements.engineHistory.innerHTML.includes('Sin dato validado'));assert(elements.engineLastSession.innerHTML.includes('Estimado no verificado: 0.5 h (30 minutos)'));console.log('PASS: estimación no verificada');},50);
