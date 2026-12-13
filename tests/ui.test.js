'use strict';

// Exercise the inline UI script with a tiny fake DOM and a mocked JSON API.
// No browser, network, or generated preview is required.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const source = html.split('<script>')[1].split('</script>')[0];

function control(tag = 'div') {
  return {
    tagName: tag, value: '', textContent: '', className: '', type: '', hidden: false,
    disabled: false, dataset: {}, children: [], handlers: {}, readyState: 0,
    style: {}, isConnected: true,
    setAttribute(name, value) { this[name] = String(value); },
    removeAttribute(name) { delete this[name]; },
    getAttribute(name) { return this[name] ?? null; },
    setCustomValidity() {},
    append(...children) { this.children.push(...children); },
    replaceChildren(...children) { this.children = children; },
    addEventListener(type, handler) { this.handlers[type] = handler; },
    querySelector() { return null; },
    click() { this.handlers.click?.({ preventDefault() {} }); },
    focus() { this.handlers.focus?.({ preventDefault() {} }); },
    getBoundingClientRect() { return { top: 0, bottom: 1, height: 1 }; },
    play() { return Promise.resolve(); },
    pause() {}, load() {},
  };
}

function makeCalls() {
  return Array.from({ length: 6 }, (_, index) => ({
    id: `DEMO-${106 - index}`,
    date: `2026-12-${String(11 - Math.floor(index / 2)).padStart(2, '0')}`,
    at: `${String(16 - index).padStart(2, '0')}:20`,
    title: `Fictional call ${106 - index}`,
    phones: [`55555501${String(6 - index).padStart(2, '0')}`],
    direction: 'Inbound',
    duration: 3,
    hits: [0],
    segments: [
      { start: 0, end: 1, text: 'Use the main entrance.' },
      { start: 1, end: 2, text: 'The elevator is on the left.' },
      { start: 2, end: 3, text: 'Thank you for the directions.' },
    ],
  }));
}

function loadUi({ initialize = true } = {}) {
  const elements = new Map();
  const urls = [];
  const querySelector = selector => {
    if (!elements.has(selector)) elements.set(selector, control());
    return elements.get(selector);
  };
  const form = querySelector('#search');
  form.elements = { q: control('input'), from: control('input'), to: control('input'), status: control('select') };
  form.reportValidity = () => true;

  const calls = makeCalls();
  const fetch = async url => {
    urls.push(url);
    const parsed = new URL(url, 'http://localhost');
    const page = Number(parsed.searchParams.get('page'));
    const size = Number(parsed.searchParams.get('pageSize'));
    const start = (page - 1) * size;
    return {
      ok: true,
      json: async () => ({
        calls: calls.slice(start, start + size).map(call => ({ ...call })),
        total: calls.length,
        page,
        pageSize: size,
      }),
    };
  };
  let script = source;
  if (!initialize) script = script.replace(/\ninitialize\(\);\s*$/, '\n');
  const context = vm.createContext({
    URLSearchParams,
    fetch,
    location: { search: '' },
    document: { querySelector, createElement: control },
    setTimeout,
    setImmediate,
    requestAnimationFrame: callback => callback(),
    getComputedStyle: () => ({ position: 'static' }),
    window: { innerHeight: 800, scrollBy() {} },
    console,
  });
  vm.runInContext(script, context);
  return { context, elements, form, querySelector, urls };
}

function settle() {
  return new Promise(resolve => setImmediate(resolve));
}

test('inline script keeps one script and no external URLs', () => {
  assert.equal((html.match(/<script\b/g) || []).length, 1);
  assert.doesNotMatch(html, /https?:\/\//);
  assert.match(html, /--cr-/);
});

test('day validation accepts calendar dates only', () => {
  const { context } = loadUi({ initialize: false });
  assert.equal(vm.runInContext("isDay('2024-02-29')", context), true);
  assert.equal(vm.runInContext("isDay('2026-02-29')", context), false);
  assert.equal(vm.runInContext("isDay('2026-2-01')", context), false);
  assert.equal(vm.runInContext("isDay('0000-01-01')", context), false);
});

test('pagination request includes submitted filters and page size', () => {
  const { context } = loadUi({ initialize: false });
  const query = vm.runInContext(
    "pageParams({q:'main entrance',from:'2026-12-10',to:'',status:'ready'},2).toString()",
    context,
  );
  assert.equal(query, 'q=main+entrance&from=2026-12-10&to=&status=ready&page=2&pageSize=5');
});

test('first page renders five rows and next page requests page 2', async () => {
  const ui = loadUi();
  await settle();
  await settle();
  assert.equal(ui.urls.length, 1);
  const first = new URL(ui.urls[0], 'http://localhost');
  assert.equal(first.pathname, '/api/calls');
  assert.equal(first.searchParams.get('page'), '1');
  assert.equal(first.searchParams.get('pageSize'), '5');
  assert.equal(ui.querySelector('#count').textContent, '1–5 of 6 calls');
  assert.equal(ui.querySelector('#page-number').textContent, 'Page 1 of 2');
  assert.equal(ui.querySelector('#prev-page').disabled, true);
  assert.equal(ui.querySelector('#next-page').disabled, false);

  ui.querySelector('#next-page').click();
  await settle();
  await settle();
  assert.equal(ui.urls.length, 2);
  const second = new URL(ui.urls[1], 'http://localhost');
  assert.equal(second.searchParams.get('page'), '2');
  assert.equal(ui.querySelector('#count').textContent, '6–6 of 6 calls');
  assert.equal(ui.querySelector('#page-number').textContent, 'Page 2 of 2');
  assert.equal(ui.querySelector('#prev-page').disabled, false);
  assert.equal(ui.querySelector('#next-page').disabled, true);
});
