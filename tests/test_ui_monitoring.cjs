// Optional monitoring handler checks: node tests/test_ui_monitoring.cjs
// Real app handlers with controlled DOM/fetch boundaries; no browser-rendering claim.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const elements = new Map(), nodes = new Set();
class Element {
  constructor(tag = 'div') {
    this.tag = tag; this.attrs = {}; this.dataset = {}; this.handlers = {}; this.parsed = []; this.children = [];
    this.value = ''; this.textContent = ''; this.hidden = false; this.disabled = false; this.checked = false; this.open = false; this._html = '';
    this.classes = new Set(); this.classList = {add: value => this.classes.add(value), remove: value => this.classes.delete(value), toggle: (value, enabled) => enabled ? this.classes.add(value) : this.classes.delete(value)};
    nodes.add(this);
  }
  set innerHTML(value) {
    const drop = node => {node.parsed.forEach(drop); nodes.delete(node); if (node.attrs.id && elements.get('#' + node.attrs.id) === node) elements.delete('#' + node.attrs.id);};
    this.parsed.forEach(drop); this.parsed = []; this._html = String(value);
    for (const match of String(value).matchAll(/<(input|textarea|select|button|form|section|div|p|progress|span|article|a|fieldset)\b([^>]*)>/g)) {
      const node = new Element(match[1]); node.owner = this;
      for (const attr of match[2].matchAll(/([\w-]+)(?:="([^"]*)")?/g)) {
        const name = attr[1], val = attr[2] ?? ''; node.attrs[name] = val;
        if (name.startsWith('data-')) node.dataset[name.slice(5).replace(/-([a-z])/g, (_, letter) => letter.toUpperCase())] = val;
        if (name === 'value') node.value = val;
        if (['checked', 'disabled', 'hidden'].includes(name)) node[name] = true;
        if (name === 'class') val.split(/\s+/).forEach(part => node.classes.add(part));
      }
      this.parsed.push(node); if (node.attrs.id) elements.set('#' + node.attrs.id, node);
    }
  }
  get innerHTML() {return this._html;}
  querySelector(selector) {return query(selector, this)[0] || (selector === 'button' ? new Element('button') : null);}
  querySelectorAll(selector) {return query(selector, this);}
  addEventListener(event, handler) {this.handlers[event] = handler;}
  setAttribute(name, value) {this.attrs[name] = String(value);}
  removeAttribute(name) {delete this.attrs[name];}
  append(...children) {this.children.push(...children);}
  remove() {nodes.delete(this);}
  close() {this.open = false; this.handlers.close?.();}
  showModal() {this.open = true;}
  focus() {document.activeElement = this;}
  select() {this.selected = true;}
  closest() {return null;}
}
function query(selector, root) {
  if (selector.includes(',')) return [...new Set(selector.split(',').flatMap(part => query(part.trim(), root)))];
  if (/^#[\w-]+$/.test(selector)) return elements.has(selector) ? [elements.get(selector)] : [];
  const suffix = selector.split(' ').at(-1), attr = suffix.match(/^(\w+)?\[([\w-]+)(?:=["']?([^"'\]]+)["']?)?\]$/);
  if (attr) return [...nodes].filter(node => (!attr[1] || node.tag === attr[1]) && Object.hasOwn(node.attrs, attr[2]) && (attr[3] == null || node.attrs[attr[2]] === attr[3]));
  if (suffix.startsWith('.')) return [...nodes].filter(node => node.classes.has(suffix.slice(1)));
  return [...nodes].filter(node => node.tag === suffix);
}
function element(selector) {return elements.get(selector) || null;}
for (const id of ['page', 'modal', 'modal-title', 'modal-content', 'toast-region', 'connection-dot', 'connection-text', 'nav-enrollment-count', 'nav-image-count', 'nav-running-count']) {
  const node = new Element(); node.attrs.id = id; elements.set('#' + id, node);
}
const document = {querySelector: element, querySelectorAll: selector => query(selector), createElement: tag => new Element(tag), activeElement: null, hidden: false};
const models = [{id: 7, name: 'Model <A>', pending_enrollment_count: 0}];
const engineData = [{id: 'google', name: 'Google', available: false, provider: 'SerpAPI', mode: 'api', reason: 'API key required'}, {id: 'duckduckgo', name: 'DuckDuckGo', available: true, provider: 'DuckDuckGo HTML', mode: 'unofficial'}];
const profile = {model_id: 7, model_name: 'Model <A>', enabled: false, interval_hours: 24, engines: ['google', 'duckduckgo'], include_name: true, include_aliases: true, include_phones: true, include_emails: true, include_social: true, results_per_query: 10, max_queries: 400, flag_terms: []};
const preview = {queries: [{query: '"Model <A>"', kind: 'name', links: [{engine: 'google', url: 'https://www.google.com/search?q=Model'}, {engine: 'duckduckgo', url: 'https://duckduckgo.com/?q=Model'}, {engine: 'bad', url: 'javascript:alert(1)'}]}, {query: '"+1 555 0100"', kind: 'phone', links: []}], total: 3, omitted: 1, warnings: ['1 identifier omitted <limit>']};
const finding = {id: 41, model_id: 7, model_name: 'Model <A>', url: 'https://example.com/post', title: '<img src=x onerror=attack>', snippet: 'Possible mention <script>bad</script>', status: 'new', signals: ['Primary name matched <A>', 'Flag term: impersonation'], first_seen: 1, last_seen: 2, engines: ['google', 'duckduckgo'], notes: '', removal_reason: '', request_reference: ''};
const second = {...finding, id: 42, title: 'A different result', url: 'https://other.example/post'};
let findings = [finding, second];
const run = {id: 9, model_id: 7, model_name: 'Model <A>', status: 'partial', created_at: 1, finished_at: 2, coverage: [{engine: 'google', total: 2, completed: 0, unavailable: 2, failed: 0, pending: 0}, {engine: 'duckduckgo', total: 2, completed: 1, unavailable: 0, failed: 1, pending: 0}], tasks: [{engine: 'google', query: '"Model <A>"', status: 'unavailable', error: 'API key required', result_count: 0}], warnings: ['Search coverage is partial.']};
const calls = [], copied = [];
let providerGate = null, overviewGate = null, runGate = null, reviewGate = null, reviewSkip = false;
const reply = (data, status = 200) => ({ok: status >= 200 && status < 300, status, json: async () => JSON.parse(JSON.stringify(data))});
const ctx = {
  document, window: {}, navigator: {clipboard: {writeText: async value => copied.push(value)}}, location: {hash: 'monitoring'}, URL, URLSearchParams, Blob, ArrayBuffer, console, setTimeout() {}, clearInterval() {},
  FormData: class {constructor(form) {this.entries = new Map(form.entries || []);} get(key) {return this.entries.get(key) ?? null;} has(key) {return this.entries.has(key);} getAll(key) {const value = this.get(key); return Array.isArray(value) ? value : value == null ? [] : [value];}},
  fetch: async (path, opts = {}) => {
    const body = opts.body ? JSON.parse(opts.body) : null; calls.push({path, opts, body});
    if (path === '/api/models') return reply({models});
    if (path === '/api/monitoring') {if (overviewGate) await overviewGate; return reply({profiles: [profile], engines: engineData, counts: {active_runs: 0, resurfaced_count: 1, enabled_profiles: Number(profile.enabled), counts: {new: findings.filter(row => row.status === 'new').length}}});}
    if (path.startsWith('/api/monitoring/runs?')) return reply({runs: [run]});
    if (path === '/api/monitoring/runs/9') return reply({run});
    if (path.startsWith('/api/monitoring/findings?')) return reply({findings, total: findings.length, page: 1, pages: 1});
    if (path === '/api/models/7/monitoring') {if (opts.method === 'PATCH') Object.assign(profile, body); return reply({profile, query_preview: preview});}
    if (path === '/api/models/7/monitoring/run') {if (runGate) await runGate; return reply({run}, 202);}
    if (path === '/api/monitoring/providers') {if (providerGate) await providerGate; return reply({serpapi_configured: true, brave_configured: false, engines: engineData});}
    if (path === '/api/monitoring/findings/review') {if (reviewGate) await reviewGate; if (reviewSkip) return reply({updated: 0, skipped: body.ids.length, results: body.ids.map(id => ({id, outcome: 'skipped', reason: 'Finding changed; refresh it'}))}); for (const row of [finding, second]) if (body.ids.includes(row.id)) Object.assign(row, {...body, id: row.id}); return reply({updated: body.ids.length, skipped: 0, results: body.ids.map(id => ({id, outcome: 'updated', status: body.status}))});}
    if (path === '/api/monitoring/findings/41') return reply({finding});
    if (path === '/api/monitoring/findings/41/draft') return reply({finding_id: 41, subject: 'Review this URL <A>', body: 'Please review this post.\n<script>text only</script>', help_links: [{label: 'Official search removal guidance', url: 'https://support.example/removal'}, {label: '<bad link>', url: 'javascript:alert(1)'}]});
    if (path === '/api/models/7/monitoring/findings') return reply({finding: {...finding, ...body}}, 201);
    throw new Error('Unexpected API request: ' + path);
  }
};
const source = fs.readFileSync(require('node:path').join(__dirname, '../imagedetector/static/app.js'), 'utf8');
const tested = source.split('  // Initialization.')[0] + '  globalThis.ui = {state,openMonitoring,renderMonitoring,loadMonitoring,monitorFindingCard,monitorCoverageMarkup,openMonitorSchedule,openMonitorProviders,runMonitor,reviewMonitorFindings,syncMonitorSelection,openMonitorRun,openMonitorFinding,openManualFinding,showModal,closeModal,poll};\n})();';
vm.createContext(ctx); vm.runInContext(tested, ctx); const ui = ctx.ui;
ui.state.route = 'monitoring'; ui.state.authenticated = true; ui.state.csrf = 'monitor-csrf'; ui.state.routeToken = 1;
const settle = async () => {for (let index = 0; index < 15; index++) await new Promise(setImmediate);};
const entries = (selector, value) => {element(selector).entries = new Map(Object.entries(value).filter(([, item]) => item !== null));};
const submit = selector => element(selector).handlers.submit({preventDefault() {}, currentTarget: element(selector)});
const click = selector => element(selector).handlers.click({currentTarget: element(selector), target: element(selector)});
(async () => {
  await ui.renderMonitoring(1);
  assert.ok(element('#page').innerHTML.includes('Monitoring') || element('#page').innerHTML.includes('REPUTATION MONITORING'));
  assert.equal(element('#monitor-configure').disabled, true); assert.equal(element('#monitor-run').disabled, true);
  assert.ok(element('#monitor-runs').innerHTML.includes('2 unavailable')); assert.ok(element('#monitor-runs').innerHTML.includes('1 failed'));
  assert.ok(element('#monitor-schedules').innerHTML.includes('paused'));
  const card = ui.monitorFindingCard({...finding, url: 'javascript:alert(1)'});
  assert.ok(card.includes('&lt;img')); assert.ok(card.includes('&lt;script&gt;')); assert.ok(!card.includes('href="javascript:')); assert.ok(!card.includes('<img src=x'));
  assert.ok(ui.monitorFindingCard({...finding, status: 'resolved', resurfaced: true, last_resurfaced_at: 4, resurface_count: 2}).includes('Found again after resolution'));
  assert.match(element('#monitor-summary').innerHTML, /New findings[\s\S]*?>2<\/div>/);
  assert.equal(element('#monitor-resurfaced-notice').hidden, false);
  click('#monitor-view-resurfaced'); await settle(); assert.deepEqual(JSON.parse(JSON.stringify(ui.state.monitorFilters)), {model_id: '', status: 'resolved'});
  assert.ok(ui.monitorCoverageMarkup([]).includes('Coverage will appear'));
  element('#monitor-model').handlers.change({target: {value: '7'}}); await settle();
  assert.equal(ui.state.monitorFilters.model_id, '7'); assert.equal(element('#monitor-run').disabled, false);
  await ui.openMonitorSchedule(7);
  const scheduleMarkup = element('#modal-content').innerHTML;
  assert.match(scheduleMarkup, /name="interval_hours"[^>]*value="24"/);
  assert.ok(scheduleMarkup.includes('1 omitted by the query limit')); assert.ok(scheduleMarkup.includes('&lt;limit&gt;'));
  assert.ok(element('#monitor-request-estimate').textContent.includes('4 planned')); assert.ok(element('#monitor-request-estimate').textContent.includes('2 currently available'));
  assert.equal(element('#monitor-query-text').textContent, '"Model <A>"');
  assert.ok(element('#monitor-query-links').innerHTML.includes('https://www.google.com/')); assert.ok(!element('#monitor-query-links').innerHTML.includes('href="javascript:'));
  entries('#monitor-schedule-form', {enabled: 'on', interval_hours: '48', results_per_query: '15', max_queries: '120', engines: ['google', 'duckduckgo'], include_name: 'on', include_aliases: 'on', include_social: 'on', flag_terms: 'impersonation\nwrong contact'});
  submit('#monitor-schedule-form'); await settle();
  const scheduleSave = calls.find(call => call.path === '/api/models/7/monitoring' && call.opts.method === 'PATCH');
  assert.deepEqual(scheduleSave.body, {enabled: true, interval_hours: 48, results_per_query: 15, max_queries: 120, engines: ['google', 'duckduckgo'], flag_terms: ['impersonation', 'wrong contact'], include_name: true, include_aliases: true, include_phones: false, include_emails: false, include_social: true});
  assert.equal(scheduleSave.opts.headers['X-CSRF-Token'], 'monitor-csrf');
  await ui.openMonitorProviders();
  assert.equal(element('#monitor-serpapi-key').value, ''); assert.ok(element('#modal-content').innerHTML.includes('configured'));
  entries('#monitor-provider-form', {serpapi_key: '', brave_key: 'new-secret', clear_serpapi: 'on'}); submit('#monitor-provider-form'); await settle();
  const providerSave = calls.find(call => call.path === '/api/monitoring/providers' && call.opts.method === 'PATCH');
  assert.deepEqual(providerSave.body, {serpapi_key: '', brave_key: 'new-secret', clear_serpapi: true, clear_brave: false});
  // Stale fetch completion cannot replace a later modal.
  let release; providerGate = new Promise(resolve => release = resolve);
  const stale = ui.openMonitorProviders(); await settle(); ui.showModal('Another form', '<p>Keep this form</p>'); release(); await stale; providerGate = null;
  assert.equal(element('#modal-title').textContent, 'Another form'); ui.closeModal();
  // Run once has an in-flight guard and records only one request.
  runGate = new Promise(resolve => release = resolve); const running = ui.runMonitor(7); await settle(); await ui.runMonitor(7);
  assert.equal(calls.filter(call => call.path === '/api/models/7/monitoring/run').length, 1); release(); await running; runGate = null;
  // Quiet refresh keeps the active finding selection stable.
  ui.state.monitorSelected.add(41); ui.syncMonitorSelection(); const held = ui.state.monitorFindings;
  await ui.loadMonitoring({quiet: true}); assert.equal(ui.state.monitorFindings, held); assert.ok(element('#monitor-refresh-hint').textContent.includes('held'));
  reviewGate = new Promise(resolve => release = resolve); const reviewing = ui.reviewMonitorFindings('reviewing'); await settle(); await ui.reviewMonitorFindings('reviewing');
  assert.equal(calls.filter(call => call.path === '/api/monitoring/findings/review').length, 1);
  assert.deepEqual(calls.find(call => call.path === '/api/monitoring/findings/review').body, {ids: [41], status: 'reviewing'});
  release(); await reviewing; reviewGate = null; assert.equal(ui.state.monitorBusy, false); assert.equal(ui.state.monitorSelected.size, 0);
  assert.equal(second.status, 'new');
  await ui.openMonitorRun(9); assert.ok(element('#modal-content').innerHTML.includes('API key required')); assert.ok(element('#modal-content').innerHTML.includes('&lt;A&gt;')); ui.closeModal();
  // Draft requires saved approval/reason and never submits to an external service.
  await ui.openMonitorFinding(41);
  entries('#monitor-finding-form', {status: 'reviewing', notes: 'Review note', removal_reason: '', request_reference: ''});
  click('#monitor-removal-draft'); await settle(); assert.ok(element('#modal-content').querySelector('.form-error').textContent.includes('Removal approved'));
  assert.equal(calls.filter(call => call.path.endsWith('/draft')).length, 0);
  entries('#monitor-finding-form', {status: 'approved_for_removal', notes: 'Confirmed by owner', removal_reason: 'Impersonation: wrong contact details', request_reference: ''});
  reviewSkip = true; click('#monitor-removal-draft'); await settle();
  assert.ok(element('#modal-content').querySelector('.form-error').textContent.includes('Finding changed'));
  assert.equal(calls.filter(call => call.path.endsWith('/draft')).length, 0); reviewSkip = false;
  click('#monitor-removal-draft'); await settle();
  assert.equal(calls.filter(call => call.path.endsWith('/draft')).length, 1);
  assert.ok(element('#monitor-draft-output').innerHTML.includes('No request has been sent'));
  assert.ok(element('#monitor-draft-output').innerHTML.includes('https://support.example/removal'));
  assert.ok(!element('#monitor-draft-output').innerHTML.includes('href="javascript:'));
  assert.ok(element('#monitor-draft-text').value.includes('<script>text only</script>')); assert.ok(!element('#monitor-draft-output').innerHTML.includes('<script>text only'));
  element('#monitor-draft-text').value = 'Edited request text'; click('#monitor-copy-draft'); await settle(); assert.deepEqual(copied, ['Edited request text']);
  entries('#monitor-finding-form', {status: 'submitted', notes: 'Submitted by owner through platform form', removal_reason: 'Impersonation', request_reference: 'CASE-123'}); submit('#monitor-finding-form'); await settle();
  assert.equal(finding.status, 'submitted'); assert.equal(finding.request_reference, 'CASE-123'); assert.ok(calls.every(call => call.path.startsWith('/api/')));
  ui.openManualFinding(7); entries('#monitor-manual-form', {'monitor-manual-url': 'javascript:attack()', 'monitor-manual-title': 'Manual', notes: 'test'}); submit('#monitor-manual-form'); await settle();
  assert.equal(calls.filter(call => call.path === '/api/models/7/monitoring/findings').length, 0);
  entries('#monitor-manual-form', {'monitor-manual-url': 'https://example.com/manual', 'monitor-manual-title': 'Manual <finding>', notes: 'Owner note'}); submit('#monitor-manual-form'); await settle();
  assert.deepEqual(calls.find(call => call.path === '/api/models/7/monitoring/findings').body, {url: 'https://example.com/manual', title: 'Manual <finding>', notes: 'Owner note'});
  // A response arriving after navigation cannot paint the old monitoring view.
  overviewGate = new Promise(resolve => release = resolve); const loading = ui.loadMonitoring(); await settle(); const oldMarkup = element('#monitor-findings').innerHTML; ui.state.route = 'models'; ui.state.routeToken++; release(); await loading; overviewGate = null;
  assert.equal(element('#monitor-findings').innerHTML, oldMarkup);
  console.log('PASS: monitoring navigation, explicit schedules, query/privacy preview, request estimates, engine coverage/errors, secret masking, provider saves, scoped one-shot runs, findings escaping, stable selection, selected-only bulk review, exact statuses, approval-gated editable removal drafts, official links, local copy, manual URL validation, CSRF, duplicate-action guards, and stale-modal/navigation protection.');
})().catch(error => {console.error(error); process.exitCode = 1;});
