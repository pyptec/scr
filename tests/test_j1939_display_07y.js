const assert = require('assert');
const elements = Object.fromEntries(['engineLatest','engineHistory','engineLastSession','engineDetail','engineMore'].map(id => [id,{innerHTML:'',textContent:'',addEventListener(){},querySelectorAll(){return []}}]));
global.document = {getElementById: id => elements[id] || null}; global.setInterval=()=>0;
const item = {session_id:'s',observed_from_utc:'2032-04-01T12:00:00Z',started_at_utc:null,ended_at_utc:null,status:'INDETERMINADA',verified_seconds:125,observation_gaps:[],warnings:[],evidence:[],hourmeter_observations:{estimated_delta:0.5,continuity:'CONTINUIDAD_NO_DETERMINADA'},external_reports:[{source:'synthetic maintenance',previous_hours:100,posterior_hours:100.5,reported_start_utc:null,start_precision:'unknown',registered_at_utc:'2032-04-01T13:00:00Z'}],external_reported_delta:0.5};
global.fetch=async url=>({ok:true,json:async()=>url.endsWith('/latest')?{signals:[],engine:{state:'UNKNOWN',observationQuotaReached:true}}:url.includes('?')?{sessions:[item]}:item});
require('../static/js/j1939_history.js');
setTimeout(()=>{assert(elements.engineLatest.innerHTML.includes('CUOTA ALCANZADA'));assert(elements.engineHistory.innerHTML.includes('Reportado: 0.5 h (30 minutos)'));assert(elements.engineLastSession.textContent.includes('2 minutos 5 segundos'));console.log('PASS: informe externo, duración y cuota');},50);
