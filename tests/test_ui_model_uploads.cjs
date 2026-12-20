// Optional model-upload UI handler checks. Run: node tests/test_ui_model_uploads.cjs
// Exercises the actual application with a controlled DOM/fetch boundary, not a browser.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const elements = new Map(), nodes = new Set();
class Element {
  constructor(tag = 'div') {
    this.tag = tag; this.value = ''; this.checked = false; this.disabled = false; this.hidden = false; this.open = false;
    this.dataset = {}; this.attrs = {}; this.handlers = {}; this.children = []; this.parsed = []; this.style = {}; this.textContent = '';
    this.classes = new Set(); this.classList = {toggle: (name, enabled) => enabled ? this.classes.add(name) : this.classes.delete(name), add: name => this.classes.add(name), remove: name => this.classes.delete(name)};
    this._html = ''; nodes.add(this);
  }
  set innerHTML(value) {
    const drop = node => {node.parsed.forEach(drop); nodes.delete(node); if (node.attrs.id && elements.get('#' + node.attrs.id) === node) elements.delete('#' + node.attrs.id);};
    this.parsed.forEach(drop); this.parsed = []; this._html = value;
    for (const match of String(value).matchAll(/<(input|textarea|select|button|form|section|div|p|progress|g|span|svg)\b([^>]*)>/g)) {
      const node = new Element(match[1]); node.owner = this;
      for (const attr of match[2].matchAll(/([\w-]+)(?:="([^"]*)")?/g)) {
        const name = attr[1], val = attr[2] ?? ''; node.attrs[name] = val;
        if (name.startsWith('data-')) node.dataset[name.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase())] = val;
        if (name === 'value') node.value = val;
        if (['checked', 'disabled', 'hidden'].includes(name)) node[name] = true;
      }
      this.parsed.push(node); if (node.attrs.id) elements.set('#' + node.attrs.id, node);
    }
  }
  get innerHTML() {return this._html;}
  querySelector(selector) {return query(selector, this)[0] || (selector === 'button' ? new Element('button') : null);}
  querySelectorAll(selector) {return query(selector, this);}
  addEventListener(type, handler) {this.handlers[type] = handler;}
  setAttribute(name, value) {this.attrs[name] = String(value);}
  removeAttribute(name) {delete this.attrs[name];}
  showModal() {this.open = true;}
  close() {this.open = false; this.handlers.close?.();}
  append(...children) {this.children.push(...children);}
  remove() {nodes.delete(this);}
  focus() {}
}
function query(selector, root) {
  if (selector.includes(',')) return [...new Set(selector.split(',').flatMap(part => query(part.trim(), root)))];
  if (/^#[\w-]+$/.test(selector)) return elements.has(selector) ? [elements.get(selector)] : [];
  const data = selector.match(/^\[([\w-]+)(?:="([^"]*)")?\]$/);
  if (data) return [...nodes].filter(node => Object.hasOwn(node.attrs, data[1]) && (data[2] == null || node.attrs[data[1]] === data[2]));
  const tag = selector.split(' ').pop();
  return [...nodes].filter(node => node.tag === tag && (!root || node.owner === root || root.attrs.id === 'model-form'));
}
function element(selector) {return elements.get(selector) || null;}
for (const id of ['modal', 'modal-title', 'modal-content', 'toast-region', 'connection-dot', 'connection-text', 'nav-enrollment-count', 'model-list']) {
  const node = new Element(); node.attrs.id = id; elements.set('#' + id, node);
}
const createdURLs = [], revokedURLs = [];
class TestURL extends URL {}
TestURL.createObjectURL = () => {const value = `blob:test-${createdURLs.length + 1}`; createdURLs.push(value); return value;};
TestURL.revokeObjectURL = value => revokedURLs.push(value);
const calls = [], models = [], histories = new Map(), attempts = new Map(), creations = new Map();
let createGate = null, uploadGate = null, actionGate = null, failName = '', uploadSequence = 0, dropCreatedResponse = false, failReplayPatch = false, failFaceSelection = false;
const reply = (data, status = 200) => ({ok: status >= 200 && status < 300, status, json: async () => data});
const ctx = {
  document: {querySelector: element, querySelectorAll: selector => query(selector), createElement: tag => new Element(tag), activeElement: null, hidden: false},
  window: {confirm: () => true}, crypto: require('node:crypto').webcrypto, location: {hash: 'models'}, URL: TestURL, URLSearchParams, Blob, ArrayBuffer, console,
  setTimeout() {}, clearInterval() {},
  FormData: class {constructor(form) {this.entries = new Map(form.entries);} get(name) {return this.entries.get(name) ?? null;} has(name) {return this.entries.has(name);}},
  fetch: async (path, opts = {}) => {
    const body = opts.body instanceof Blob ? opts.body : opts.body ? JSON.parse(opts.body) : null;
    calls.push({path, opts, body});
    if (path === '/api/models' && opts.method === 'POST') {
      if (createGate) await createGate;
      if (creations.has(body.creation_token)) return reply({model: creations.get(body.creation_token), replayed: true});
      const {creation_token, ...profile} = body;
      const model = {...profile, id: models.length + 7, reference_count: 0, pending_enrollment_count: 0}; models.push(model); creations.set(creation_token, model);
      if (dropCreatedResponse) {dropCreatedResponse = false; throw new Error('Connection lost after commit');}
      return reply({model}, 201);
    }
    if (path === '/api/models') return reply({models});
    const edit = path.match(/^\/api\/models\/(\d+)$/);
    if (edit && opts.method === 'PATCH') {if (failReplayPatch) {failReplayPatch = false; return reply({error: 'Temporary update failure'}, 503);} const model = models.find(model => model.id === Number(edit[1])); Object.assign(model, body); return reply({model});}
    const upload = path.match(/^\/api\/models\/(\d+)\/photos\?/);
    if (upload) {
      if (uploadGate) await uploadGate;
      const name = decodeURIComponent(opts.headers['X-Filename']), count = (attempts.get(name) || 0) + 1; attempts.set(name, count);
      if (name === failName && count === 1) return reply({error: 'Temporary storage failure <retry>'}, 503);
      const imageId = ++uploadSequence, modelId = Number(upload[1]);
      const row = path.includes('enroll=1') ? {id: imageId, image_id: imageId, model_id: modelId, model_name: models.find(model => model.id === modelId).name, status: 'pending', faces: [], title: name} : null;
      if (row) histories.set(modelId, [...(histories.get(modelId) || []), row]);
      const duplicate = name === 'duplicate.jpg';
      return reply({status: duplicate ? 'duplicate' : 'saved', image_id: imageId, assignment: duplicate ? 'kept_existing' : path.includes('assign=1') ? 'assigned' : 'collection_only', assignment_message: duplicate ? 'Existing assignment to Other <Model> kept.' : '', reference_upload: row}, duplicate ? 200 : 201);
    }
    const action = path.match(/^\/api\/models\/(\d+)\/reference-uploads\/(\d+)\/(select|retry)$/);
    if (action) {
      if (actionGate) await actionGate;
      if (failFaceSelection && action[3] === 'select') {failFaceSelection = false; return reply({error: 'Face selection changed; retry analysis before choosing a face'}, 409);}
      const rows = histories.get(Number(action[1])) || [], row = rows.find(row => row.id === Number(action[2]));
      if (!row) return reply({error: 'Upload missing'}, 404);
      Object.assign(row, {status: 'pending', face_index: body.face_index ?? null, error: ''}); return reply({upload: {...row}, queued: true});
    }
    const history = path.match(/^\/api\/models\/(\d+)\/reference-uploads$/);
    if (history) return reply({uploads: JSON.parse(JSON.stringify(histories.get(Number(history[1])) || [])), pending_count: 0});
    throw new Error('Unexpected API path: ' + path);
  }
};
const source = fs.readFileSync(require('node:path').join(__dirname, '../imagedetector/static/app.js'), 'utf8');
const tested = source.split('  // Initialization.')[0] + '  globalThis.ui = {state,openModelForm,addModelPhotos,saveModelWithPhotos,refreshModelReferenceUploads,changeModelReferenceUpload,modelReferencePreview,modelReferenceFaces,renderModelReferenceUploads,modelContactSummary,closeModal,showModal,poll};\n})();';
vm.createContext(ctx); vm.runInContext(tested, ctx); const ui = ctx.ui; ui.state.route = 'models'; ui.state.authenticated = true; ui.state.csrf = 'session-csrf';
const settle = async () => {for (let index = 0; index < 14; index++) await new Promise(setImmediate);};
const file = (name, type = 'image/jpeg') => Object.assign(new Blob(['image data'], {type}), {name});
const form = (overrides = {}) => {
  const values = {name: 'Model <A>', notes: 'Uploaded references', tags: 'portrait, editorial', aliases: 'Possible A\nA, alternate', phone_numbers: '+1 555 0100, ext 24\n +44 20 0000 0000 ', email_addresses: 'a@example.test, second@example.test\nthird@example.test', consent: 'on', assign_photos: 'on', enroll_photos: 'on', ...overrides};
  element('#model-form').entries = new Map(Object.entries(values).filter(([, value]) => value !== null));
  return new ctx.FormData(element('#model-form'));
};
const submit = () => element('#model-form').handlers.submit({preventDefault() {}, currentTarget: element('#model-form')});
const countCreates = () => calls.filter(call => call.path === '/api/models' && call.opts.method === 'POST').length;
const uploads = () => calls.filter(call => call.path.includes('/photos?'));
(async () => {
  // Default options, file input and contact fields use the actual form markup.
  ui.openModelForm(); let session = ui.state.modelUpload;
  assert.match(element('#modal-content').innerHTML, /name="photos"[^>]*type="file"[^>]*multiple/);
  assert.equal(element('#model-photo-assign').checked, true); assert.equal(element('#model-photo-enroll').checked, true);
  for (const name of ['phone_numbers', 'email_addresses', 'aliases']) assert.ok(element('#modal-content').innerHTML.includes(`name="${name}"`));
  assert.equal(element('#model-consent').checked, false);
  // Repeatable social rows keep multiple accounts on the same platform.
  element('#add-model-social').handlers.click({}); element('#add-model-social').handlers.click({});
  for (const [index, username] of [[0, '@primary'], [1, '@second']]) {
    element(`#model-social-platform-${index}`).value = ' Instagram ';
    element(`#model-social-username-${index}`).value = username;
    element(`#model-social-platform-${index}`).handlers.input({}); element(`#model-social-username-${index}`).handlers.input({});
  }
  assert.equal(session.socialAccounts.length, 2);
  const unsafeName = 'port<rait>" & é\n.jpg'; failName = 'retry.jpg';
  ui.addModelPhotos(session, [file(unsafeName), file(failName), file('duplicate.jpg')]);
  assert.ok(element('#model-local-files').innerHTML.includes('port&lt;rait&gt;&quot; &amp; é'));
  assert.ok(!element('#model-local-files').innerHTML.includes('port<rait>'));
  await ui.saveModelWithPhotos(session, form({consent: null}));
  assert.equal(countCreates(), 0); assert.match(element('#model-form-error').textContent, /permission/);

  // One creation, sequential transfers, duplicate clicks, partial failure and retries.
  let releaseCreate, releaseUpload;
  createGate = new Promise(resolve => {releaseCreate = resolve;}); uploadGate = new Promise(resolve => {releaseUpload = resolve;});
  form(); submit(); submit(); await settle();
  assert.equal(countCreates(), 1); assert.equal(element('#save-model').disabled, true);
  releaseCreate(); await settle(); assert.equal(uploads().length, 1); assert.equal(session.modelId, 7);
  assert.ok(uploads()[0].body instanceof Blob); assert.equal(uploads()[0].opts.headers['X-CSRF-Token'], 'session-csrf');
  assert.equal(uploads()[0].opts.headers['X-Filename'], encodeURIComponent(unsafeName));
  releaseUpload(); uploadGate = null; createGate = null; await settle();
  assert.equal(uploads().length, 3); assert.equal(session.busy, false); assert.equal(session.files[1].status, 'error');
  assert.equal(session.files[2].status, 'duplicate'); assert.ok(element('#model-local-files').innerHTML.includes('Existing photo reused'));
  assert.ok(element('#model-local-files').innerHTML.includes('Other &lt;Model&gt;')); assert.ok(element('#model-local-files').innerHTML.includes('&lt;retry&gt;'));
  assert.equal(element('#retry-model-photos').hidden, false); assert.equal(countCreates(), 1);
  const created = calls.find(call => call.path === '/api/models' && call.opts.method === 'POST').body;
  assert.deepEqual(created.phone_numbers, ['+1 555 0100, ext 24', '+44 20 0000 0000']);
  assert.deepEqual(created.email_addresses, ['a@example.test', 'second@example.test', 'third@example.test']);
  assert.deepEqual(created.aliases, ['Possible A', 'A', 'alternate']);
  assert.deepEqual(created.social_accounts, [{platform: 'Instagram', username: '@primary'}, {platform: 'Instagram', username: '@second'}]);
  element('#retry-model-photos').handlers.click({}); await settle();
  assert.equal(countCreates(), 1); assert.equal(uploads().length, 4); assert.equal(decodeURIComponent(uploads()[3].opts.headers['X-Filename']), 'retry.jpg');
  assert.equal(session.files.every(file => !file.file), true); assert.equal(element('#retry-model-photos').hidden, true);
  assert.ok(createdURLs.every(url => revokedURLs.includes(url))); assert.equal(ui.state.modelUploadDrafts.has(7), false);
  assert.ok(!calls.some(call => call.path.endsWith('/scan')), 'No scan per uploaded photo');

  // Existing model metadata, explicit collection-only upload, and limits.
  ui.closeModal(); ui.openModelForm(models[0]); await settle(); session = ui.state.modelUpload;
  assert.ok(element('#modal-content').innerHTML.includes('+1 555 0100, ext 24'));
  assert.ok(element('#modal-content').innerHTML.includes('Model &lt;A&gt;'));
  const contacts = ui.modelContactSummary({aliases: ['<alias>'], phone_numbers: ['"phone'], email_addresses: ['<mail>'], social_accounts: [{platform: '<custom>', username: '@<person>'}, {platform: '<custom>', username: '@second'}]});
  assert.ok(contacts.includes('&lt;alias&gt;')); assert.ok(contacts.includes('&lt;mail&gt;')); assert.ok(!contacts.includes('<alias>'));
  assert.ok(contacts.includes('&lt;custom&gt;: @&lt;person&gt;')); assert.ok(contacts.includes('&lt;custom&gt;: @second'));
  assert.equal(session.socialAccounts.length, 2); assert.equal(element('#model-social-username-1').value, '@second');
  query('[data-model-social-remove]').find(button => button.dataset.modelSocialRemove === '1').handlers.click({});
  assert.equal(session.socialAccounts.length, 1); assert.equal(element('#model-social-username-1'), null);
  element('#model-social-platform-0').value = 'Custom federation'; element('#model-social-username-0').value = '@person@example.test';
  ui.addModelPhotos(session, Array.from({length: 51}, (_, index) => file(`too-many-${index}.jpg`)));
  assert.equal(session.files.length, 0); assert.match(element('#model-form-error').textContent, /50/);
  ui.addModelPhotos(session, [{name: 'huge.jpg', type: 'image/jpeg', size: 50 * 1048576 + 1}, file('bad.txt', 'text/plain')]);
  assert.equal(session.files.every(file => file.status === 'invalid'), true);
  const requestsBeforeInvalid = calls.length; await ui.saveModelWithPhotos(session, form()); assert.equal(calls.length, requestsBeforeInvalid);
  session.files = []; ui.addModelPhotos(session, [file('collection-only.jpg')]);
  await ui.saveModelWithPhotos(session, form({assign_photos: null, enroll_photos: null, consent: null, aliases: 'New alias', phone_numbers: '+1 555 0111 ext. 7', email_addresses: 'new@example.test'}));
  assert.match(uploads().at(-1).path, /assign=0&enroll=0$/); assert.equal(countCreates(), 1);
  assert.deepEqual(models[0].aliases, ['New alias']); assert.equal(models[0].consent, false);
  assert.deepEqual(models[0].social_accounts, [{platform: 'Custom federation', username: '@person@example.test'}]);

  // Plain models still save without consent, even with enrollment default checked.
  ui.openModelForm(); session = ui.state.modelUpload;
  element('#add-model-social').handlers.click({}); element('#model-social-platform-0').value = 'Incomplete';
  const beforeIncomplete = countCreates(); await ui.saveModelWithPhotos(session, form({name: 'Plain model', consent: null}));
  assert.equal(countCreates(), beforeIncomplete); assert.match(element('#model-form-error').textContent, /platform and a username/);
  element('#model-social-username-0').value = '@bad\nhandle'; await ui.saveModelWithPhotos(session, form({name: 'Plain model', consent: null}));
  assert.equal(countCreates(), beforeIncomplete); assert.match(element('#model-form-error').textContent, /control character/);
  query('[data-model-social-remove]')[0].handlers.click({});
  await ui.saveModelWithPhotos(session, form({name: 'Plain model', consent: null}));
  assert.equal(countCreates(), 2); assert.equal(element('#modal').open, false);

  // Reopen durable group-photo results and select original detector index + key.
  const keyA = 'a'.repeat(64), keyB = 'b'.repeat(64);
  models[0].consent = true;
  const group = {id: 90, model_id: 7, model_name: 'Current <name>', image_id: 21, title: '<group photo>', image_width: 640, image_height: 480, status: 'needs_selection', faces: [{face_index: 2, bbox: [20, 30, 100, 100], face_key: keyA, label: 'Face 3'}, {face_index: 7, bbox: [300, 40, 90, 100], face_key: keyB, label: 'Face 8'}]};
  histories.set(7, [group, {id: 91, model_id: 7, model_name: 'Current <name>', image_id: 22, status: 'unavailable', title: 'Needs engine', error: 'Install detector <weights>', faces: []}]);
  ui.openModelForm(models[0]); await settle(); session = ui.state.modelUpload;
  assert.match(element('#model-reference-uploads').innerHTML, /Current &lt;name&gt;/);
  assert.ok(element('#model-reference-uploads').innerHTML.includes('/media/21')); assert.ok(element('#model-reference-uploads').innerHTML.includes('Face 8'));
  assert.ok(element('#model-reference-uploads').innerHTML.includes('Install detector &lt;weights&gt;'));
  assert.equal(element('#confirm-model-face-90').disabled, true);
  const chooser = element('#model-face-90'); chooser.value = '7'; chooser.handlers.change({target: chooser});
  assert.equal(element('#confirm-model-face-90').disabled, false);
  let releaseAction; actionGate = new Promise(resolve => {releaseAction = resolve;});
  const choose = ui.changeModelReferenceUpload(session, 90, 'select'); await settle(); await ui.changeModelReferenceUpload(session, 90, 'select');
  assert.equal(calls.filter(call => call.path.endsWith('/90/select')).length, 1);
  const selection = calls.find(call => call.path.endsWith('/90/select')); assert.deepEqual(selection.body, {face_index: 7, face_key: keyB});
  releaseAction(); actionGate = null; await choose;
  assert.equal(session.rows.find(row => row.id === 90).status, 'pending');
  await ui.changeModelReferenceUpload(session, 91, 'retry');
  assert.ok(calls.some(call => call.path.endsWith('/91/retry'))); assert.equal(uploads().length, 5);
  group.status = 'needs_selection'; await ui.refreshModelReferenceUploads(session);
  session.selection.set(90, {face_index: 7, face_key: keyB}); failFaceSelection = true;
  await ui.changeModelReferenceUpload(session, 90, 'select');
  assert.equal(session.rows.find(row => row.id === 90).status, 'needs_selection'); assert.match(session.rowErrors.get(90), /selection changed/);
  const recoverStaleFaces = query('[data-retry-model-reference]').find(button => button.dataset.retryModelReference === '90');
  assert.ok(recoverStaleFaces, 'Group-photo selections can request fresh detections after a stale snapshot');
  recoverStaleFaces.handlers.click({}); await settle(); assert.equal(session.rows.find(row => row.id === 90).status, 'pending');

  const preview = ui.modelReferencePreview({...group, image_url: 'data:image/svg+xml,<svg onload=attack()>', title: '<img onerror=attack>'});
  assert.ok(preview.includes('/media/21')); assert.ok(!preview.includes('data:')); assert.ok(!preview.includes('<img onerror=attack>'));
  assert.ok(preview.includes('x="300" y="40" width="90" height="100"'));
  assert.equal(ui.modelReferenceFaces({...group, faces: [{face_index: 0, bbox: [0, 0, 10, NaN], face_key: keyA}]}).length, 0);
  assert.ok(!ui.modelReferencePreview({...group, image_id: 'javascript:alert(1)'}).includes('src='));
  session.selection.set(90, {face_index: 7, face_key: 'c'.repeat(64)});
  await ui.changeModelReferenceUpload(session, 90, 'select');
  assert.equal(calls.filter(call => call.path.endsWith('/90/select')).length, 2); assert.match(session.rowErrors.get(90), /current face/);
  ui.closeModal(); const beforeQuiet = calls.length; await ui.refreshModelReferenceUploads(session, true); assert.equal(calls.length, beforeQuiet);

  // Delayed transfers cannot replace another dialog; local failures are recoverable.
  failName = 'detached-failure.jpg'; ui.openModelForm(models[0]); await settle(); session = ui.state.modelUpload;
  ui.addModelPhotos(session, [file(failName)]); form();
  let finishDetached; uploadGate = new Promise(resolve => {finishDetached = resolve;});
  const pending = ui.saveModelWithPhotos(session, form({assign_photos: null, enroll_photos: null})); await settle();
  const detachedPreview = session.files[0].preview;
  ui.showModal('Another dialog', '<p id="other-dialog">Keep this content</p>');
  assert.ok(revokedURLs.includes(detachedPreview)); finishDetached(); uploadGate = null; await pending;
  assert.equal(element('#modal-title').textContent, 'Another dialog'); assert.ok(element('#modal-content').innerHTML.includes('Keep this content'));
  assert.equal(ui.state.modelUploadDrafts.get(7), session); assert.equal(session.files[0].status, 'error');
  ui.openModelForm(models[0]); await settle(); assert.equal(ui.state.modelUpload, session);
  assert.equal(element('#model-photo-assign').checked, false); assert.equal(element('#model-photo-enroll').checked, false);
  form({assign_photos: null, enroll_photos: null});
  const createsBeforeRetry = countCreates(); await ui.saveModelWithPhotos(session, new ctx.FormData(element('#model-form')), true);
  assert.equal(countCreates(), createsBeforeRetry); assert.equal(session.files[0].status, 'saved');
  ui.closeModal(); assert.ok(createdURLs.every(url => revokedURLs.includes(url)));
  // A committed model creation with a lost reply reuses its request ID and applies edited retry fields.
  ui.openModelForm(); session = ui.state.modelUpload;
  ui.addModelPhotos(session, [file('uncertain-create.jpg')]);
  const modelsBeforeLostResponse = models.length, postsBeforeLostResponse = countCreates(); dropCreatedResponse = true;
  await ui.saveModelWithPhotos(session, form({name: 'Initial creation'}));
  assert.equal(session.modelId, null); assert.equal(models.length, modelsBeforeLostResponse + 1);
  assert.match(element('#model-form-error').textContent, /Cannot reach/);
  const stableToken = session.creationToken; assert.ok(stableToken.length >= 32);
  failReplayPatch = true;
  await ui.saveModelWithPhotos(session, form({name: 'Edited after lost response', aliases: 'Corrected alias'}));
  assert.ok(session.modelId); assert.equal(models.length, modelsBeforeLostResponse + 1);
  assert.equal(countCreates(), postsBeforeLostResponse + 2); assert.match(element('#model-form-error').textContent, /Temporary update failure/);
  const repeatedCreates = calls.filter(call => call.path === '/api/models' && call.opts.method === 'POST').slice(-2);
  assert.equal(repeatedCreates[0].body.creation_token, stableToken); assert.equal(repeatedCreates[1].body.creation_token, stableToken);
  await ui.saveModelWithPhotos(session, form({name: 'Edited after lost response', aliases: 'Corrected alias'}));
  assert.equal(countCreates(), postsBeforeLostResponse + 2); assert.equal(models.length, modelsBeforeLostResponse + 1);
  assert.equal(models.at(-1).name, 'Edited after lost response'); assert.deepEqual(models.at(-1).aliases, ['Corrected alias']);
  assert.equal(session.files[0].status, 'saved'); ui.closeModal();
  console.log('PASS: upload defaults, permission gate, one creation, sequential Blob requests, CSRF/filename encoding, duplicate click guard, per-file failure/retry, reused-photo assignment note, contact/alias create and edit payloads, repeatable social accounts, same-platform accounts, account edits/removal/validation/escaping, limits, collection-only mode, plain creation, durable result reopening, original face index and exact key, stale selection rejection and reanalysis recovery, processing retry, safe local media previews, modal detachment, retained retries, polling scope, object URL cleanup, stable creation tokens, committed-create response recovery, replay PATCH failure retention, and edits applied on retry.');
})().catch(error => {console.error(error); process.exitCode = 1;});
