import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import { API, JsxEmit, ModuleKind, ScriptTarget } from 'typescript/async';

// The archive's frontend source allowlist is index.tsx. Expose its actual helpers
// in the test compilation only; the Decky bundle keeps its default-only export.
const source = readFileSync(new URL('../src/index.tsx', import.meta.url), 'utf8');
const tsApi = new API();
const { outputText } = await tsApi.transpileModule(source + '\nexport { createFrontendCoordinator, clientStatus, historyPresence, ClientIndicator, ConnectionAddresses, Content };', {
  fileName: 'index.tsx',
  compilerOptions: { module: ModuleKind.CommonJS, jsx: JsxEmit.ReactJSX, target: ScriptTarget.ES2020 },
});
await tsApi.close();
function loadFrontend(realRequire, hooks = {}, rpc = {}) {
  const exports = {};
  new Function('require', 'exports', outputText)(name => {
    if (name === '@decky/api') return { definePlugin: define => define, callable: method => rpc[method] ?? (() => assert.fail(`Unexpected Decky RPC: ${method}`)) };
    if (name === '@decky/ui') {
      if (realRequire) return Object.fromEntries(['PanelSectionRow', 'PanelSection', 'ButtonItem', 'ToggleField'].map(key => [key, ({ children }) => children]));
      return { PanelSectionRow: 'row', PanelSection: 'section', ButtonItem: 'button', ToggleField: 'toggle' };
    }
    if (name === 'react-icons/fa') return {};
    if (realRequire) return realRequire(name);
    if (name === 'react/jsx-runtime') {
      const jsx = (type, props) => ({ type, props });
      return { Fragment: 'fragment', jsx, jsxs: jsx };
    }
    if (name === 'qrcode.react') return { QRCodeSVG: 'qr' };
    if (name === 'react') return hooks;
    assert.fail(`Unexpected import: ${name}`);
  }, exports);
  return exports;
}
const { createFrontendCoordinator, clientStatus, historyPresence, ClientIndicator, ConnectionAddresses } = loadFrontend();

function deferred() {
  let resolve, reject;
  const promise = new Promise((ok, fail) => { resolve = ok; reject = fail; });
  return { promise, resolve, reject };
}
const tick = () => new Promise(resolve => setImmediate(resolve));
const status = (mode = null, count = null) => ({
  status: mode ? 'running' : 'stopped', mode, error: null,
  history_persistence_available: true, history_warning: null,
  connection: { state: count ? 'connected' : 'waiting', client_type: count ? 'web' : null, label: null, ip: null, count },
});
const endpoint = (host, port = 8443, iface = 'wlan0') => ({
  host, port, interfaces: [iface], url: `https://${host.includes(':') ? `[${host}]` : host}:${port}`,
});
const address = (mode, ...endpoints) => ({ mode, endpoints: endpoints.length ? endpoints : [endpoint('192.0.2.1')] });
const ready = { phase: 'ready', error: null, retryable: false };
const setupError = { phase: 'error', error: 'Install failed', retryable: true };
const row = { key: 'web', client_type: 'web', label: 'Browser clients', online: true, count: 8, alias: '' };

function harness(overrides = {}, deadline) {
  let snapshot;
  const frames = [];
  const api = {
    getStatus: async () => status(), getDetails: async mode => address(mode),
    getHistory: async () => [], getDependencyStatus: async () => ready,
    retryDependency: async () => assert.fail('Unexpected retry RPC'), ...overrides,
  };
  const coordinator = createFrontendCoordinator(api, next => { snapshot = next; frames.push(next); }, deadline);
  const refresh = () => Promise.all([coordinator.refreshServer(), coordinator.refreshMaintenance()]);
  return { ...coordinator, refresh, frames, get state() { return snapshot; } };
}

test('slow pre-start status, history and setup cannot overwrite start; busy rejects duplicate actions', async () => {
  const oldStatus = deferred(), oldHistory = deferred(), oldSetup = deferred(), start = deferred();
  let statuses = 0, histories = 0, setups = 0, duplicateActions = 0;
  const h = harness({
    getStatus: () => ++statuses === 1 ? oldStatus.promise : Promise.resolve(status('web', 1)),
    getHistory: () => ++histories === 1 ? oldHistory.promise : Promise.resolve([row]),
    getDependencyStatus: () => ++setups === 1 ? oldSetup.promise : Promise.resolve(ready),
  });
  const oldPoll = h.refresh();
  await h.refresh();
  const started = h.action(() => start.promise);
  assert.equal(h.state.busy, true);
  await h.action(async () => { duplicateActions++; return status(); });
  await h.refresh();
  assert.deepEqual([statuses, histories, setups], [1, 1, 1]);
  assert.equal(duplicateActions, 0);
  start.resolve(status('web', 1));
  await started;
  assert.equal(h.state.busy, false);
  assert.equal(h.state.status.mode, 'web');
  assert.deepEqual(h.state.details, address('web'));
  assert.deepEqual(h.state.history, [row]);
  assert.deepEqual(h.state.dependency, ready);
  oldStatus.resolve(status());
  oldHistory.resolve([{ ...row, alias: 'Stale' }]);
  oldSetup.resolve(setupError);
  const last = h.state;
  await oldPoll;
  assert.equal(h.state, last);
});

test('delayed details and status cannot resurrect a stopped server, including rejected stale reads', async () => {
  const oldDetails = deferred(), oldStatus = deferred(), stop = deferred(), newStatus = deferred();
  let statuses = 0, details = 0;
  const h = harness({
    getStatus: () => [Promise.resolve(status('web', 2)), oldStatus.promise, newStatus.promise][statuses++],
    getDetails: () => { details++; return oldDetails.promise; },
  });
  await h.refresh();
  assert.equal(h.state.status.status, 'running');
  const oldPoll = h.refresh(); // A pending details RPC must not prevent a new status read.
  const stopped = h.action(() => stop.promise);
  assert.equal(h.state.busy, true);
  stop.resolve(status());
  await stopped;
  const currentPoll = h.refresh();
  oldStatus.reject(new Error('stale status transport failure'));
  oldDetails.resolve(address('web'));
  await oldPoll;
  await h.refresh(); // stale poll's finally did not unlock the newer poll
  assert.deepEqual([statuses, details], [3, 1]);
  assert.equal(h.state.status.status, 'stopped');
  assert.equal(h.state.details, null);
  assert.equal(h.state.error, null);
  newStatus.resolve(status());
  await currentPoll;
});

test('poll mode changes replace details without waiting for the old mode', async () => {
  const webAddress = deferred();
  let server = status('web');
  const h = harness({ getStatus: async () => server, getDetails: async mode => mode === 'web' ? webAddress.promise : address(mode) });
  await h.refresh();
  server = status('wifi');
  await h.refresh();
  assert.deepEqual(h.state.details, address('wifi'));
  webAddress.reject(new Error('old mode failure'));
  await tick();
  assert.deepEqual(h.state.details, address('wifi'));
  assert.equal(h.state.error, null);
});

test('a start result releases busy before details arrive, so Stop remains available', async () => {
  const pendingAddress = deferred();
  const h = harness({ getDetails: () => pendingAddress.promise });
  await h.action(async () => status('web'));
  assert.equal(h.state.busy, false);
  assert.equal(h.state.status.status, 'running');
  const stop = deferred();
  const stopping = h.action(() => stop.promise);
  assert.equal(h.state.busy, true);
  pendingAddress.resolve(address('web'));
  await tick();
  assert.equal(h.state.details, null);
  stop.resolve(status());
  await stopping;
  assert.equal(h.state.busy, false);
  assert.equal(h.state.status.status, 'stopped');
});

test('details failure removes the address, status failure removes live presence, and a good poll clears errors', async () => {
  let failDetails = false, failStatus = false;
  const h = harness({
    getStatus: async () => { if (failStatus) throw Error('status RPC failed'); return status('web', 1); },
    getDetails: async () => { if (failDetails) throw Error('details RPC failed'); return address('web'); },
    getHistory: async () => [row],
  });
  await h.refresh();
  assert.ok(h.state.details.endpoints[0].url);
  failDetails = true;
  await h.refresh();
  assert.equal(h.state.details, null);
  assert.match(h.state.error, /details RPC failed/);
  assert.equal(h.state.status.status, 'running');
  failDetails = false;
  await h.refresh();
  assert.equal(h.state.error, null);
  failStatus = true;
  await h.refresh();
  assert.equal(h.state.status, null);
  assert.equal(h.state.details, null);
  assert.match(h.state.error, /status RPC failed/);
  assert.equal(historyPresence(row, h.state.status), 'Unknown');
  failStatus = false;
  await h.refresh();
  assert.equal(h.state.error, null);
  assert.equal(historyPresence(row, h.state.status), 'Online');
  assert.equal(clientStatus(h.state.status, false).label, 'Connected');
  const unknown = { ...h.state.status, connection: { ...h.state.status.connection, state: 'unknown' } };
  assert.equal(historyPresence(row, unknown), 'Unknown');
  assert.equal(clientStatus(unknown, false).label, 'Connection error');
  assert.equal(clientStatus({ ...unknown, connection: { ...unknown.connection, state: 'connected', count: null } }, false).label, 'Connection error');
});

test('a valid null endpoint clears a previously verified address without alleging an RPC error', async () => {
  let endpoint = address('web');
  const h = harness({ getStatus: async () => status('web'), getDetails: async () => endpoint });
  await h.refresh();
  assert.ok(h.state.details?.endpoints[0].url);
  endpoint = null;
  await h.refresh();
  assert.equal(h.state.details, null);
  assert.equal(h.state.error, null);
  assert.equal(h.state.status.status, 'running');
});

function nodes(tree, type) {
  if (Array.isArray(tree)) return tree.flatMap(child => nodes(child, type));
  if (!tree || typeof tree !== 'object') return [];
  return [...(tree.type === type ? [tree.props] : []), ...nodes(tree.props?.children, type)];
}

function text(tree) {
  if (Array.isArray(tree)) return tree.map(text).join('');
  if (typeof tree === 'string' || typeof tree === 'number') return String(tree);
  return tree?.props ? text(tree.props.children) : '';
}

function indicator(status, busy = false) {
  const tree = ClientIndicator({ status, busy });
  const live = nodes(tree, 'div').find(props => props.role === 'status');
  const [dot] = nodes(live.children, 'span');
  assert.equal(dot['aria-hidden'], 'true');
  assert.equal(live['aria-atomic'], 'true');
  assert.match(text(tree), /Connected does not mean audio is audible/);
  assert.doesNotMatch(text(live.children), /audio is audible/);
  return [dot.style.color, text(live.children)];
}

for (const mode of ['wifi', 'web']) {
  test(`${mode}: waiting, confirmed connection, disconnect and reconnect update the visible indicator`, async () => {
    const native = { state: 'connected', client_type: 'native', label: 'Phone', ip: 'fd00::7', count: null };
    const connected = mode === 'wifi' ? { ...status(mode), connection: native } : status(mode, 2);
    const disconnected = { ...status(mode), connection: { ...status(mode).connection, state: 'disconnected' } };
    let server = status(mode);
    const h = harness({ getStatus: async () => server });
    assert.deepEqual(indicator(null), ['#ff9b94', '●Connection error']);
    const positive = 'Connected';
    for (const [next, color, label] of [
      [status(mode), '#ffca73', 'Waiting for connection'], [connected, '#80d89a', positive],
      [disconnected, '#aeb6bf', 'Disconnected'],
      [connected, '#80d89a', positive], [status(), '#aeb6bf', 'Disconnected'],
    ]) {
      server = next;
      await h.refreshServer();
      assert.deepEqual(indicator(h.state.status), [color, `●${label}`]);
    }
  });
}

test('invalid live telemetry, stop in flight, errors, and a fresh mount do not show green', () => {
  const connected = status('web', 1);
  for (const count of [0, -1, null, NaN, 0.1, '1']) {
    const stale = { ...connected, connection: { ...connected.connection, count } };
    assert.deepEqual(indicator(stale), ['#ff9b94', '●Connection error']);
  }
  assert.deepEqual(indicator({ ...connected, mode: 'wifi' }), ['#ff9b94', '●Connection error']);
  assert.deepEqual(indicator(connected, true), ['#ffca73', '●Stopping server…']);
  assert.deepEqual(indicator({ ...status(), status: 'error' }), ['#ff9b94', '●Connection error']);
  const { Content, ClientIndicator: FirstRow } = loadFrontend(undefined, {
    useState: initial => [initial, assert.fail], useRef: initial => ({ current: initial }), useEffect: () => {},
  });
  const rows = Content().props.children;
  assert.equal(rows[0].type, FirstRow);
  assert.equal(rows[0].props.status, null);
  assert.doesNotMatch(text(rows), /Diagnostics/);
});

test('both methods omit Diagnostics in stopped, running, busy and error states while keeping the top indicator', () => {
  for (const mode of ['wifi', 'web']) {
    for (const [server, busy] of [[status(), false], [status(mode, 1), false],
      [status(mode, 1), true], [{ ...status(), status: 'error' }, false]]) {
      const { Content, ClientIndicator: FirstRow } = loadFrontend(undefined, {
        useState: initial => [initial && typeof initial === 'object' && 'history' in initial
          ? { ...initial, status: server, busy, dependency: ready }
          : initial === null ? mode : initial, assert.fail],
        useRef: initial => ({ current: initial }), useEffect: () => {},
      });
      const tree = Content();
      assert.equal(tree.props.children[0].type, FirstRow);
      assert.equal(tree.props.children[0].props.status, server);
      assert.equal(tree.props.children[0].props.busy, busy);
      assert.doesNotMatch(text(tree), /Diagnostics|Server process:|Client telemetry:/);
      assert.ok(nodes(tree, 'button').every(button => !/Diagnostics/.test(text(button.children))));
    }
  }
});

test('both modes start after selection alone; setup and optional history still gate only their own actions', async t => {
  const previousWindow = Object.getOwnPropertyDescriptor(globalThis, 'window');
  Object.defineProperty(globalThis, 'window', { configurable: true, value: { setInterval: () => 1, clearInterval: () => {} } });
  t.after(() => previousWindow ? Object.defineProperty(globalThis, 'window', previousWindow) : delete globalThis.window);
  for (const [mode, label] of [['wifi', 'MicYou app'], ['web', 'Phone browser']]) {
    const startLabel = 'Start server';
    let cursor = 0, mount = true, cleanup, running = null, setup = { ...ready, phase: 'preparing' };
    const state = [], ref = { current: null }, calls = [];
    const { Content } = loadFrontend(undefined, {
      useState: initial => {
        const i = cursor++;
        if (mount) state[i] = initial;
        return [state[i], next => { state[i] = typeof next === 'function' ? next(state[i]) : next; }];
      },
      useRef: () => ref,
      useEffect: run => { if (mount) cleanup = run(); },
    }, {
      get_status: async () => status(running), get_connection_details: async () => address(mode),
      get_client_history: async () => [], get_dependency_status: async () => setup,
      start_server: async (...args) => { calls.push(args); running = mode; return status(mode); },
      stop_server: async () => { running = null; return status(); },
    });
    const render = () => { cursor = 0; const tree = Content(); mount = false; return tree; };
    const button = (tree, label) => nodes(tree, 'button').find(props => text(props.children) === label);
    try {
      render(); await tick();
      button(render(), label).onClick();
      const preparing = button(render(), 'MicYou setup required');
      assert.equal(preparing.disabled, true);
      preparing.onClick(); // Handler must also reject the action.
      assert.deepEqual(calls, []);
      setup = ready; await ref.current.refreshMaintenance();
      const chosen = render();
      const toggles = nodes(chosen, 'toggle');
      assert.deepEqual(toggles.map(({ label, checked }) => [label, checked]), [['Save client history for this session', false]]);
      assert.match(text(chosen), /Use only on trusted local networks\. Connections are not authenticated\./);
      assert.doesNotMatch(text(chosen), /I am on a trusted network/i);
      assert.doesNotMatch(text(chosen), /Diagnostics|Start MicYou app|Start Phone browser/);
      const start = button(chosen, startLabel);
      assert.equal(start.disabled, false);
      start.onClick(); await tick();
      assert.deepEqual(calls, [[mode, false]]);
      button(render(), 'Stop server').onClick(); await tick();
      nodes(render(), 'toggle')[0].onChange(true);
      button(render(), startLabel).onClick(); await tick();
      button(render(), 'Stop server').onClick(); await tick();
      assert.deepEqual(calls, [[mode, false], [mode, true]]);
      assert.equal(nodes(render(), 'toggle')[0].checked, false);
    } finally { cleanup(); }
  }
});

test('mounted status poll runs at 1s independently of 2s address, setup and history maintenance', async t => {
  const counts = { status: 0, details: 0, history: 0, dependency: 0 };
  const intervals = new Map();
  const fakeWindow = {
    setInterval: (fn, delay) => { intervals.set(delay, fn); return delay; },
    clearInterval: id => intervals.delete(id),
  };
  const previousWindow = Object.getOwnPropertyDescriptor(globalThis, 'window');
  Object.defineProperty(globalThis, 'window', { configurable: true, value: fakeWindow });
  t.after(() => previousWindow ? Object.defineProperty(globalThis, 'window', previousWindow) : delete globalThis.window);
  let cleanup;
  const { Content } = loadFrontend(undefined, {
    useState: initial => [initial, () => {}], useRef: initial => ({ current: initial }), useEffect: run => { cleanup = run(); },
  }, {
    get_status: async () => { counts.status++; return status('web', 1); },
    get_connection_details: async () => { counts.details++; return address('web'); },
    get_client_history: async () => { counts.history++; return []; },
    get_dependency_status: async () => { counts.dependency++; return ready; },
  });
  Content();
  await tick();
  assert.deepEqual(counts, { status: 1, details: 1, history: 1, dependency: 1 });
  await intervals.get(1000)();
  await intervals.get(1000)();
  assert.deepEqual(counts, { status: 3, details: 1, history: 1, dependency: 1 });
  await intervals.get(2000)();
  assert.deepEqual(counts, { status: 3, details: 2, history: 2, dependency: 2 });
  cleanup();
  assert.equal(intervals.size, 0);
});

test('expired status and address reads clear stale data without piling up RPCs or accepting late results', async () => {
  const lateStatus = deferred(), lateAddress = deferred();
  let statuses = 0, addresses = 0;
  const connected = status('web', 1);
  const h = harness({
    getStatus: () => ++statuses === 2 ? lateStatus.promise : Promise.resolve(connected),
    getDetails: () => ++addresses === 2 ? lateAddress.promise : Promise.resolve(address('web')),
  }, 10);
  await h.refresh();
  assert.deepEqual(indicator(h.state.status), ['#80d89a', '●Connected']);
  const maintenance = h.refreshMaintenance();
  await new Promise(resolve => setTimeout(resolve, 20));
  await h.refreshMaintenance();
  assert.equal(addresses, 2);
  assert.equal(h.state.details, null);
  assert.match(h.state.error, /address check timed out/);
  lateAddress.resolve(address('web', endpoint('192.0.2.7')));
  await maintenance;
  assert.equal(h.state.details, null);

  const statusPoll = h.refreshServer();
  await new Promise(resolve => setTimeout(resolve, 20));
  await h.refreshServer();
  assert.equal(statuses, 2);
  assert.deepEqual(indicator(h.state.status), ['#ff9b94', '●Connection error']);
  assert.equal(h.state.details, null);
  lateStatus.resolve(connected);
  await statusPoll;
  assert.equal(h.state.status, null);
  await h.refreshServer();
  assert.deepEqual(indicator(h.state.status), ['#80d89a', '●Connected']);
  assert.deepEqual(h.state.details, address('web'));
});

test('connection guidance and QR accessibility use the public names without changing transport values', () => {
  const native = ConnectionAddresses({ mode: 'wifi', details: address('wifi') });
  const browser = ConnectionAddresses({ mode: 'web', details: address('web') });
  const missing = ConnectionAddresses({ mode: 'web', details: null });
  assert.equal(text(nodes(native, 'b')[0].children), 'MicYou app');
  for (const tree of [browser, missing]) {
    assert.equal(text(nodes(tree, 'b')[0].children), 'Phone browser');
    assert.doesNotMatch(text(tree), /MicYou app \/ Wi-Fi|Phone browser \/ Web/);
  }
  assert.match(text(missing), /or use MicYou app\./);
  const [qr] = nodes(browser, 'qr');
  assert.equal(qr.title, 'QR code for Phone browser');
  assert.equal(qr['aria-label'], qr.title);
  assert.equal(qr.value, 'https://192.0.2.1:8443/?lang=en');
  assert.match(text(browser), /https:\/\/192\.0\.2\.1:8443\/\?lang=en/);
  assert.match(text(browser), /This QR code is for Phone browser, not MicYou app\./);
});

test('history presentation uses Phone browser while preserving stored records and custom aliases', () => {
  const original = JSON.stringify(row);
  const render = historyRow => loadFrontend(undefined, {
    useState: initial => [initial && typeof initial === 'object' && 'history' in initial
      ? { ...initial, status: status('web', 2), history: [historyRow], dependency: ready } : initial, assert.fail],
    useRef: initial => ({ current: initial }), useEffect: () => {},
  }).Content();
  assert.match(text(render(row)), /Phone browser clients/);
  assert.match(text(render({ ...row, alias: 'My phone' })), /My phone/);
  assert.doesNotMatch(text(render({ ...row, alias: 'My phone' })), /Phone browser clients/);
  assert.equal(JSON.stringify(row), original);
});

test('one verified Web address renders automatically; address, port and stop changes never reuse an old QR', async () => {
  const first = endpoint('192.0.2.4');
  let details = address('web', first);
  const h = harness({ getStatus: async () => status('web'), getDetails: async () => details });
  const render = () => h.state.status?.status === 'running' && !h.state.busy && ConnectionAddresses({
    mode: 'web', details: h.state.details,
  });
  const qr = () => nodes(render(), 'qr').map(props => props.value);
  await h.refresh();
  assert.deepEqual(qr(), [`${first.url}/?lang=en`]);
  assert.deepEqual(nodes(render(), 'button'), []);

  const changedAddress = endpoint('192.0.2.5', 9443);
  details = address('web', changedAddress);
  await h.refresh();
  assert.deepEqual(qr(), [`${changedAddress.url}/?lang=en`]);
  assert.doesNotMatch(JSON.stringify(render()), /192\.0\.2\.4/);

  details = { mode: 'web', endpoints: [] };
  await h.refresh();
  assert.deepEqual(qr(), []);
  assert.doesNotMatch(JSON.stringify(render()), /192\.0\.2\.5/);
  details = address('web', changedAddress);
  await h.refresh();
  assert.deepEqual(qr(), [`${changedAddress.url}/?lang=en`]);
  const stop = deferred();
  const stopping = h.action(() => stop.promise);
  assert.deepEqual(qr(), []);
  stop.resolve(status());
  await stopping;
  assert.deepEqual(qr(), []);
  assert.equal(h.state.details, null);
});

test('Web fails closed on absent, ambiguous, IPv6 or inconsistent data; Wi-Fi keeps discovery without lists', () => {
  const wifi = endpoint('192.0.2.4');
  const ipv6 = endpoint('fd00::7');
  const render = (mode, details) => ConnectionAddresses({ mode, details });
  const [qr] = nodes(render('web', address('web', wifi)), 'qr');
  assert.equal(qr.value, `${wifi.url}/?lang=en`);
  assert.equal(qr.marginSize, 4);
  assert.equal(qr.style.width, '100%');
  for (const details of [null, { mode: 'web', endpoints: [] }, address('web', wifi, ipv6), address('web', ipv6),
    address('web', endpoint('192.0.2.256')), address('web', endpoint('192.0.2.4', 65536)),
    address('web', { ...wifi, url: 'http://192.0.2.4:8443' }), address('web', { ...wifi, url: 'https://192.0.2.4:9443' }),
    address('wifi', wifi)]) {
    const tree = render('web', details);
    assert.deepEqual(nodes(tree, 'qr'), []);
    assert.deepEqual(nodes(tree, 'button'), []);
    assert.match(JSON.stringify(tree), /No verified IPv4 address is available/);
    assert.doesNotMatch(JSON.stringify(tree), /192\.0\.2\.|fd00::7|wlan0/);
  }
  const manual = render('wifi', address('wifi', wifi, ipv6));
  assert.match(JSON.stringify(manual), /discovery.*Manual host: .*192\.0\.2\.4.*Port: .*8443/);
  for (const details of [null, address('wifi', ipv6), address('wifi', wifi, endpoint('192.0.2.5'))]) {
    const tree = render('wifi', details);
    assert.deepEqual(nodes(tree, 'qr'), []);
    assert.match(JSON.stringify(tree), /use discovery/);
    assert.doesNotMatch(JSON.stringify(tree), /Manual host|fd00::7|192\.0\.2\.4|wlan0/);
  }
});

// Set QR_TEST_ROOT to an isolated npm prefix with react@19.3.1,
// react-dom@19.3.1, qrcode.react@4.2.0 and @resvg/resvg-js. Set PYTHON to
// an interpreter with OpenCV (cv2), and enable with env -u PYTHONPATH DECODE_WEB_QR=1.
test('actual rendered Web SVG has a quiet zone and optically decodes to the exact IPv4 HTTPS URL', {
  skip: process.env.DECODE_WEB_QR !== '1',
}, () => {
  assert.ok(process.env.QR_TEST_ROOT, 'Set QR_TEST_ROOT to the isolated npm prefix');
  const require = createRequire(resolve(process.env.QR_TEST_ROOT, 'package.json'));
  assert.equal(require('react/package.json').version, '19.3.1');
  assert.equal(require('react-dom/package.json').version, '19.3.1');
  const real = loadFrontend(require);
  const { createElement } = require('react');
  const { renderToStaticMarkup } = require('react-dom/server');
  const { Resvg } = require('@resvg/resvg-js');
  for (const chosen of [endpoint('192.0.2.4', 9443), endpoint('203.0.113.201', 65535)]) {
    const markup = renderToStaticMarkup(createElement(real.ConnectionAddresses, {
      mode: 'web', details: address('web', chosen),
    }));
    const svgs = markup.match(/<svg\b.+?<\/svg>/gs);
    assert.equal(svgs?.length, 1);
    const [svg] = svgs;
    assert.ok(markup.slice(markup.indexOf('</svg>') + 6).includes(`<div>${chosen.url}/?lang=en</div>`));
    // The address and the SVG are checked independently.
    const [, dimension] = svg.match(/viewBox="0 0 (\d+) \1"/);
    // Sample at the displayed size, a narrow panel width, and 8 pixels per module.
    for (const size of [176, 128, Number(dimension) * 8]) {
      const png = new Resvg(svg, { fitTo: { mode: 'width', value: size } }).render().asPng();
      const result = spawnSync(process.env.PYTHON || 'python3', ['-c', `
import sys, cv2, numpy as np
image = cv2.imdecode(np.frombuffer(sys.stdin.buffer.read(), np.uint8), cv2.IMREAD_GRAYSCALE)
if image.shape[0] == int(sys.argv[1]) * 8:
    assert np.all(image[:32, :] == 255) and np.all(image[-32:, :] == 255)
    assert np.all(image[:, :32] == 255) and np.all(image[:, -32:] == 255)
    assert image[36, 36] == 0  # finder starts after those four modules
print(cv2.QRCodeDetector().detectAndDecode(image)[0])
`, dimension], { input: png, encoding: 'utf8' });
      assert.ifError(result.error);
      assert.equal(result.status, 0, result.stderr);
      assert.equal(result.stdout.trim(), `${chosen.url}/?lang=en`);
    }
  }
});

test('failed action clears busy; poll recovery clears transport error without masking a backend error', async () => {
  const backendError = { ...status(), status: 'error', error: 'Server exited' };
  const h = harness({ getStatus: async () => backendError });
  await h.action(async () => { throw Error('Start transport failed'); });
  assert.equal(h.state.busy, false);
  assert.equal(h.state.status, null);
  assert.match(h.state.error, /Start transport failed/);
  await h.refresh();
  assert.equal(h.state.error, null);
  assert.equal(h.state.status.error, 'Server exited');
});

test('history writes run in order; an older history poll cannot restore cleared records', async () => {
  const poll = deferred(), alias = deferred(), clear = deferred();
  let reads = 0, cleared = false;
  const h = harness({ getHistory: () => { reads++; return poll.promise; } });
  const delayed = h.refresh();
  const aliased = h.mutateHistory(() => alias.promise);
  const clearedHistory = h.mutateHistory(() => { cleared = true; return clear.promise; });
  await h.refresh();
  assert.equal(reads, 1);
  assert.equal(cleared, false);
  alias.resolve([{ ...row, alias: 'Phone' }]);
  await aliased;
  assert.deepEqual(h.state.history, [{ ...row, alias: 'Phone' }]);
  clear.resolve([]);
  await clearedHistory;
  poll.resolve([row]);
  await delayed;
  assert.equal(cleared, true);
  assert.deepEqual(h.state.history, []);
});

test('retry supersedes a dependency poll, rejects duplicates, and recovers after retry failure', async () => {
  const oldSetup = deferred(), retry = deferred();
  let reads = 0, retries = 0, actions = 0;
  const h = harness({
    getDependencyStatus: () => [Promise.resolve(setupError), oldSetup.promise, Promise.resolve(ready)][reads++],
    retryDependency: () => { retries++; return retry.promise; },
  });
  await h.refresh();
  const stalePoll = h.refresh();
  const retried = h.retrySetup();
  assert.equal(h.state.retrying, true);
  await h.retrySetup();
  await h.action(async () => { actions++; return status(); });
  await h.refresh();
  assert.deepEqual([reads, retries, actions], [2, 1, 0]);
  retry.reject(Error('retry failed'));
  await retried;
  assert.equal(h.state.retrying, false);
  assert.match(h.state.dependencyError, /Could not request/);
  assert.equal(h.state.dependency, null);
  await h.refresh();
  assert.deepEqual(h.state.dependency, ready);
  assert.equal(h.state.dependencyError, null);
  oldSetup.resolve(setupError);
  await stalePoll;
  assert.deepEqual(h.state.dependency, ready);
});

test('unmount prevents pending reads and writes from publishing or starting follow-ups', async () => {
  const setup = deferred(), start = deferred(), alias = deferred();
  let lateCalls = 0;
  const h = harness({ getDependencyStatus: () => setup.promise, getDetails: async () => { lateCalls++; return address('web'); } });
  const polled = h.refresh();
  const started = h.action(() => start.promise);
  const aliased = h.mutateHistory(() => alias.promise);
  const clear = h.mutateHistory(async () => { lateCalls++; return []; });
  await tick();
  h.dispose();
  const frames = h.frames.length;
  setup.reject(Error('Late dependency error'));
  start.resolve(status('web'));
  alias.resolve([row]);
  await Promise.all([polled, started, aliased, clear]);
  assert.equal(h.frames.length, frames);
  assert.equal(lateCalls, 0);
});
