import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import ts from 'typescript';

// The archive's frontend source allowlist is index.tsx. Expose its actual helpers
// in the test compilation only; the Decky bundle keeps its default-only export.
const source = readFileSync(new URL('../src/index.tsx', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source + '\nexport { createFrontendCoordinator, clientLabel, historyPresence };', {
  fileName: 'index.tsx',
  compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2020 },
});
const exports = {};
new Function('require', 'exports', outputText)(name => {
  if (name === '@decky/api') return { definePlugin: define => define, callable: () => () => assert.fail('Unexpected Decky RPC') };
  if (['react', 'react/jsx-runtime', '@decky/ui', 'qrcode.react', 'react-icons/fa'].includes(name)) return {};
  assert.fail(`Unexpected import: ${name}`);
}, exports);
const { createFrontendCoordinator, clientLabel, historyPresence } = exports;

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
const address = (mode, host = '192.0.2.1') => ({ mode, host, port: 8443, url: `https://${host}:8443` });
const ready = { phase: 'ready', error: null, retryable: false };
const setupError = { phase: 'error', error: 'Install failed', retryable: true };
const row = { key: 'web', client_type: 'web', label: 'Browser clients', online: true, count: 8, alias: '' };

function harness(overrides = {}) {
  let snapshot;
  const frames = [];
  const api = {
    getStatus: async () => status(), getDetails: async mode => address(mode),
    getHistory: async () => [], getDependencyStatus: async () => ready,
    retryDependency: async () => assert.fail('Unexpected retry RPC'), ...overrides,
  };
  const coordinator = createFrontendCoordinator(api, next => { snapshot = next; frames.push(next); });
  return { ...coordinator, frames, get state() { return snapshot; } };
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
  assert.ok(h.state.details.url);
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
  assert.equal(clientLabel(h.state.status.connection), '1 browser client connected');
  const unknown = { ...h.state.status, connection: { ...h.state.status.connection, state: 'unknown' } };
  assert.equal(historyPresence(row, unknown), 'Unknown');
  assert.equal(clientLabel(unknown.connection), 'Connection unknown');
  assert.equal(clientLabel({ ...unknown.connection, state: 'connected', count: null }), 'Connection unknown');
});

test('a valid null endpoint clears a previously verified address without alleging an RPC error', async () => {
  let endpoint = address('web');
  const h = harness({ getStatus: async () => status('web'), getDetails: async () => endpoint });
  await h.refresh();
  assert.ok(h.state.details?.url);
  endpoint = null;
  await h.refresh();
  assert.equal(h.state.details, null);
  assert.equal(h.state.error, null);
  assert.equal(h.state.status.status, 'running');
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
