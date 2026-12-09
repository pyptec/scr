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
        fetch: async url => { calls++; return {ok: true, json: async () => url.endsWith('/latest')
            ? {signals: [], engine: {state: 'UNKNOWN', quality: 'NO_DATA'}} : {sessions: []}}; }};
    vm.createContext(ctx);
    vm.runInContext(fs.readFileSync('static/js/j1939_history.js', 'utf8'), ctx);
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(nodes.engineHistory.writes, 1);
    const before = calls;
    interval(); interval();
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(calls - before, 2);
    assert.equal(nodes.engineHistory.writes, 1);
    assert.equal(nodes.engineLatest.writes, 1);
});
