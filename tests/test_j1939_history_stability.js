'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');

test('historial idéntico conserva DOM y no solapa consultas', async () => {
    const nodes = {};
    for (const id of ['engineLatest', 'engineHistory', 'engineLastSession', 'engineDetail', 'engineMore']) {
        nodes[id] = {writes: 0, markup: '', textContent: '', addEventListener() {}, querySelectorAll() { return []; },
            set innerHTML(value) { this.writes++; this.markup = value; }, get innerHTML() { return this.markup; }};
    }
    let interval, calls = 0;
    const ctx = {document: {getElementById: id => nodes[id]}, setInterval: fn => { interval = fn; },
        fetch: async url => { calls++; return {ok: true, json: async () => url.endsWith('/status')
            ? {engineIntegration: {enabled: true}} : url.endsWith('/latest')
            ? {signals: [], engine: {state: 'UNKNOWN', quality: 'NO_DATA'}} : {sessions: []}}; }};
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync('static/js/j1939_history.js', 'utf8'), ctx);
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(nodes.engineHistory.writes, 1);
    const before = calls;
    interval(); interval();
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(calls - before, 3);
    assert.equal(nodes.engineHistory.writes, 1);
    assert.equal(nodes.engineLatest.writes, 1);
});

test('historial deshabilitado no consulta endpoints 503 y recupera al habilitarse', async () => {
    const nodes = {};
    for (const id of ['engineLatest', 'engineHistory', 'engineLastSession', 'engineDetail', 'engineMore'])
        nodes[id] = {innerHTML: '', textContent: '', addEventListener() {}, querySelectorAll() { return []; }};
    let interval, enabled = false; const calls = [];
    const ctx = {document: {getElementById: id => nodes[id]}, setInterval: fn => { interval = fn; },
        fetch: async url => { calls.push(url); return {ok: true, json: async () => url.endsWith('/status')
            ? {engineIntegration: {enabled}} : url.endsWith('/latest') ? {signals: [], engine: {}} : {sessions: []}}; }};
    vm.createContext(ctx); vm.runInContext(fs.readFileSync('static/js/j1939_history.js', 'utf8'), ctx);
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(nodes.engineLatest.textContent, 'Historial no habilitado');
    assert.deepEqual(calls, ['/api/j1939/status']);
    enabled = true; interval(); await new Promise(resolve => setImmediate(resolve));
    assert.ok(calls.includes('/api/j1939/engine/latest'));
});

test('error temporal del historial se informa y se reintenta', async () => {
    const nodes = {};
    for (const id of ['engineLatest', 'engineHistory', 'engineLastSession', 'engineDetail', 'engineMore'])
        nodes[id] = {innerHTML: '', textContent: '', addEventListener() {}, querySelectorAll() { return []; }};
    let interval, fail = true, latestCalls = 0;
    const ctx = {document: {getElementById: id => nodes[id]}, setInterval: fn => { interval = fn; },
        fetch: async url => { if (url.endsWith('/status')) return {ok: true, json: async () => ({engineIntegration: {enabled: true}})};
            if (url.endsWith('/latest')) { latestCalls++; if (fail) return {ok: false}; return {ok: true, json: async () => ({signals: [], engine: {}})}; }
            return {ok: true, json: async () => ({sessions: []})}; }};
    vm.createContext(ctx); vm.runInContext(fs.readFileSync('static/js/j1939_history.js', 'utf8'), ctx);
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(nodes.engineLatest.textContent, 'Historial o telemetría no disponible');
    fail = false; interval(); await new Promise(resolve => setImmediate(resolve));
    assert.equal(latestCalls, 2);
    assert.ok(nodes.engineLatest.innerHTML.includes('Estado del motor'));
});
