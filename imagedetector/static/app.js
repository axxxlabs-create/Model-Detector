'use strict';

(() => {
  const paths = {
    dashboard: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/>',
    search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4.5 4.5"/>',
    layers: '<path d="m12 3 9 5-9 5-9-5 9-5Zm-9 9 9 5 9-5M3 16l9 5 9-5"/>',
    users: '<circle cx="9" cy="8" r="3"/><path d="M3 21v-2a6 6 0 0 1 12 0v2m1-16a3 3 0 0 1 0 6m2 3a5 5 0 0 1 3 5v2"/>',
    scan: '<path d="M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5M8 10h.01M16 10h.01M8 15c2 2 6 2 8 0"/>',
    terminal: '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="m7 9 3 3-3 3m6 0h4"/>',
    lock: '<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 5v2"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    close: '<path d="m6 6 12 12M6 18 18 6"/>',
    logout: '<path d="M9 4H4v16h5m5-12 4 4-4 4m-5-4h11"/>',
    menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
    arrow: '<path d="M5 12h14m-5-5 5 5-5 5"/>',
    image: '<rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="8" cy="8" r="1.5"/><path d="m3 17 6-6 5 5 3-3 4 4"/>',
    activity: '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
    duplicate: '<rect x="8" y="8" width="13" height="13" rx="2"/><path d="M16 8V3H3v13h5"/>',
    box: '<path d="m12 3 9 5v9l-9 5-9-5V8l9-5Zm0 10v9M3 8l9 5 9-5M7.5 5.5l9 5v4"/>',
    check: '<path d="m5 12 4 4L19 6"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-10h.01"/>',
    alert: '<path d="M10.3 4.8 2.7 18a2 2 0 0 0 1.7 3h15.2a2 2 0 0 0 1.7-3L13.7 4.8a2 2 0 0 0-3.4 0ZM12 9v5m0 3h.01"/>',
    upload: '<path d="M12 16V3m-5 5 5-5 5 5M4 16v5h16v-5"/>',
    download: '<path d="M12 3v13m-5-5 5 5 5-5M4 16v5h16v-5"/>',
    filter: '<path d="M4 6h16M7 12h10M10 18h4"/>',
    refresh: '<path d="M20 7v5h-5M4 17v-5h5M5.5 7a7 7 0 0 1 12-2L20 8M4 16l2.5 3a7 7 0 0 0 12-2"/>',
    edit: '<path d="m15 5 4 4M4 20l4-1L21 6l-4-4L4 15v5Z"/>',
    trash: '<path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7"/>',
    play: '<path d="m7 4 14 8-14 8V4Z"/>',
    pause: '<path d="M8 5v14M16 5v14"/>',
    stop: '<rect x="5" y="5" width="14" height="14" rx="2"/>',
    up: '<path d="M7 10v11H3V10h4Zm0 10h10a2 2 0 0 0 2-1.6l2-8A2 2 0 0 0 19 8h-6l1-5h-3L7 10"/>',
    down: '<path d="M7 14V3H3v11h4Zm0-10h10a2 2 0 0 1 2 1.6l2 8A2 2 0 0 1 19 16h-6l1 5h-3l-4-7"/>',
    external: '<path d="M14 3h7v7M10 14 21 3M10 3H3v18h18v-7"/>',
    chevron: '<path d="m9 5 7 7-7 7"/>',
    settings: '<path d="M4 7h16M4 17h16"/><circle cx="8" cy="7" r="3"/><circle cx="16" cy="17" r="3"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    tag: '<path d="M3 3h8l10 10-8 8L3 11V3Z"/><circle cx="7.5" cy="7.5" r="1.25"/>',
  };
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
  const h = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const icon = name => `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">${paths[name] || paths.info}</svg>`;
  const number = value => Number(value || 0).toLocaleString();
  const percent = value => value == null ? '—' : `${Number(value).toFixed(1)}%`;
  const time = value => value ? new Date(Number(value) * 1000).toLocaleString(undefined, {month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit'}) : '—';
  const clock = value => value ? new Date(Number(value) * 1000).toLocaleTimeString(undefined, {hour12: false}) : '—';
  const list = value => Array.isArray(value) ? value : [];
  const tokens = value => String(value || '').split(/[,\n]+/).map(s => s.trim()).filter(Boolean);
  const safeURL = value => {try {const u = new URL(value); return ['http:', 'https:'].includes(u.protocol) ? u.href : '';} catch {return '';}};
  const bytes = value => {if (value == null) return '—'; const n = Number(value); if (n < 1024) return `${n.toFixed(0)} B`; if (n < 1048576) return `${(n / 1024).toFixed(1)} KB`; if (n < 1073741824) return `${(n / 1048576).toFixed(1)} MB`; return `${(n / 1073741824).toFixed(1)} GB`;};
  const badge = value => `<span class="badge ${h(String(value || '').toLowerCase().replace(/[^a-z_-]/g, ''))}">${h(value || 'unknown')}</span>`;
  const state = {authenticated: false, csrf: '', route: 'overview', models: [], jobs: [], images: [], overview: null, resources: [], logs: [], lastLog: 0, logsPaused: false, logLevel: '', logJob: '', autoscroll: true, galleryPage: 1, filters: {}, poll: null, pollBusy: false, pollCount: 0, modalImage: null, modalImageData: null, routeToken: 0, taggingDraft: null, taggingStatus: {}, taggingDirty: false, enrollmentFilters: {model_id: '', status: 'pending'}, enrollmentPage: 1, enrollmentPages: 1, enrollmentItems: [], enrollmentSelected: new Set(), enrollmentBusy: false, enrollmentRequest: 0, modelUpload: null, modelUploadDrafts: new Map()};
  Object.assign(state, {monitorFilters: {model_id: '', status: 'new'}, monitorPage: 1, monitorPages: 1, monitorFindings: [], monitorSelected: new Set(), monitorBusy: false, monitorRequest: 0, monitorSummary: null, monitorEngines: [], monitorActions: new Set(), modalVersion: 0});
  const pageNames = {overview: 'Overview', search: 'Image library', jobs: 'Collection jobs', models: 'Model manager', monitoring: 'Monitoring', enrollment: 'Face enrollment', tagging: 'Auto tags', recognition: 'Recognition', logs: 'Live logs'};

  function icons(root = document) {$$('[data-icon]', root).forEach(el => {el.innerHTML = icon(el.dataset.icon); el.removeAttribute('data-icon');});}
  function on(el, event, callback) {if (el) el.addEventListener(event, e => {try {Promise.resolve(callback(e)).catch(error => toast(error.message, true));} catch (error) {toast(error.message, true);}});}
  function toast(message, error = false) {
    const el = document.createElement('div');
    el.className = `toast${error ? ' error' : ''}`;
    el.innerHTML = `${icon(error ? 'alert' : 'check')}<span>${h(message)}</span><button class="icon-button" aria-label="Dismiss notification">${icon('close')}</button>`;
    $('#toast-region').append(el);
    $('button', el).addEventListener('click', () => el.remove());
    setTimeout(() => el.remove(), error ? 10000 : 5500);
  }
  function connected(ok) {$('#connection-dot').classList.toggle('offline', !ok); $('#connection-text').textContent = ok ? 'Server connected' : 'Reconnecting…';}
  async function api(path, options = {}) {
    const opts = {...options, credentials: 'same-origin', headers: {...options.headers}};
    if (opts.body != null && !(opts.body instanceof Blob) && !(opts.body instanceof ArrayBuffer)) {opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(opts.body);}
    if (opts.method && !['GET', 'HEAD'].includes(opts.method.toUpperCase()) && state.csrf) opts.headers['X-CSRF-Token'] = state.csrf;
    let response;
    try {response = await fetch(path, opts); connected(true);} catch {connected(false); throw new Error('Cannot reach Image Detector. Check that the server is running.');}
    let data;
    try {data = await response.json();} catch {data = {error: `The server returned an unreadable response (${response.status}).`};}
    if (!response.ok) {
      if (response.status === 401 && path !== '/api/login') showLogin();
      throw new Error(data.error || `Request failed (${response.status}).`);
    }
    return data;
  }
  const post = (path, body = {}) => api(path, {method: 'POST', body});
  const patch = (path, body) => api(path, {method: 'PATCH', body});
  const remove = path => api(path, {method: 'DELETE'});
  function showLogin() {
    if (state.modelUpload) state.modelUpload.stopped = true;
    state.modelUploadDrafts.forEach(session => {session.stopped = true; session.files.forEach(file => {releaseModelPhotoPreview(file); file.file = null;});});
    state.modelUploadDrafts.clear(); detachModelUpload();
    state.authenticated = false; state.csrf = ''; clearInterval(state.poll); state.poll = null;
    if ($('#modal').open) $('#modal').close();
    $('#app-shell').hidden = true; $('#login-screen').hidden = false; $('#password').focus();
  }
  async function startSession(session) {
    state.authenticated = true; state.csrf = session.csrf_token || '';
    $('#login-screen').hidden = true; $('#app-shell').hidden = false;
    $('#version-label').textContent = `v${session.version || '1.0.0'}`;
    await Promise.all([loadModels(), loadJobs()]);
    await navigate();
    clearInterval(state.poll); state.poll = setInterval(poll, 3000);
  }
  async function loadModels() {const data = await api('/api/models'); state.models = list(data.models); updateEnrollmentBadge(state.models.reduce((sum, model) => sum + Number(model.pending_enrollment_count || 0), 0)); return state.models;}
  async function loadJobs() {const data = await api('/api/jobs'); state.jobs = list(data.jobs); return state.jobs;}
  function setPage(markup) {$('#page').innerHTML = markup; icons($('#page'));}
  function pageHeader(title, description, actions = '', eyebrow = 'YOUR WORKSPACE') {return `<div class="page-header"><div><p class="eyebrow">${h(eyebrow)}</p><h1>${h(title)}<span class="red-dot">.</span></h1><p>${h(description)}</p></div>${actions ? `<div class="header-actions">${actions}</div>` : ''}</div>`;}
  function empty(title, text, iconName = 'image', action = '') {return `<div class="empty-state"><div class="empty-icon">${icon(iconName)}</div><h3>${h(title)}</h3><p>${h(text)}</p>${action}</div>`;}
  function showModal(title, content, wide = false, flush = false) {
    state.modalVersion++;
    detachModelUpload();
    $('#modal-title').textContent = title;
    $('#modal').classList.toggle('wide', wide);
    $('#modal-content').classList.toggle('flush', flush);
    $('#modal-content').innerHTML = content; icons($('#modal-content'));
    if (!$('#modal').open) $('#modal').showModal();
  }
  function closeModal() {state.modalVersion++; detachModelUpload(); $('#modal').close(); state.modalImage = null; state.modalImageData = null;}
  function bindForm(form, callback) {
    on(form, 'submit', async e => {
      e.preventDefault();
      const submit = $('button[type=submit]', form), error = $('.form-error', form);
      if (submit) submit.disabled = true;
      if (error) error.textContent = '';
      try {await callback(new FormData(form));} catch (err) {if (error) error.textContent = err.message; else throw err;} finally {if (submit) submit.disabled = false;}
    });
  }
  function closeNavigation() {$('#sidebar').classList.remove('open'); $('#nav-scrim').hidden = true; $('#menu-button').setAttribute('aria-expanded', 'false');}
  async function navigate() {
    if (!state.authenticated) return;
    const desired = location.hash.replace(/^#/, '').split('?')[0] || 'overview';
    state.route = Object.hasOwn(pageNames, desired) ? desired : 'overview';
    state.routeToken++;
    const token = state.routeToken;
    document.title = `${pageNames[state.route]} · Image Detector`;
    $('#breadcrumb-current').textContent = pageNames[state.route];
    $$('[data-route]').forEach(el => {const active = el.dataset.route === state.route; el.classList.toggle('active', active); if (active) el.setAttribute('aria-current', 'page'); else el.removeAttribute('aria-current');});
    closeNavigation();
    setPage('<div class="loading-state"><span class="spinner"></span>Loading workspace…</div>');
    try {
      if (state.route === 'overview') await renderOverview(token);
      if (state.route === 'search') await renderSearch(token);
      if (state.route === 'jobs') await renderJobs(token);
      if (state.route === 'models') await renderModels(token);
      if (state.route === 'monitoring') await renderMonitoring(token);
      if (state.route === 'enrollment') await renderEnrollment(token);
      if (state.route === 'tagging') await renderTagging(token);
      if (state.route === 'recognition') await renderRecognition(token);
      if (state.route === 'logs') await renderLogs(token);
    } catch (error) {
      if (token === state.routeToken && state.authenticated) {setPage(empty('This view could not load', error.message, 'alert', '<button id="retry-view" class="button">Try again</button>')); on($('#retry-view'), 'click', navigate);}
    }
  }

  // Overview and resource chart. Chart values are drawn from real server samples.
  async function renderOverview(token) {
    const [data, resources] = await Promise.all([api('/api/overview'), api('/api/resources')]);
    if (token !== state.routeToken) return;
    state.overview = data; state.resources = list(resources.history);
    setPage(pageHeader('A clearer picture', 'Your collection, activity, and system health in one place.', `<button class="button secondary" id="overview-refresh">${icon('refresh')}Refresh</button>`, 'COLLECT / ORGANIZE / DISCOVER') + `
      <section class="stat-grid" aria-label="Collection statistics" id="overview-stats"></section>
      <div class="dashboard-grid">
        <section class="panel"><div class="panel-header"><div><h2>System resources</h2><p>Live usage · updated every 3 seconds</p></div><span class="badge"><span class="status-dot"></span> Live</span></div>
          <div class="resource-values" id="resource-values"></div><div class="chart-area"><canvas id="resource-chart" role="img" aria-label="CPU, memory and disk usage over time"></canvas></div>
          <div class="chart-legend"><span><i class="legend-dot cpu"></i>CPU</span><span><i class="legend-dot memory"></i>Memory</span><span><i class="legend-dot disk"></i>Disk</span></div><div class="resource-footer" id="resource-footer"></div>
        </section>
        <section class="panel engines-panel"><div class="panel-header"><div><h2>Recognition engines</h2><p>Availability on this device</p></div><a href="#recognition" class="icon-button" aria-label="Configure recognition">${icon('settings')}</a></div><div class="engine-list" id="overview-engines"></div></section>
      </div>
      <section class="panel section-gap"><div class="panel-header"><div><h2>Recent collections</h2><p>Durable jobs, ready to pick up where you left off</p></div><a href="#jobs" class="button ghost small">All jobs ${icon('arrow')}</a></div><div id="overview-jobs"></div></section>
      <div class="flow-hint"><span>DuckDuckGo search</span><span class="arrow">→</span><span>Source pages</span><span class="arrow">→</span><span>Validate & deduplicate</span><span class="arrow">→</span><span>Recognize & organize</span></div>`);
    updateOverview(data); updateResources(resources); on($('#overview-refresh'), 'click', async () => {const [o, r] = await Promise.all([api('/api/overview'), api('/api/resources')]); updateOverview(o); updateResources(r); toast('Workspace refreshed.');});
  }
  function updateOverview(data) {
    state.overview = data;
    const c = data.counts || {};
    $('#nav-image-count').textContent = number(c.images);
    $('#nav-running-count').textContent = c.running ? number(c.running) : '';
    updateEnrollmentBadge(c.pending_enrollment);
    if (!$('#overview-stats')) return;
    const stats = [
      ['Images collected', c.images, 'image', 'Validated files in your library', 'accent'],
      ['Active collections', c.running, 'activity', `${number(c.jobs)} collection jobs in total`, ''],
      ['Managed models', c.models, 'users', 'Your subjects and reference photos', ''],
      ['Near duplicates', c.duplicates, 'duplicate', 'Similar images retained for review', '']
    ];
    $('#overview-stats').innerHTML = stats.map(s => `<div class="stat-card ${s[4]}"><div class="stat-label">${s[0]}${icon(s[2])}</div><div class="stat-value">${number(s[1])}</div><div class="stat-note">${s[3]}</div></div>`).join('');
    $('#overview-engines').innerHTML = engineRows(data.capabilities || {});
    const jobs = list(data.recent_jobs);
    $('#overview-jobs').innerHTML = jobs.length ? jobTable(jobs.slice(0, 5), true) : empty('Start your first collection', 'Search DuckDuckGo or add source URLs. Choose the limits, then let Image Detector build your library.', 'layers', '<button class="button primary" id="first-collection">Create collection</button>');
    on($('#first-collection'), 'click', () => openJobForm());
    bindJobActions($('#overview-jobs'));
  }
  function engineRows(capabilities) {
    return [['faces', 'Face detection', 'YuNet', 'scan'], ['face_matching', 'Reference matching', 'SFace', 'users'], ['objects', 'Object detection', 'Object labels & boxes', 'box']].map(([key, title, subtitle, name]) => {
      const item = capabilities[key] || {};
      return `<div class="engine-row"><span class="engine-icon">${icon(name)}</span><div><h3>${title}</h3><p>${h(subtitle)}</p></div>${badge(item.available ? 'ready' : 'unavailable')}</div>`;
    }).join('');
  }
  function updateResources(data) {
    state.resources = list(data.history);
    const current = data.current || state.resources.at(-1) || {};
    if (!$('#resource-values')) return;
    $('#resource-values').innerHTML = [['CPU', current.cpu], ['Memory', current.memory], ['Disk', current.disk]].map(([name, value]) => `<div class="resource-value"><small>${name}</small><strong>${value == null ? '—' : Number(value).toFixed(1)}</strong><span>${value == null ? '' : '%'}</span></div>`).join('');
    $('#resource-footer').innerHTML = `<span>App memory <strong>${bytes(current.rss)}</strong></span><span>↓ ${bytes(current.download_bps)}/s &nbsp; ↑ ${bytes(current.upload_bps)}/s</span>`;
    drawChart($('#resource-chart'), state.resources);
  }
  function drawChart(canvas, samples) {
    if (!canvas) return;
    const box = canvas.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.max(1, box.width * dpr); canvas.height = Math.max(1, box.height * dpr);
    const ctx = canvas.getContext('2d'); ctx.scale(dpr, dpr);
    const w = box.width, height = box.height, left = 33, right = 6, top = 8, bottom = 23;
    const plotW = w - left - right, plotH = height - top - bottom;
    ctx.font = '9px system-ui'; ctx.textAlign = 'right';
    [0, 25, 50, 75, 100].forEach(value => {const y = top + plotH * (1 - value / 100); ctx.strokeStyle = '#342e35'; ctx.setLineDash([3, 5]); ctx.beginPath(); ctx.moveTo(left, y); ctx.lineTo(w - right, y); ctx.stroke(); ctx.fillStyle = '#817583'; ctx.fillText(`${value}%`, left - 7, y + 3);});
    ctx.setLineDash([]);
    if (!samples.length) {ctx.fillStyle = '#a396a3'; ctx.textAlign = 'center'; ctx.fillText('Resource samples will appear here', w / 2, height / 2); return;}
    const points = samples.slice(-120);
    [['cpu', '#ef6270'], ['memory', '#c6a8e0'], ['disk', '#a7c9a4']].forEach(([key, color]) => {
      ctx.strokeStyle = color; ctx.lineWidth = 1.8; ctx.beginPath(); let started = false;
      points.forEach((sample, i) => {if (sample[key] == null) {started = false; return;} const x = left + (points.length === 1 ? plotW : i / (points.length - 1) * plotW), y = top + (1 - Math.max(0, Math.min(100, Number(sample[key]))) / 100) * plotH; if (!started) ctx.moveTo(x, y); else ctx.lineTo(x, y); started = true;});
      ctx.stroke();
    });
    ctx.fillStyle = '#817583'; ctx.textAlign = 'left'; ctx.fillText(clock(points[0].created_at), left, height - 3); ctx.textAlign = 'right'; ctx.fillText(clock(points.at(-1).created_at), w - right, height - 3);
  }

  // Library search: textual relevance, recognized labels, and explicit user feedback.
  async function renderSearch(token) {
    await Promise.all([loadModels(), loadJobs()]);
    if (token !== state.routeToken) return;
    const f = state.filters, collection = state.models.find(m => String(m.id) === String(f.model_id));
    setPage(pageHeader(collection?.name || 'Find your focus', 'Search your collected images by title, tags, recognized objects, or model.', `<button id="upload-button" class="button secondary">${icon('upload')}Import images</button><input id="upload-input" type="file" multiple accept="image/*" hidden>`, 'IMAGE LIBRARY') + `
      <form id="search-form"><div class="search-toolbar"><div class="search-input-wrap"><span>${icon('search')}</span><label class="sr-only" for="search-query">Search your image library</label><input id="search-query" name="q" type="search" value="${h(f.q || '')}" placeholder="Try a subject, object, tag, or title…"></div><button class="button primary" type="submit">Search</button><button id="toggle-filters" class="button secondary" type="button" aria-expanded="${Object.keys(f).length > 1 ? 'true' : 'false'}" aria-controls="search-filters">${icon('filter')}<span class="button-label">Filters</span></button></div>
      <p class="search-hint">Relevance uses titles, tags, detected objects, and your feedback. To find images on the web, create a collection.</p>
      ${collection ? `<div class="collection-context"><div><strong>${h(collection.name)} collection</strong><p>Imports and search results are collected here. Matching faces enter the review queue before you enroll them as references.</p></div><div class="header-actions"><button id="collect-for-model" class="button small" type="button">${icon('search')}Collect images</button><button id="review-collection-faces" class="button small secondary" type="button">${icon('scan')}Review faces</button></div></div>` : ''}
      <div class="filter-panel" id="search-filters" ${Object.keys(f).length > 1 ? '' : 'hidden'}><div class="filter-grid">
        <div><label for="filter-model">Model collection</label><select id="filter-model" name="model_id">${modelOptions(f.model_id, 'All models')}</select></div>
        <div><label for="filter-job">Search job</label><select id="filter-job" name="job_id"><option value="">All collections</option>${state.jobs.map(j => `<option value="${j.id}" ${String(f.job_id) === String(j.id) ? 'selected' : ''}>${h(j.name)}</option>`).join('')}</select></div>
        <div><label for="filter-object">Detected object</label><input id="filter-object" name="object" value="${h(f.object || '')}" placeholder="e.g. dog, car, person"></div>
        <div><label for="filter-width">Minimum width (px)</label><input id="filter-width" name="min_width" type="number" min="0" max="10000" value="${h(f.min_width || '')}" placeholder="Any"></div>
        <div><label for="filter-height">Minimum height (px)</label><input id="filter-height" name="min_height" type="number" min="0" max="10000" value="${h(f.min_height || '')}" placeholder="Any"></div>
        <div><label for="filter-duplicates">Near duplicates</label><select id="filter-duplicates" name="duplicates"><option value="all" ${!f.duplicates || f.duplicates === 'all' ? 'selected' : ''}>Show all</option><option value="hide" ${f.duplicates === 'hide' ? 'selected' : ''}>Hide near duplicates</option><option value="only" ${f.duplicates === 'only' ? 'selected' : ''}>Near duplicates only</option></select></div>
      </div><div class="filter-bottom"><label class="check-label"><input type="checkbox" name="has_face" value="1" ${f.has_face ? 'checked' : ''}>Has detected face</label><button id="clear-filters" class="link-button" type="button">Reset filters</button></div></div></form>
      <div class="upload-status" id="upload-status" role="status" hidden></div><div class="results-bar"><div id="result-count">Loading images…</div><div class="inline-field"><label for="sort-order" class="sr-only">Sort results</label><select id="sort-order"><option value="relevance">Most relevant</option><option value="newest">Newest first</option><option value="largest">Largest first</option></select></div></div><div id="gallery"></div><div id="pagination"></div>`);
    $('#sort-order').value = f.sort || 'relevance';
    on($('#search-form'), 'submit', async e => {e.preventDefault(); const data = new FormData(e.currentTarget); state.filters = Object.fromEntries([...data.entries()].filter(([, v]) => v !== '')); state.filters.sort = $('#sort-order').value; state.galleryPage = 1; await loadGallery();});
    on($('#sort-order'), 'change', async e => {state.filters.sort = e.target.value; state.galleryPage = 1; await loadGallery();});
    on($('#toggle-filters'), 'click', () => {const panel = $('#search-filters'); panel.hidden = !panel.hidden; $('#toggle-filters').setAttribute('aria-expanded', String(!panel.hidden));});
    on($('#clear-filters'), 'click', async () => {state.filters = {}; state.galleryPage = 1; await renderSearch(state.routeToken);});
    on($('#upload-button'), 'click', () => $('#upload-input').click());
    on($('#upload-input'), 'change', uploadImages);
    on($('#collect-for-model'), 'click', () => openJobForm(null, '', collection.id));
    on($('#review-collection-faces'), 'click', () => openEnrollment(collection.id));
    await loadGallery();
  }
  function modelOptions(selected, label = 'Unassigned', requireConsent = false) {return `<option value="">${h(label)}</option>${state.models.filter(m => !requireConsent || m.consent).map(m => `<option value="${m.id}" ${String(selected) === String(m.id) ? 'selected' : ''}>${h(m.name)}</option>`).join('')}`;}
  function faceLabel(face) {
    if (typeof face?.label === 'string' && face.label.trim()) return face.label;
    if (face?.identity_status === 'conflict') return 'Conflicting model labels';
    const name = typeof face?.model_name === 'string' ? face.model_name : '';
    if (name && ['enrolled', 'confirmed'].includes(face.identity_status)) return name;
    if (name && ['pending', 'suggested'].includes(face.identity_status)) return `${name} (${face.identity_status})`;
    return 'Unknown face';
  }
  function candidateFaceLabel(candidate) {
    if (typeof candidate.label === 'string' && candidate.label.trim()) return candidate.label;
    if (!candidate.model_name) return 'Unknown face';
    return candidate.status === 'confirmed' ? candidate.model_name : `${candidate.model_name} (${candidate.status || 'pending'})`;
  }
  function referenceFaceLabel(reference) {return reference.label || reference.model_name || 'Unknown face';}
  function tagGroupSummary(item, limit = 3) {
    const manual = list(item.tags), automatic = list(item.auto_tags);
    return [['Manual', manual, 'manual'], ['Auto', automatic, 'automatic']].filter(([, tags]) => tags.length).map(([label, tags, kind]) => `<div class="card-tag-group"><span class="tag-group-label">${label}</span>${tags.slice(0, limit).map(tag => `<span class="tag ${kind}" title="${h(`${label} tag: ${tag}`)}">${h(tag)}</span>`).join('')}${tags.length > limit ? `<span class="tag-overflow">+${tags.length - limit}</span>` : ''}</div>`).join('');
  }
  function tagEvidence(item, showTime = true) {
    const tags = list(item.auto_tags), evidence = item.auto_tag_evidence || {};
    const content = tags.length ? `<div class="tag-evidence">${tags.map(tag => {
      const reasons = list(evidence[tag]);
      return `<details class="tag-evidence-item"><summary><span class="tag automatic">${h(tag)}</span><span class="evidence-count">${reasons.length ? `${reasons.length} reason${reasons.length === 1 ? '' : 's'}` : 'Details'}</span></summary><ul>${(reasons.length ? reasons : [{reason: 'Generated from the saved tagging configuration.'}]).map(reason => `<li>${h(typeof reason === 'string' ? reason : reason.reason || reason.message || 'Derived from stored detection or confirmed model evidence.')}</li>`).join('')}</ul></details>`;
    }).join('')}</div>` : '<p class="field-help">No automatic tags are currently recorded. Tags appear when the saved evidence meets your settings and rules.</p>';
    return content + (showTime ? `<p class="field-help">${item.auto_tagged_at ? `Last tagged ${h(time(item.auto_tagged_at))}` : 'This item has not been tagged yet.'}</p>` : '');
  }
  async function loadGallery() {
    const token = state.routeToken;
    const query = new URLSearchParams({...state.filters, page: state.galleryPage, limit: 48});
    const data = await api(`/api/images?${query}`);
    if (state.route !== 'search' || token !== state.routeToken || !$('#gallery')) return;
    state.images = list(data.images);
    $('#result-count').innerHTML = `<strong>${number(data.total)}</strong> ${data.total === 1 ? 'image' : 'images'}${state.filters.q ? ` matching “${h(state.filters.q)}”` : ' in your library'}`;
    $('#gallery').innerHTML = state.images.length ? `<div class="gallery-grid">${state.images.map(imageCard).join('')}</div>` : empty('A little room for discovery', 'No images match this view. Import images, adjust the filters, or start a collection from the web.', 'image', '<button id="empty-new-job" class="button primary">Create collection</button>');
    $$('[data-open-image]', $('#gallery')).forEach(el => on(el, 'click', () => openImage(Number(el.dataset.openImage))));
    $$('[data-feedback]', $('#gallery')).forEach(el => on(el, 'click', async () => {await post(`/api/images/${el.dataset.imageId}/feedback`, {value: Number(el.dataset.feedback)}); await loadGallery();}));
    on($('#empty-new-job'), 'click', () => openJobForm(null, state.filters.q || '', state.filters.model_id || null));
    const pages = Math.max(1, Number(data.pages || 1));
    $('#pagination').innerHTML = pages > 1 ? `<div class="pagination"><button id="previous-page" class="button small" ${state.galleryPage <= 1 ? 'disabled' : ''}>Previous</button><span>Page ${state.galleryPage} of ${pages}</span><button id="next-page" class="button small" ${state.galleryPage >= pages ? 'disabled' : ''}>Next</button></div>` : '';
    on($('#previous-page'), 'click', async () => {state.galleryPage--; await loadGallery();}); on($('#next-page'), 'click', async () => {state.galleryPage++; await loadGallery();});
  }
  function imageCard(image) {
    const title = image.title || `Image ${image.id}`;
    const faces = list(image.faces), objects = list(image.objects);
    const fb = Number(image.feedback || 0);
    return `<article class="image-card"><button class="image-card-button" data-open-image="${image.id}" aria-label="Open ${h(title)}"><div class="image-thumb"><img src="/thumb/${image.id}" alt="${h(title)}" loading="lazy" decoding="async"><div class="image-overlay"><span>${number(image.width)} × ${number(image.height)}</span><span class="image-badges">${faces.length ? `<span class="badge">${faces.length} face${faces.length === 1 ? '' : 's'}</span>` : ''}${image.duplicate_of ? '<span class="badge">Similar</span>' : ''}</span></div></div><div class="image-card-content"><div class="image-card-title">${h(title)}</div><div class="image-card-meta"><span>${objects.length ? h(objects.slice(0, 2).map(o => o.label).join(', ')) : h(image.mime || 'Image')}</span>${state.filters.q ? `<span class="relevance-score">Score ${Number(image.score || 0).toFixed(1)}</span>` : `<span>${bytes(image.bytes)}</span>`}</div><div class="card-tags">${tagGroupSummary(image, 2)}</div></div></button><div class="image-feedback"><button class="${fb === 1 ? 'active' : ''}" data-image-id="${image.id}" data-feedback="${fb === 1 ? 0 : 1}" aria-label="Mark ${h(title)} as relevant" aria-pressed="${fb === 1}">${icon('up')}</button><button class="${fb === -1 ? 'active' : ''}" data-image-id="${image.id}" data-feedback="${fb === -1 ? 0 : -1}" aria-label="Mark ${h(title)} as less relevant" aria-pressed="${fb === -1}">${icon('down')}</button></div></article>`;
  }
  async function uploadImages(e) {
    const files = [...e.target.files]; if (!files.length) return;
    const status = $('#upload-status'); status.hidden = false; $('#upload-button').disabled = true;
    const collectionId = state.filters.model_id;
    const uploadPath = '/api/import' + (collectionId ? `?model_id=${encodeURIComponent(collectionId)}` : '');
    let saved = 0, duplicate = 0, failed = 0;
    try {
      for (let i = 0; i < files.length; i++) {
        status.textContent = `Importing ${i + 1} of ${files.length}: ${files[i].name}`;
        try {const data = await api(uploadPath, {method: 'POST', body: files[i], headers: {'Content-Type': files[i].type || 'application/octet-stream', 'X-Filename': files[i].name.replace(/[^\x20-\x7e]/g, '_')}}); if (data.status === 'saved') saved++; else if (data.status === 'duplicate') duplicate++; else {failed++; toast(`${files[i].name}: ${data.reason || 'Not imported'}`, true);}} catch (err) {failed++; toast(`${files[i].name}: ${err.message}`, true);}
      }
      status.textContent = `Import complete: ${saved} saved, ${duplicate} duplicates, ${failed} skipped or failed.`;
      await loadGallery();
    } finally {if ($('#upload-button')) $('#upload-button').disabled = false; e.target.value = '';}
  }
  async function openImage(id) {
    const data = await api(`/api/images/${id}`); const img = data.image; state.modalImage = id; state.modalImageData = img;
    const faces = list(img.faces), objects = list(img.objects);
    const analysisSummary = img.analysis_status === 'done' ? `${faces.length} detected face${faces.length === 1 ? '' : 's'} · ${objects.length} object${objects.length === 1 ? '' : 's'}` : (faces.length || objects.length) ? `${faces.length} stored face detections · ${objects.length} stored objects` : 'No recognition results are available yet.';
    const source = safeURL(img.page_url || img.source_url);
    showModal(img.title || `Image ${id}`, `<div class="detail-layout"><div class="detail-visual"><div class="image-stage" id="image-stage"><img id="detail-image" src="/media/${id}" alt="${h(img.title || `Image ${id}`)}"><div class="boxes-layer" id="boxes-layer" aria-hidden="true"></div></div></div><div class="detail-sidebar">
      <div class="detail-meta"><span class="badge">Image #${id}</span>${badge(img.analysis_status || 'pending')}<span class="badge">${number(img.width)} × ${number(img.height)}</span><span class="badge">${bytes(img.bytes)}</span>${img.duplicate_of ? `<span class="badge">Similar to #${img.duplicate_of}</span>` : ''}</div>
      ${list(img.collections).length ? `<div class="detail-collections"><span class="field-label">Model collections</span><div class="tag-list">${img.collections.map(m => `<span class="tag">${h(m.name)}</span>`).join('')}</div></div>` : ''}
      <form id="image-edit-form"><div class="field"><label for="image-title">Title</label><input id="image-title" name="title" value="${h(img.title || '')}" maxlength="1000"></div><div class="field"><label for="image-tags">Manual tags</label><input id="image-tags" name="tags" value="${h(list(img.tags).join(', '))}" placeholder="Separate tags with commas"></div><div class="field"><label for="image-model">Assigned model</label><select id="image-model" name="model_id">${modelOptions(img.model_id)}</select></div><p class="form-error" role="alert"></p><button class="button small primary" type="submit">Save details</button></form>
      <div class="detail-section"><div class="tag-section-heading"><h3>Automatic tags</h3><button class="button small secondary" id="retag-image">${icon('refresh')}Retag</button></div>${tagEvidence(img)}<p class="field-help">Generated from detections, confirmed model links, and your <a href="#tagging">tagging rules</a>.</p></div>
      <div class="detail-section"><h3>Relevance feedback</h3><div class="header-actions"><button class="button small ${img.feedback === 1 ? 'active' : ''}" id="detail-relevant" aria-pressed="${img.feedback === 1}">${icon('up')}Relevant</button><button class="button small ${img.feedback === -1 ? 'active' : ''}" id="detail-irrelevant" aria-pressed="${img.feedback === -1}">${icon('down')}Less relevant</button></div>${list(img.relevance_reasons).length ? `<ul class="score-reasons">${img.relevance_reasons.map(r => `<li>${h(r)}</li>`).join('')}</ul>` : '<p class="field-help">Your feedback adjusts ranking within this collection.</p>'}</div>
      <div class="detail-section"><h3>Recognition</h3><p class="small-text muted">${h(analysisSummary)}</p>${img.analysis_error ? `<p class="form-error">${h(img.analysis_error)}</p>` : ''}<div class="tag-list">${objects.map(o => `<span class="tag">${h(o.label)} ${Math.round(Number(o.confidence) * 100)}%</span>`).join('')}</div><label class="check-label"><input id="show-boxes" type="checkbox" checked>Show detection boxes</label><div class="form-actions"><button class="button small" id="analyze-image">${icon('scan')}Analyze again</button><button class="button small secondary" id="refresh-image">${icon('refresh')}Refresh</button></div></div>
      <div class="detail-section"><h3>Face reference</h3><p class="field-help">Enroll the first reference for a model. Matching faces in its collection will then enter the enrollment queue for review.</p>${faces.length ? `<form id="enroll-form"><div class="field"><label for="enroll-face">Detected face</label><select id="enroll-face" name="face_index">${faces.map((face, i) => `<option value="${i}">${h(faceLabel(face))} · Face ${i + 1}</option>`).join('')}</select></div><div class="field"><label for="enroll-model">Approved model</label><select id="enroll-model" name="model_id" required>${modelOptions(null, 'Choose a model', true)}</select></div><p class="form-error" role="alert"></p><button type="submit" class="button small">Enroll reference</button></form>` : '<p class="field-help">Analyze an image with a visible face before enrolling a reference.</p>'}</div>
      ${list(img.matches).length ? `<div class="detail-section"><h3>Face match suggestions</h3>${img.matches.map(m => `<div class="match-card"><div class="match-card-top"><strong>${h(m.model_name || `Model ${m.model_id}`)}</strong>${badge(m.status)}</div><div class="field-help">Face ${Number(m.face_index) + 1} · Similarity ${Number(m.score).toFixed(3)}</div>${m.status === 'suggested' ? `<div class="match-actions"><button class="button" data-match="${m.id}" data-match-action="confirm">Confirm</button><button class="button secondary" data-match="${m.id}" data-match-action="reject">Reject</button></div>` : ''}</div>`).join('')}</div>` : ''}
      <div class="detail-section">${source ? `<div class="detail-source">${icon('external')}<a href="${h(source)}" target="_blank" rel="noopener noreferrer">Open source page</a></div>` : '<p class="field-help">Imported from a local file</p>'}<p class="field-help">Added ${h(time(img.created_at))}</p><a href="/media/${id}" download class="button small secondary">${icon('download')}Download image</a></div>
    </div></div>`, true, true);
    const redraw = () => drawBoxes(img); on($('#detail-image'), 'load', redraw); if ($('#detail-image').complete) redraw();
    on($('#show-boxes'), 'change', e => {$('#boxes-layer').hidden = !e.target.checked;});
    bindForm($('#image-edit-form'), async form => {await patch(`/api/images/${id}`, {title: form.get('title'), tags: tokens(form.get('tags')), model_id: form.get('model_id') ? Number(form.get('model_id')) : null}); toast('Image details saved.'); await openImage(id); if (state.route === 'search') await loadGallery();});
    on($('#detail-relevant'), 'click', async () => {await post(`/api/images/${id}/feedback`, {value: img.feedback === 1 ? 0 : 1}); await openImage(id); if (state.route === 'search') await loadGallery();});
    on($('#detail-irrelevant'), 'click', async () => {await post(`/api/images/${id}/feedback`, {value: img.feedback === -1 ? 0 : -1}); await openImage(id); if (state.route === 'search') await loadGallery();});
    on($('#analyze-image'), 'click', async () => {await post(`/api/images/${id}/analyze`); toast('Image queued for analysis. Refresh its details to see the result.');});
    on($('#refresh-image'), 'click', () => openImage(id));
    on($('#retag-image'), 'click', async e => {e.currentTarget.disabled = true; try {await post(`/api/images/${id}/retag`); await openImage(id); if (state.route === 'search') await loadGallery(); toast('Automatic tags refreshed.');} catch (error) {if ($('#retag-image')) $('#retag-image').disabled = false; throw error;}});
    if ($('#enroll-form')) bindForm($('#enroll-form'), async form => {await post(`/api/images/${id}/enroll`, {model_id: Number(form.get('model_id')), face_index: Number(form.get('face_index'))}); toast('Face reference enrolled. The model collection is queued for matching.'); await loadModels(); await openImage(id);});
    $$('[data-match]').forEach(el => on(el, 'click', async () => {await post(`/api/matches/${el.dataset.match}/${el.dataset.matchAction}`); await openImage(id); toast(el.dataset.matchAction === 'confirm' ? 'Match confirmed.' : 'Match rejected.');}));
  }
  function drawBoxes(img) {
    const el = $('#detail-image'), layer = $('#boxes-layer'); if (!el || !layer) return;
    const w = el.clientWidth, height = el.clientHeight, naturalW = Number(img.width) || el.naturalWidth, naturalH = Number(img.height) || el.naturalHeight;
    if (!naturalW || !naturalH) return;
    const scale = Math.min(w / naturalW, height / naturalH), offsetX = (w - naturalW * scale) / 2, offsetY = (height - naturalH * scale) / 2;
    layer.replaceChildren();
    [...list(img.faces).map((f, i) => ({...f, label: `${faceLabel(f)} · Face ${i + 1}`, kind: 'face'})), ...list(img.objects).map(o => ({...o, kind: 'object'}))].forEach(item => {
      if (!Array.isArray(item.bbox) || item.bbox.length < 4) return;
      const [x, y, bw, bh] = item.bbox.map(Number); if (![x, y, bw, bh].every(Number.isFinite)) return;
      const box = document.createElement('div'); box.className = `detection-box ${item.kind}-box`;
      box.style.left = `${offsetX + x * scale}px`; box.style.top = `${offsetY + y * scale}px`; box.style.width = `${Math.max(0, bw * scale)}px`; box.style.height = `${Math.max(0, bh * scale)}px`;
      const label = document.createElement('span'); label.textContent = item.kind === 'face' ? item.label : `${item.label} ${Math.round(Number(item.confidence || 0) * 100)}%`; label.title = label.textContent; box.append(label); layer.append(box);
    });
  }

  // Job management.
  async function renderJobs(token) {
    await loadJobs(); if (token !== state.routeToken) return;
    setPage(pageHeader('Keep discovery moving', 'Set a search, choose your limits, and follow every collection in real time.', `<button id="new-job" class="button primary">${icon('plus')}New collection</button>`, 'COLLECTION JOBS') + `<div class="callout">${icon('info')}<p>Jobs save their queue as they work. Pause and resume at any time. Recursive collection follows source pages within your depth and domain settings.</p></div><section class="panel section-gap"><div class="panel-header"><h2>All collections</h2><span id="jobs-count" class="count-line"></span></div><div id="jobs-list"></div></section>`);
    updateJobsList(); on($('#new-job'), 'click', () => openJobForm());
  }
  function jobTable(jobs, compact = false) {
    return `<div class="table-wrap"><table class="data-table"><thead><tr><th>Collection</th><th>Status</th><th>Images</th>${compact ? '' : '<th>Queue</th>'}<th>Updated</th><th><span class="sr-only">Actions</span></th></tr></thead><tbody>${jobs.map(j => {
      const counts = j.task_counts || {}, done = Number(counts.done || 0) + Number(counts.skipped || 0), total = Object.values(counts).reduce((a, n) => a + Number(n), 0);
      return `<tr><td><div class="job-name">${h(j.name || j.query || `Collection ${j.id}`)}</div><div class="job-query">${h(j.query || 'Source URL collection')}</div>${j.model_id ? `<div class="job-model">${icon('users')}${h(j.model_name || `Model ${j.model_id}`)}</div>` : ''}</td><td>${badge(j.status)}</td><td><strong>${number(j.downloaded)}</strong><div class="job-query">${number(j.duplicates)} duplicate${j.duplicates === 1 ? '' : 's'}</div></td>${compact ? '' : `<td><span>${number(done)} / ${number(total)}</span><div class="task-progress"><span style="width:${total ? Math.min(100, done / total * 100) : 0}%"></span></div>${Number(counts.failed || j.failed) ? `<button class="link-button small-text" data-job="${j.id}" data-action="failures">${number(counts.failed || j.failed)} failed</button>` : ''}</td>`}<td class="nowrap muted">${h(time(j.updated_at))}</td><td><div class="table-actions">${['running', 'queued'].includes(j.status) ? `<button class="icon-button" data-job="${j.id}" data-action="pause" aria-label="Pause ${h(j.name)}" title="Pause">${icon('pause')}</button>` : ''}${['paused', 'error', 'cancelled'].includes(j.status) ? `<button class="icon-button" data-job="${j.id}" data-action="resume" aria-label="Resume ${h(j.name)}" title="Resume">${icon('play')}</button>` : ''}<button class="icon-button" data-job="${j.id}" data-action="details" aria-label="Manage ${h(j.name)}" title="Manage collection">${icon('settings')}</button></div></td></tr>`;
    }).join('')}</tbody></table></div>`;
  }
  function updateJobsList() {
    if (!$('#jobs-list')) return;
    $('#jobs-count').textContent = `${state.jobs.length} collection${state.jobs.length === 1 ? '' : 's'}`;
    $('#jobs-list').innerHTML = state.jobs.length ? jobTable(state.jobs) : empty('Your next discovery starts here', 'Collect images from a DuckDuckGo query, a list of image URLs, or source pages.', 'layers', '<button class="button primary" id="jobs-empty-create">Create collection</button>');
    bindJobActions($('#jobs-list')); on($('#jobs-empty-create'), 'click', () => openJobForm());
  }
  function bindJobActions(root) {$$('[data-job][data-action]', root).forEach(el => on(el, 'click', () => jobAction(Number(el.dataset.job), el.dataset.action)));}
  async function jobAction(id, action) {
    const job = state.jobs.find(j => j.id === id) || list(state.overview?.recent_jobs).find(j => j.id === id);
    if (action === 'details') {openJobDetails(job); return;}
    if (action === 'failures') {await openFailedTasks(id); return;}
    if (action === 'edit') {return openJobForm(job);}
    if (action === 'delete') {
      if (!window.confirm('Delete this job and its queue? Downloaded images remain in the library.')) return;
      await remove(`/api/jobs/${id}`); closeModal(); toast('Collection job deleted.');
    } else {
      if (action === 'cancel' && !window.confirm('Cancel this collection? Its downloaded images remain in the library.')) return;
      await post(`/api/jobs/${id}/${action}`); toast(({pause: 'Collection paused.', resume: 'Collection resumed.', cancel: 'Collection cancelled.', retry: 'Failed tasks queued for retry.', clone: 'Collection cloned.'})[action] || 'Collection updated.');
    }
    await loadJobs();
    if (state.route === 'jobs') updateJobsList();
    if (state.route === 'overview') updateOverview(await api('/api/overview'));
    if ($('#modal').open && $('#job-details')) {const updated = state.jobs.find(j => j.id === id); if (updated) openJobDetails(updated);}
  }
  function openJobDetails(job) {
    if (!job) throw new Error('Collection no longer exists. Refresh the jobs list.');
    const config = job.config || {}, counts = job.task_counts || {};
    showModal(job.name || `Collection ${job.id}`, `<div id="job-details">${job.model_id ? `<p class="field-help">Model collection: <strong>${h(job.model_name || `Model ${job.model_id}`)}</strong></p>` : ''}<p class="modal-description">${h(job.query || 'Collection from source URLs')}</p><div class="header-actions">${badge(job.status)}<span class="badge">${number(job.downloaded)} saved</span><span class="badge">${number(job.duplicates)} duplicates</span><span class="badge">${number(job.filtered)} filtered</span></div><div class="form-divider"></div><div class="form-grid"><div class="field"><span class="field-label">Limits</span><p class="small-text">${number(config.max_images)} images · ${number(config.max_pages)} pages · depth ${number(config.max_depth)}</p></div><div class="field"><span class="field-label">Workers / request delay</span><p class="small-text">${number(config.workers)} workers · ${h(config.per_host_delay ?? 2)}s per host</p></div><div class="field"><span class="field-label">Task queue</span><p class="small-text muted">${Object.entries(counts).map(([k, v]) => `${number(v)} ${h(k)}`).join(' · ') || 'Not yet seeded'}</p></div><div class="field"><span class="field-label">Created</span><p class="small-text muted">${h(time(job.created_at))}</p></div></div>${job.last_error ? `<div class="callout warning">${icon('alert')}<p>${h(job.last_error)}</p></div>` : ''}<div class="form-actions"><button class="button secondary left-action" data-job="${job.id}" data-action="failures">View failed tasks</button>${['paused', 'queued'].includes(job.status) ? `<button class="button" data-job="${job.id}" data-action="edit">${icon('edit')}Edit</button>` : ''}${['running', 'queued'].includes(job.status) ? `<button class="button" data-job="${job.id}" data-action="pause">${icon('pause')}Pause</button>` : ''}${['paused', 'error', 'cancelled'].includes(job.status) ? `<button class="button primary" data-job="${job.id}" data-action="resume">${icon('play')}Resume</button>` : ''}<button class="button" data-job="${job.id}" data-action="clone">${icon('duplicate')}Clone</button></div><div class="form-actions">${['paused', 'error', 'completed', 'cancelled'].includes(job.status) ? `<button class="button danger left-action" data-job="${job.id}" data-action="delete">${icon('trash')}Delete job</button>` : ''}${['queued', 'running', 'paused', 'error'].includes(job.status) ? `<button class="button secondary" data-job="${job.id}" data-action="cancel">Cancel collection</button>` : ''}${Number(counts.failed || job.failed) && !['running', 'queued'].includes(job.status) ? `<button class="button primary" data-job="${job.id}" data-action="retry">${icon('refresh')}Retry failed</button>` : ''}</div></div>`);
    bindJobActions($('#modal-content'));
  }
  async function openFailedTasks(id) {
    const data = await api(`/api/jobs/${id}/tasks?status=failed`); const tasks = list(data.tasks); const job = state.jobs.find(j => j.id === id); const retryable = !['running', 'queued'].includes(job?.status);
    showModal('Failed tasks', `<p class="modal-description">Completed work stays intact when you retry failed tasks.${retryable ? '' : ' Pause the collection and wait for active requests to finish before retrying.'}</p>${tasks.length ? tasks.map(t => `<div class="task-card"><div class="task-card-top"><span>${badge(t.kind)} <span class="muted">Task #${t.id}</span></span><span class="subtle">${number(t.attempts)} attempts</span></div><div class="task-url">${h(t.url)}</div><div class="task-error">${h(t.error || 'No error message recorded.')}</div></div>`).join('') : empty('No failed tasks', 'This collection has no tasks currently marked as failed.', 'check')}<div class="form-actions">${tasks.length && retryable ? `<button class="button primary" id="retry-all-failed">${icon('refresh')}Retry all failed</button>` : ''}</div>`);
    on($('#retry-all-failed'), 'click', async () => {await jobAction(id, 'retry'); closeModal();});
  }
  function field(id, label, type, value, attrs = '', help = '') {return `<div class="field"><label for="${id}">${label}</label><input id="${id}" name="${id}" type="${type}" value="${h(value)}" ${attrs}>${help ? `<p class="field-help">${help}</p>` : ''}</div>`;}
  async function openJobForm(job = null, query = '', modelId = null) {
    await loadModels();
    const selectedId = job?.model_id ?? modelId ?? (state.route === 'search' ? state.filters.model_id : null);
    const selectedModel = state.models.find(m => String(m.id) === String(selectedId));
    let previousDefault = selectedModel?.name || '';
    const initialName = job?.name ?? previousDefault;
    const initialQuery = job?.query ?? (query || selectedModel?.default_query || previousDefault);
    const c = {workers: 3, max_images: 200, max_pages: 100, max_depth: 1, min_width: 200, min_height: 200, max_bytes: 20971520, max_tasks: 3000, per_host_delay: 2, near_duplicate_distance: 4, follow_pages: true, same_domain: true, analyze: true, safesearch: 'moderate', formats: ['JPEG', 'PNG', 'WEBP', 'GIF'], ...(job?.config || {})};
    showModal(job ? 'Edit collection' : 'New collection', `<p class="modal-description">Search DuckDuckGo, supply source URLs, or use both. Images are checked, deduplicated, and saved to your local library.</p><form id="job-form"><div class="field"><label for="job-model">Model collection</label><select id="job-model" name="model_id" ${job ? 'disabled' : ''}>${modelOptions(selectedId, 'General collection')}</select><p class="field-help">${job ? 'The linked model stays fixed for this job. Create a new job for another collection.' : 'Selecting a model uses its name for the collection and DuckDuckGo query. You can edit either field.'}</p></div><div class="form-grid">${field('name', 'Collection name', 'text', initialName, 'maxlength="200" placeholder="Give this collection a name"')}${field('query', 'DuckDuckGo search query', 'text', initialQuery, `maxlength="500" placeholder="e.g. mountain landscapes" ${job ? 'readonly' : ''}`)}<div class="field span-2"><label for="seed_urls">Starting URLs <span class="subtle">(optional, one per line)</span></label><textarea id="seed_urls" name="seed_urls" rows="2" placeholder="https://example.com/gallery" ${job ? 'readonly' : ''}>${h(list(c.seed_urls).join('\n'))}</textarea><p class="field-help">${job ? 'Create a new collection to change its query or starting URLs.' : 'Public image URLs and web pages. At least a search query or starting URL is required.'}</p></div>${field('max_images', 'Maximum images', 'number', c.max_images, 'min="1" max="10000" required')}${field('workers', 'Parallel workers', 'number', c.workers, 'min="1" max="8" required', 'Start with 2–3 workers on a phone.')}${field('max_depth', 'Recursive page depth', 'number', c.max_depth, 'min="0" max="5" required')}${field('max_pages', 'Maximum source pages', 'number', c.max_pages, 'min="1" max="2000" required')}</div><div class="check-group"><label class="check-label"><input type="checkbox" name="follow_pages" ${c.follow_pages ? 'checked' : ''}>Follow source pages</label><label class="check-label"><input type="checkbox" name="same_domain" ${c.same_domain ? 'checked' : ''}>Stay on each source site</label><label class="check-label"><input type="checkbox" name="analyze" ${c.analyze ? 'checked' : ''}>Analyze saved images</label></div><details class="advanced"><summary>Image filters and collection limits</summary><div class="advanced-content"><div class="form-grid">${field('min_width', 'Minimum width (px)', 'number', c.min_width, 'min="0" max="10000" required')}${field('min_height', 'Minimum height (px)', 'number', c.min_height, 'min="0" max="10000" required')}${field('max_mb', 'Maximum file size (MB)', 'number', c.max_bytes / 1048576, 'min="0.01" max="50" step="0.01" required')}${field('near_duplicate_distance', 'Near duplicate sensitivity', 'number', c.near_duplicate_distance, 'min="0" max="16" required', 'dHash distance. Lower values require a closer match; similar files are retained.')}<div class="field"><label for="safesearch">DuckDuckGo Safe Search</label><select id="safesearch" name="safesearch"><option value="on" ${c.safesearch === 'on' ? 'selected' : ''}>Strict</option><option value="moderate" ${c.safesearch === 'moderate' ? 'selected' : ''}>Moderate</option><option value="off" ${c.safesearch === 'off' ? 'selected' : ''}>Off</option></select></div>${field('per_host_delay', 'Delay per host (seconds)', 'number', c.per_host_delay, 'min="0.5" max="60" step="0.5" required')}${field('include_terms', 'Include any of these terms', 'text', list(c.include_terms).join(', '), 'placeholder="Comma-separated terms"')}${field('exclude_terms', 'Exclude these terms', 'text', list(c.exclude_terms).join(', '), 'placeholder="Comma-separated terms"')}${field('allowed_domains', 'Allowed domains', 'text', list(c.allowed_domains).join(', '), 'placeholder="example.com, example.org"')}${field('blocked_domains', 'Blocked domains', 'text', list(c.blocked_domains).join(', '), 'placeholder="example.com"')}${field('max_tasks', 'Maximum queued tasks', 'number', c.max_tasks, 'min="100" max="30000" required')}</div><div class="field"><span class="field-label">Accepted image formats</span><div class="check-group">${['JPEG', 'PNG', 'WEBP', 'GIF', 'AVIF', 'HEIF'].map(format => `<label class="check-label"><input type="checkbox" name="formats" value="${format}" ${list(c.formats).includes(format) ? 'checked' : ''}>${format}</label>`).join('')}</div><p class="field-help">AVIF and HEIF require a compatible decoder on this device. File content determines the actual format.</p></div></div></details><p class="field-help section-gap">Search limits and site robots policies apply. Blocked or rate-limited requests appear in the job details and logs.</p><p class="form-error" role="alert"></p><div class="form-actions"><button class="button secondary" type="button" id="cancel-job-form">Cancel</button><button class="button primary" type="submit">${icon(job ? 'check' : 'play')}${job ? 'Save changes' : 'Start collection'}</button></div></form>`);
    on($('#cancel-job-form'), 'click', closeModal);
    on($('#job-model'), 'change', e => {
      const model = state.models.find(m => String(m.id) === e.target.value);
      const nextDefault = model?.name || '';
      for (const selector of ['#name', '#query']) {
        const input = $(selector, $('#job-form'));
        if (!input.value.trim() || input.value.trim() === previousDefault) input.value = nextDefault;
      }
      previousDefault = nextDefault;
    });
    bindForm($('#job-form'), async form => {
      const config = {};
      for (const key of ['workers', 'max_images', 'max_pages', 'max_depth', 'min_width', 'min_height', 'near_duplicate_distance', 'per_host_delay', 'max_tasks']) config[key] = Number(form.get(key));
      config.max_bytes = Math.round(Number(form.get('max_mb')) * 1048576);
      for (const key of ['include_terms', 'exclude_terms', 'allowed_domains', 'blocked_domains']) config[key] = tokens(form.get(key));
      config.seed_urls = String(form.get('seed_urls') || '').split(/\n/).map(v => v.trim()).filter(Boolean);
      for (const key of ['follow_pages', 'same_domain', 'analyze']) config[key] = form.has(key);
      config.formats = form.getAll('formats'); config.safesearch = form.get('safesearch');
      const queryValue = String(form.get('query') || '').trim();
      if (!queryValue && !config.seed_urls.length && !form.get('model_id')) throw new Error('Enter a search query or at least one starting URL.');
      if (!config.formats.length) throw new Error('Choose at least one image format.');
      if (job) await patch(`/api/jobs/${job.id}`, {name: form.get('name'), config}); else await post('/api/jobs', {name: form.get('name'), query: queryValue, model_id: form.get('model_id') ? Number(form.get('model_id')) : null, ...config});
      closeModal(); toast(job ? 'Collection settings saved.' : 'Collection created. Its progress is shown in Collection jobs.'); await loadJobs();
      if (state.route === 'jobs') updateJobsList(); else {location.hash = 'jobs';}
    });
  }

  // Named subjects and explicit reference enrollment.
  async function renderModels(token) {
    await loadModels(); if (token !== state.routeToken) return;
    setPage(pageHeader('Give your collection context', 'Each model has a named collection, a ready-to-use search, and reviewed face references.', `<button class="button primary" id="add-model">${icon('plus')}Add model</button>`, 'MODEL MANAGER') + `<div class="callout">${icon('users')}<p>Use Collect images to search with a model’s name. Faces matching its enrolled references enter the enrollment queue, where you can confirm them together.</p></div><div id="model-list" class="section-gap"></div>`);
    updateModels(); on($('#add-model'), 'click', () => openModelForm());
  }
  function updateModels() {
    if (!$('#model-list')) return;
    $('#model-list').innerHTML = state.models.length ? `<div class="models-grid">${state.models.map(m => `<article class="panel model-card"><div class="model-card-top"><div class="model-avatar">${h(String(m.name).split(/\s+/).slice(0, 2).map(s => s[0]).join('').toUpperCase())}</div><div><h2>${h(m.name)}</h2>${badge(m.consent ? 'approved' : 'not enrolled')}</div><button class="icon-button" data-edit-model="${m.id}" aria-label="Edit ${h(m.name)}">${icon('edit')}</button></div><p class="model-notes">${h(m.notes || 'No notes added.')}</p>${modelContactSummary(m)}<div class="model-tag-groups">${tagGroupSummary(m, 4)}</div><button class="link-button tag-evidence-link" data-model-tags="${m.id}">View automatic tag evidence ${icon('chevron')}</button><div class="model-stats"><span><strong>${number(m.collection_count ?? m.image_count)}</strong>collection images</span><span><strong>${number(m.reference_count)}</strong>face references</span><span><strong>${number(m.pending_enrollment_count)}</strong>pending review</span></div><div class="model-actions"><button class="button small primary" data-collect-model="${m.id}">${icon('search')}Collect images</button><button class="button small secondary" data-upload-model="${m.id}">${icon('upload')}Upload photos</button><button class="button small" data-view-model="${m.id}">${icon('image')}Images</button><button class="button small secondary" data-monitor-model="${m.id}">${icon('search')}Monitor</button><button class="button small secondary" data-refs-model="${m.id}">${icon('scan')}References</button><button class="button small secondary" data-enrollment-model="${m.id}">${icon('check')}Review faces${m.pending_enrollment_count ? ` <span class="review-count">${number(m.pending_enrollment_count)}</span>` : ''}</button><button class="button small secondary" data-scan-model="${m.id}" ${!m.consent || !m.reference_count ? 'disabled' : ''} title="Scan existing collection images for matching faces">${icon('refresh')}Scan collection</button></div></article>`).join('')}</div>` : `<section class="panel">${empty('A place for every subject', 'Add a model, then assign images or enroll an approved face reference from an image’s detail view.', 'users', '<button class="button primary" id="empty-add-model">Add your first model</button>')}</section>`;
    on($('#empty-add-model'), 'click', () => openModelForm());
    $$('[data-collect-model]').forEach(el => on(el, 'click', () => openJobForm(null, '', Number(el.dataset.collectModel))));
    $$('[data-enrollment-model]').forEach(el => on(el, 'click', () => openEnrollment(Number(el.dataset.enrollmentModel))));
    $$('[data-scan-model]').forEach(el => on(el, 'click', async () => {el.disabled = true; try {const result = await post(`/api/models/${el.dataset.scanModel}/scan`); toast(`${number(result.queued)} collection images queued for matching.`);} finally {el.disabled = false;}}));
    $$('[data-edit-model]').forEach(el => on(el, 'click', () => openModelForm(state.models.find(m => m.id === Number(el.dataset.editModel)))));
    $$('[data-upload-model]').forEach(el => on(el, 'click', () => {openModelForm(state.models.find(m => m.id === Number(el.dataset.uploadModel))); $('#model-photos')?.focus();}));
    $$('[data-view-model]').forEach(el => on(el, 'click', () => {state.filters = {model_id: el.dataset.viewModel}; state.galleryPage = 1; location.hash = 'search';}));
    $$('[data-monitor-model]').forEach(el => on(el, 'click', () => openMonitoring(Number(el.dataset.monitorModel))));
    $$('[data-refs-model]').forEach(el => on(el, 'click', () => openReferences(Number(el.dataset.refsModel))));
    $$('[data-model-tags]').forEach(el => on(el, 'click', () => openModelTags(Number(el.dataset.modelTags))));
  }
  function modelContactSummary(model) {
    const fields = [['Possible aliases', model.aliases], ['Phone', model.phone_numbers], ['Email', model.email_addresses], ['Social accounts', list(model.social_accounts).map(account => `${account.platform}: ${account.username}`)]];
    const rows = fields.filter(([, values]) => list(values).length).map(([label, values]) => `<div><dt>${label}</dt><dd title="${h(values.join(' · '))}">${h(values.slice(0, 2).join(' · '))}${values.length > 2 ? ` <span class="subtle">+${values.length - 2} more</span>` : ''}</dd></div>`);
    return rows.length ? `<dl class="model-contacts">${rows.join('')}</dl>` : '';
  }
  function modelUploadActive(session) {return state.modelUpload === session && session.active && $('#modal').open && !!$('#model-form');}
  function releaseModelPhotoPreview(file) {if (file.preview) {URL.revokeObjectURL(file.preview); file.preview = '';}}
  function detachModelUpload() {
    const session = state.modelUpload; if (!session) return;
    session.active = false; session.files.forEach(releaseModelPhotoPreview); state.modelUpload = null;
  }
  function modelPhotoPreview(file) {
    if (!file.preview && file.file && file.status !== 'invalid' && typeof URL.createObjectURL === 'function') file.preview = URL.createObjectURL(file.file);
    return file.preview;
  }
  function modelCreationToken() {
    if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') return crypto.randomUUID();
    if (typeof crypto !== 'undefined' && typeof crypto.getRandomValues === 'function') return Array.from(crypto.getRandomValues(new Uint8Array(24)), value => value.toString(16).padStart(2, '0')).join('');
    throw new Error('This browser cannot generate a secure model request ID. Open the app in a current browser.');
  }
  function openModelForm(model = null) {
    const session = (model && state.modelUploadDrafts.get(Number(model.id))) || {creationToken: model ? null : modelCreationToken(), modelId: model?.id || null, model: model || null, files: [], nextFileId: 0, rows: [], rowsLoaded: false, rowsError: '', rowErrors: new Map(), selection: new Map(), actions: new Set(), fetching: false, request: 0, busy: false, active: false, stopped: false, formError: '', message: ''};
    if (model && !session.busy) session.model = model;
    const profile = session.model || model;
    if (!session.socialAccounts) session.socialAccounts = list(profile?.social_accounts).map(account => ({platform: account.platform, username: account.username}));
    showModal(profile ? 'Edit model' : 'Add model', `<form id="model-form">
      <div class="field"><label for="model-name">Name</label><input id="model-name" name="name" value="${h(profile?.name || '')}" required maxlength="200" placeholder="Model or subject name"><p class="field-help">This is also the collection name, the face label, and the default DuckDuckGo query.</p></div>
      <div class="field"><label for="model-aliases">Possible aliases</label><textarea id="model-aliases" name="aliases" rows="2" maxlength="20000" placeholder="One possible alias per line">${h(list(profile?.aliases).join('\n'))}</textarea><p class="field-help">Separate aliases with a new line or comma. The primary name above remains the collection and face label.</p></div>
      <div class="form-grid model-contact-fields"><div class="field"><label for="model-phones">Phone numbers</label><textarea id="model-phones" name="phone_numbers" rows="2" maxlength="20000" placeholder="One phone number per line">${h(list(profile?.phone_numbers).join('\n'))}</textarea><p class="field-help">One number per line; country codes and extensions are kept.</p></div><div class="field"><label for="model-emails">Email addresses</label><textarea id="model-emails" name="email_addresses" rows="2" maxlength="20000" placeholder="One email address per line">${h(list(profile?.email_addresses).join('\n'))}</textarea><p class="field-help">Separate addresses with a new line or comma.</p></div></div>
      <section class="model-social-section" aria-labelledby="model-social-heading"><div class="model-photo-heading"><div><h3 id="model-social-heading">Social accounts</h3><p class="field-help">Save multiple usernames per platform, including custom platforms and federation handles.</p></div><button id="add-model-social" class="button secondary small" type="button">${icon('plus')}Add account</button></div><datalist id="model-social-platforms">${['Instagram', 'Facebook', 'X', 'TikTok', 'YouTube', 'Bluesky', 'Mastodon', 'Threads', 'LinkedIn', 'Pinterest'].map(platform => `<option value="${platform}"></option>`).join('')}</datalist><div id="model-social-rows"></div></section>
      <div class="field"><label for="model-notes">Notes</label><textarea id="model-notes" name="notes" maxlength="10000" placeholder="Useful context for this subject">${h(profile?.notes || '')}</textarea></div><div class="field"><label for="model-tags">Manual tags</label><input id="model-tags" name="tags" value="${h(list(profile?.tags).join(', '))}" placeholder="Separate tags with commas"></div>
      ${profile ? `<div class="detail-section"><h3>Automatic collection tags</h3>${tagEvidence(profile)}</div>` : ''}
      <div class="form-divider"></div><label class="check-label"><input id="model-consent" name="consent" type="checkbox" ${profile?.consent ? 'checked' : ''}>I have permission to enroll this person’s face references for matching.</label><p class="field-help">Leave this unchecked for a model without face references, or switch off reference enrollment below.</p>
      <section class="model-photo-uploader" aria-labelledby="model-photo-heading"><div class="model-photo-heading"><div><h3 id="model-photo-heading">Add photos</h3><p class="field-help">Choose photos already approved for this model. A single detected face is enrolled automatically; a group photo asks you to choose the exact face.</p></div>${icon('upload')}</div>
      <div class="field"><label for="model-photos">Photos to upload</label><input id="model-photos" name="photos" type="file" accept="image/*" multiple aria-describedby="model-photo-limits"><p id="model-photo-limits" class="field-help">Up to 50 photos per batch · 50 MiB per photo. Exact duplicates reuse the existing photo.</p></div>
      <label class="check-label"><input id="model-photo-assign" name="assign_photos" type="checkbox" ${session.options?.assign === false ? '' : 'checked'}>Assign uploaded photos to this model</label>
      <label class="check-label"><input id="model-photo-enroll" name="enroll_photos" type="checkbox" ${session.options?.enroll === false ? '' : 'checked'}>Enroll detected faces as references</label><p class="field-help">These options apply to the next uploads. Every uploaded photo joins this collection. An existing assignment to another model is kept and shown below.</p>
      <div id="model-local-files" class="model-local-files"></div><p id="model-upload-state" class="field-help" role="status" aria-live="polite"></p><progress id="model-upload-progress" max="1" value="0" aria-label="Photo upload progress" hidden></progress><button id="retry-model-photos" class="button secondary small" type="button" hidden>${icon('refresh')}Retry failed uploads</button></section>
      <p id="model-form-error" class="form-error" role="alert"></p><div class="form-actions">${profile ? `<button class="button danger left-action" id="delete-model" type="button">${icon('trash')}Delete model</button>` : ''}<button class="button secondary" id="cancel-model" type="button">${session.modelId ? 'Close' : 'Cancel'}</button><button id="save-model" class="button primary" type="submit">${profile ? 'Save model' : 'Create model'}</button></div>
      </form><section id="model-reference-section" class="model-reference-section" aria-labelledby="model-reference-heading" ${session.modelId ? '' : 'hidden'}><div class="model-photo-heading"><div><h3 id="model-reference-heading">Uploaded reference photos</h3><p id="model-reference-count" class="field-help">Loading saved results…</p></div><button id="refresh-model-uploads" class="button secondary small" type="button">${icon('refresh')}Refresh</button></div><p class="field-help">Once a photo is uploaded, face processing continues after this window closes or the server restarts. Reopen Upload photos to choose faces or retry processing.</p><div id="model-reference-uploads"></div></section>`, true);
    state.modelUpload = session; session.active = true;
    on($('#cancel-model'), 'click', closeModal);
    on($('#model-photos'), 'change', event => addModelPhotos(session, event.target.files));
    on($('#add-model-social'), 'click', () => {if (session.busy || !modelUploadActive(session) || session.socialAccounts.length >= 100) return; syncModelSocialAccounts(session); session.socialAccounts.push({platform: '', username: ''}); renderModelSocialAccounts(session); $(`#model-social-platform-${session.socialAccounts.length - 1}`)?.focus();});
    on($('#model-form'), 'submit', event => {event.preventDefault(); return saveModelWithPhotos(session, new FormData(event.currentTarget));});
    on($('#retry-model-photos'), 'click', () => saveModelWithPhotos(session, new FormData($('#model-form')), true));
    on($('#refresh-model-uploads'), 'click', () => refreshModelReferenceUploads(session));
    on($('#delete-model'), 'click', async () => {if (session.busy || !window.confirm('Delete this model and its face references? The images remain in the library.')) return; await remove(`/api/models/${session.modelId}`); session.stopped = true; state.modelUploadDrafts.delete(Number(session.modelId)); if (modelUploadActive(session)) closeModal(); await loadModels(); if (state.route === 'models') updateModels(); toast('Model deleted.');});
    renderModelSocialAccounts(session); renderModelLocalFiles(session); renderModelReferenceUploads(session);
    if (session.modelId) refreshModelReferenceUploads(session);
  }
  function syncModelSocialAccounts(session) {
    if (!modelUploadActive(session)) return;
    session.socialAccounts = session.socialAccounts.map((account, index) => ({platform: $(`#model-social-platform-${index}`)?.value ?? account.platform, username: $(`#model-social-username-${index}`)?.value ?? account.username}));
  }
  function renderModelSocialAccounts(session) {
    if (!modelUploadActive(session)) return;
    $('#model-social-rows').innerHTML = session.socialAccounts.length ? session.socialAccounts.map((account, index) => `<div class="model-social-row"><div class="field"><label for="model-social-platform-${index}">Platform</label><input id="model-social-platform-${index}" name="social_platform" value="${h(account.platform)}" data-model-social-platform="${index}" list="model-social-platforms" maxlength="80" placeholder="Choose or enter a platform" ${session.busy ? 'disabled' : ''}></div><div class="field"><label for="model-social-username-${index}">Username or handle</label><input id="model-social-username-${index}" name="social_username" value="${h(account.username)}" data-model-social-username="${index}" maxlength="200" placeholder="@username" autocapitalize="none" spellcheck="false" ${session.busy ? 'disabled' : ''}></div><button class="icon-button" type="button" data-model-social-remove="${index}" aria-label="Remove social account ${index + 1}" ${session.busy ? 'disabled' : ''}>${icon('close')}</button></div>`).join('') : '<p class="field-help model-social-empty">No social accounts added.</p>';
    $('#add-model-social').disabled = session.busy || session.socialAccounts.length >= 100;
    for (const field of ['platform', 'username']) $$(`[data-model-social-${field}]`).forEach(input => on(input, 'input', () => {const index = Number(input.dataset[field === 'platform' ? 'modelSocialPlatform' : 'modelSocialUsername']); if (session.socialAccounts[index]) session.socialAccounts[index][field] = input.value;}));
    $$('[data-model-social-remove]').forEach(button => on(button, 'click', () => {if (session.busy || !modelUploadActive(session)) return; syncModelSocialAccounts(session); session.socialAccounts.splice(Number(button.dataset.modelSocialRemove), 1); renderModelSocialAccounts(session);}));
  }
  function modelSocialAccountsPayload(session) {
    syncModelSocialAccounts(session);
    if (session.socialAccounts.length > 100) throw new Error('Save up to 100 social accounts per model.');
    const accounts = [];
    for (const [index, account] of session.socialAccounts.entries()) {
      if (/[\u0000-\u001f\u007f]/.test(account.platform + account.username)) throw new Error(`Social account ${index + 1} contains an unsupported control character.`);
      const platform = String(account.platform || '').trim(), username = String(account.username || '').trim();
      if (!platform && !username) continue;
      if (!platform || !username) throw new Error(`Social account ${index + 1} needs both a platform and a username.`);
      if (platform.length > 80 || username.length > 200) throw new Error(`Social account ${index + 1} exceeds the platform or username length limit.`);
      accounts.push({platform, username});
    }
    return accounts;
  }
  function addModelPhotos(session, files) {
    if (session.busy || !modelUploadActive(session)) return;
    const selected = Array.from(files || []), retained = session.files.filter(file => file.file);
    $('#model-photos').value = '';
    if (retained.length + selected.length > 50) {session.formError = 'Choose up to 50 photos per batch. Remove a selected file before adding more.'; renderModelLocalFiles(session); return;}
    session.files.filter(file => !file.file).forEach(releaseModelPhotoPreview); session.files = retained;
    for (const file of selected) {
      let error = '';
      if (!file.size) error = 'This file is empty.';
      else if (file.size > 50 * 1048576) error = 'This photo exceeds the 50 MiB limit.';
      else if (file.type && !file.type.startsWith('image/')) error = 'Choose an image file.';
      session.files.push({id: ++session.nextFileId, file, name: file.name || 'Uploaded image', size: file.size, status: error ? 'invalid' : 'ready', error, preview: '', note: '', imageId: null});
    }
    session.formError = ''; session.message = ''; renderModelLocalFiles(session);
  }
  function renderModelLocalFiles(session) {
    if (!modelUploadActive(session)) return;
    const statuses = {ready: 'Ready to upload', uploading: 'Uploading…', saved: 'Photo saved', duplicate: 'Existing photo reused', filtered: 'Photo not imported', invalid: 'Cannot upload', error: 'Upload failed'};
    $('#model-local-files').innerHTML = session.files.map(file => `<div class="model-local-file ${file.status === 'error' || file.status === 'invalid' ? 'has-error' : ''}">${modelPhotoPreview(file) ? `<img src="${h(file.preview)}" alt="Preview of ${h(file.name)}">` : `<span class="model-photo-placeholder">${icon(file.status === 'saved' || file.status === 'duplicate' ? 'check' : 'image')}</span>`}<div class="model-local-file-info"><strong title="${h(file.name)}">${h(file.name)}</strong><span>${bytes(file.size)} · ${statuses[file.status] || h(file.status)}</span>${file.error ? `<p class="form-error">${h(file.error)}</p>` : ''}${file.note ? `<p class="field-help">${h(file.note)}</p>` : ''}</div>${file.file && file.status !== 'uploading' ? `<button class="icon-button" type="button" data-remove-model-photo="${file.id}" aria-label="Remove ${h(file.name)}" ${session.busy ? 'disabled' : ''}>${icon('close')}</button>` : ''}</div>`).join('');
    $$('[data-remove-model-photo]').forEach(button => on(button, 'click', () => {if (session.busy || !modelUploadActive(session)) return; const file = session.files.find(item => item.id === Number(button.dataset.removeModelPhoto)); if (!file) return; releaseModelPhotoPreview(file); session.files = session.files.filter(item => item !== file); session.formError = ''; renderModelLocalFiles(session);}));
    $('#model-upload-state').textContent = session.message || (session.files.length ? `${session.files.length} photos selected. Use ${session.modelId ? 'Save model' : 'Create model'} to upload them.` : 'Photos are optional. You can add them later from the model’s Upload photos button.');
    const finished = session.files.filter(file => !['ready', 'uploading'].includes(file.status)).length;
    $('#model-upload-progress').hidden = !session.files.length; $('#model-upload-progress').max = Math.max(1, session.files.length); $('#model-upload-progress').value = finished;
    const failures = session.files.filter(file => file.status === 'error' && file.file).length;
    $('#retry-model-photos').hidden = !failures; $('#retry-model-photos').disabled = session.busy;
    $('#model-form-error').textContent = session.formError;
    $$('#model-form input, #model-form textarea').forEach(input => {input.disabled = session.busy;});
    $('#add-model-social').disabled = session.busy || session.socialAccounts.length >= 100; $$('[data-model-social-remove]').forEach(button => {button.disabled = session.busy;});
    $('#save-model').disabled = session.busy; $('#save-model').textContent = session.busy ? (session.modelId ? 'Uploading photos…' : 'Creating model…') : session.modelId ? 'Save model' : 'Create model';
    if ($('#delete-model')) $('#delete-model').disabled = session.busy;
    $('#model-reference-section').hidden = !session.modelId;
  }
  async function saveModelWithPhotos(session, form, retryOnly = false) {
    if (session.busy || session.stopped || !modelUploadActive(session)) return;
    session.formError = '';
    const files = session.files.filter(file => file.file && (file.status === 'error' || (!retryOnly && file.status === 'ready')));
    const enroll = form.has('enroll_photos'), assign = form.has('assign_photos');
    if (files.length && enroll && !form.has('consent')) {session.formError = 'Confirm that you have permission to enroll this person’s face references, or turn off “Enroll detected faces as references”.'; renderModelLocalFiles(session); return;}
    if (session.files.some(file => file.file) && !files.length && session.files.every(file => file.status === 'invalid')) {session.formError = 'Remove the invalid files or choose valid photos before saving.'; renderModelLocalFiles(session); return;}
    let socialAccounts;
    try {socialAccounts = modelSocialAccountsPayload(session);} catch (error) {session.formError = error.message; renderModelLocalFiles(session); return;}
    session.options = {assign, enroll};
    const payload = {social_accounts: socialAccounts, name: form.get('name'), notes: form.get('notes'), tags: tokens(form.get('tags')), consent: form.has('consent'), aliases: tokens(form.get('aliases')), phone_numbers: String(form.get('phone_numbers') || '').split(/\r?\n/).map(value => value.trim()).filter(Boolean), email_addresses: tokens(form.get('email_addresses'))};
    const wasNew = !session.modelId, hadFiles = session.files.length > 0;
    session.busy = true; session.message = wasNew ? 'Creating model…' : 'Saving model…'; renderModelLocalFiles(session);
    try {
      let result = session.modelId ? await patch(`/api/models/${session.modelId}`, payload) : await post('/api/models', {...payload, creation_token: session.creationToken});
      if (session.stopped) return;
      if (!session.modelId) {
        const saved = result.model || result, id = Number(saved.id);
        if (!Number.isSafeInteger(id) || id < 1) throw new Error('The server did not return the created model ID. Retry to recover the same creation request.');
        session.modelId = id; session.model = saved; state.modelUploadDrafts.set(id, session);
        if (result.replayed) result = await patch(`/api/models/${id}`, payload);
      }
      if (session.stopped) return;
      session.model = {...session.model, ...payload, ...(result.model || result), id: session.modelId}; state.modelUploadDrafts.set(Number(session.modelId), session);
      if (modelUploadActive(session)) {$('#modal-title').textContent = `Edit model · ${session.model.name}`; $('#cancel-model').textContent = 'Close';}
      for (let index = 0; index < files.length && !session.stopped; index++) {
        const file = files[index]; file.status = 'uploading'; file.error = ''; session.message = `Uploading photo ${index + 1} of ${files.length}… Keep this page open until all uploads finish.`; renderModelLocalFiles(session);
        try {
          const result = await api(`/api/models/${session.modelId}/photos?assign=${assign ? 1 : 0}&enroll=${enroll ? 1 : 0}`, {method: 'POST', headers: {'Content-Type': file.file.type || 'application/octet-stream', 'X-Filename': encodeURIComponent(file.name)}, body: file.file});
          if (!['saved', 'duplicate', 'filtered'].includes(result.status)) throw new Error('The server did not confirm this upload. Retry to check or reuse the photo.');
          file.status = result.status; file.imageId = result.image_id; file.error = result.status === 'filtered' ? result.reason || 'The photo was rejected by the image filter.' : '';
          file.note = [result.status === 'duplicate' ? 'Reused the existing photo without duplicating it.' : '', result.assignment_message || (result.assignment === 'kept_existing' ? 'The photo’s existing assignment to another model was kept. It also belongs to this collection.' : ''), result.reference_upload ? 'Reference processing is shown below.' : ''].filter(Boolean).join(' ');
          if (result.reference_upload) {session.rows = [result.reference_upload, ...session.rows.filter(row => row.id !== result.reference_upload.id)]; session.rowsLoaded = true;}
          file.file = null; releaseModelPhotoPreview(file);
        } catch (error) {file.status = 'error'; file.error = error.message;}
        renderModelLocalFiles(session); renderModelReferenceUploads(session);
      }
      const failed = session.files.filter(file => file.status === 'error').length;
      const invalid = session.files.filter(file => file.status === 'invalid' || file.status === 'filtered').length;
      const savedCount = session.files.filter(file => ['saved', 'duplicate'].includes(file.status)).length;
      session.message = hadFiles ? `${savedCount} photos imported${failed ? ` · ${failed} uploads failed; retry below` : ''}${invalid ? ` · ${invalid} photos need attention` : ''}. Uploaded photos are saved to this model’s collection.` : wasNew ? 'Model created.' : 'Model saved.';
      if (!session.stopped) {
        await refreshModelReferenceUploads(session);
        try {await loadModels(); if (state.route === 'models') updateModels();} catch {session.message += ' Refresh the model list when the connection returns.';}
        if (!hadFiles && modelUploadActive(session)) closeModal();
        if (!hadFiles || !modelUploadActive(session)) toast(hadFiles ? session.message : wasNew ? 'Model created.' : 'Model updated.', !!failed);
      }
    } catch (error) {session.formError = error.message; if (!modelUploadActive(session) && !session.stopped) toast(`${session.modelId ? 'Model saved; upload' : 'Model save'} failed: ${error.message}`, true);}
    finally {
      session.busy = false;
      if (session.modelId && !session.files.some(file => file.file)) state.modelUploadDrafts.delete(Number(session.modelId));
      renderModelLocalFiles(session); renderModelReferenceUploads(session);
    }
  }
  function modelReferenceFaces(row) {
    return list(row.faces).map((face, offset) => ({...face, face_index: face.face_index ?? offset})).filter(face => Number.isSafeInteger(face.face_index) && face.face_index >= 0 && typeof face.face_key === 'string' && /^[a-f0-9]{64}$/i.test(face.face_key) && Array.isArray(face.bbox) && face.bbox.length === 4 && face.bbox.every(value => typeof value === 'number' && Number.isFinite(value)) && face.bbox[2] > 0 && face.bbox[3] > 0);
  }
  function modelReferencePreview(row, selectedKey = '') {
    const imageId = Number(row.image_id), width = Number(row.image_width), height = Number(row.image_height);
    if (!Number.isSafeInteger(imageId) || imageId < 1) return '<p class="field-help">Photo preview is unavailable.</p>';
    if (!(width > 0 && height > 0 && Number.isFinite(width) && Number.isFinite(height))) return `<img class="model-reference-fallback" src="/media/${imageId}" alt="${h(row.title || 'Uploaded photo')}" loading="lazy">`;
    const labels = modelReferenceFaces(row).map(face => {const [x, y, w, ht] = face.bbox; return `<g data-model-face-box="${Number(row.id)}" data-face-key="${h(face.face_key)}" class="${face.face_key === selectedKey ? 'selected' : ''}"><rect x="${x}" y="${y}" width="${w}" height="${ht}"/><text x="${Math.max(0, x)}" y="${Math.max(18, y - 6)}" font-size="${Math.max(16, Math.round(width / 40))}">Face ${face.face_index + 1}</text></g>`;}).join('');
    return `<div class="model-reference-preview" style="aspect-ratio:${width}/${height}"><img src="/media/${imageId}" alt="${h(row.title || 'Uploaded photo')}" width="${width}" height="${height}" loading="lazy"><svg viewBox="0 0 ${width} ${height}" aria-label="Detected face locations" role="img">${labels}</svg></div>`;
  }
  function renderModelReferenceUploads(session) {
    if (!modelUploadActive(session)) return;
    $('#model-reference-section').hidden = !session.modelId;
    $('#refresh-model-uploads').disabled = session.fetching;
    const pending = session.rows.filter(row => ['pending', 'processing'].includes(row.status)).length;
    $('#model-reference-count').textContent = session.rowsLoaded ? `${session.rows.length} photos · ${pending} processing` : session.modelId ? 'Loading saved results…' : '';
    const statusLabels = {pending: 'Queued for face analysis', processing: 'Finding faces…', enrolled: 'Reference enrolled', needs_selection: 'Choose the model’s face', no_face: 'No face detected', unavailable: 'Recognition unavailable', error: 'Enrollment failed'};
    $('#model-reference-uploads').innerHTML = `${session.rowsError ? `<p class="form-error" role="alert">${h(session.rowsError)}</p>` : ''}${session.rows.map(row => {
      const id = Number(row.id), faces = modelReferenceFaces(row), selected = session.selection.get(id), selectedFace = faces.find(face => face.face_key === selected?.face_key && face.face_index === selected?.face_index);
      if (selected && !selectedFace) session.selection.delete(id);
      const choosing = row.status === 'needs_selection', busy = session.actions.has(id), retry = ['error', 'no_face', 'unavailable'].includes(row.status) || choosing;
      const title = row.title || 'Uploaded photo', modelName = row.model_name || session.model?.name || 'this model';
      return `<article class="model-reference-row ${choosing ? 'needs-selection' : ''}"><div class="model-reference-top"><div><strong>${h(title)}</strong><span class="model-reference-status ${row.status === 'enrolled' ? 'is-enrolled' : ''}">${icon(row.status === 'enrolled' ? 'check' : choosing ? 'users' : 'scan')}${h(statusLabels[row.status] || row.status)}</span></div><span class="field-help">${h(time(row.created_at))}</span></div>
        ${choosing ? modelReferencePreview(row, selectedFace?.face_key) : ''}
        ${row.status === 'enrolled' ? `<p class="field-help">${h(modelName)} · Face ${Number(row.face_index) + 1} is an enrolled reference.</p>` : `<p class="field-help">${choosing ? `Choose the outlined face of ${h(modelName)}. The face label will use this model’s name.` : ['pending', 'processing'].includes(row.status) ? 'The photo is saved. Face processing runs in the background.' : 'The uploaded photo stays in the collection. Retry after resolving the issue below.'}</p>`}
        ${row.error ? `<p class="form-error">${h(row.error)}</p>` : ''}${session.rowErrors.has(id) ? `<p class="form-error" role="alert">${h(session.rowErrors.get(id))}</p>` : ''}
        ${choosing && faces.length ? `<div class="model-face-choice"><div class="field"><label for="model-face-${id}">Face to enroll as ${h(modelName)}</label><select id="model-face-${id}" data-model-face-choice="${id}" ${busy ? 'disabled' : ''}><option value="">Choose a face…</option>${faces.map(face => `<option value="${face.face_index}" ${face.face_key === selectedFace?.face_key ? 'selected' : ''}>Face ${face.face_index + 1}${face.label && face.label !== `Face ${face.face_index + 1}` ? ` · ${h(face.label)}` : ''}</option>`).join('')}</select></div><button id="confirm-model-face-${id}" type="button" data-confirm-model-face="${id}" class="button primary small" ${!selectedFace || busy || !session.model?.consent ? 'disabled' : ''}>${icon('check')}${busy ? 'Queuing…' : 'Enroll selected face'}</button></div>` : ''}
        ${retry ? `<button class="button secondary small" type="button" data-retry-model-reference="${id}" ${busy || !session.model?.consent ? 'disabled' : ''}>${icon('refresh')}${busy ? 'Queuing…' : 'Retry face processing'}</button>` : ''}${(retry || choosing) && !session.model?.consent ? '<p class="field-help">Record permission above and save the model before enrolling references.</p>' : ''}</article>`;
    }).join('')}${session.rowsLoaded && !session.rows.length && !session.rowsError ? '<p class="field-help model-reference-empty">No uploaded reference photos yet. Select photos above and enable reference enrollment to start.</p>' : ''}`;
    $$('[data-model-face-choice]').forEach(select => on(select, 'change', () => {const id = Number(select.dataset.modelFaceChoice), row = session.rows.find(item => Number(item.id) === id), face = modelReferenceFaces(row || {}).find(item => select.value !== '' && item.face_index === Number(select.value)); if (face) session.selection.set(id, {face_index: face.face_index, face_key: face.face_key}); else session.selection.delete(id); $$(`[data-model-face-box="${id}"]`).forEach(box => box.classList.toggle('selected', box.dataset.faceKey === face?.face_key)); $(`#confirm-model-face-${id}`).disabled = !face || session.actions.has(id) || !session.model?.consent;}));
    $$('[data-confirm-model-face]').forEach(button => on(button, 'click', () => changeModelReferenceUpload(session, Number(button.dataset.confirmModelFace), 'select')));
    $$('[data-retry-model-reference]').forEach(button => on(button, 'click', () => changeModelReferenceUpload(session, Number(button.dataset.retryModelReference), 'retry')));
  }
  async function refreshModelReferenceUploads(session, quiet = false) {
    if (!session.modelId || session.stopped || session.fetching || (quiet && !modelUploadActive(session))) return;
    session.fetching = true; const request = ++session.request;
    try {
      const data = await api(`/api/models/${session.modelId}/reference-uploads`);
      if (request !== session.request || session.stopped) return;
      const rows = list(data.uploads), changed = JSON.stringify(rows) !== JSON.stringify(session.rows) || !session.rowsLoaded || !!session.rowsError;
      session.rows = rows; session.rowsLoaded = true; session.rowsError = '';
      if (changed) renderModelReferenceUploads(session);
      if (quiet && changed) {try {await loadModels(); if (state.route === 'models') updateModels();} catch {/* Keep the saved upload results visible while offline. */}}
    } catch (error) {if (!session.stopped) {session.rowsError = error.message; renderModelReferenceUploads(session);}}
    finally {session.fetching = false; if (modelUploadActive(session)) $('#refresh-model-uploads').disabled = false;}
  }
  async function changeModelReferenceUpload(session, id, action) {
    if (!modelUploadActive(session) || session.stopped || session.actions.has(id)) return;
    const row = session.rows.find(item => Number(item.id) === id), selected = session.selection.get(id);
    if (!row) return;
    if (action === 'select' && !modelReferenceFaces(row).some(face => face.face_index === selected?.face_index && face.face_key === selected?.face_key)) {session.rowErrors.set(id, 'Choose a current face from the photo before enrolling it.'); renderModelReferenceUploads(session); return;}
    session.actions.add(id); session.rowErrors.delete(id); session.request++; renderModelReferenceUploads(session);
    try {
      const result = await post(`/api/models/${session.modelId}/reference-uploads/${id}/${action}`, action === 'select' ? {face_index: selected.face_index, face_key: selected.face_key} : {});
      if (result.upload) session.rows = session.rows.map(item => Number(item.id) === id ? result.upload : item);
      session.selection.delete(id);
    } catch (error) {session.rowErrors.set(id, error.message);}
    finally {session.actions.delete(id); renderModelReferenceUploads(session);}
  }
  async function openReferences(id) {
    const model = state.models.find(m => m.id === id); const data = await api(`/api/models/${id}/references`);
    showModal(`References · ${list(data.references)[0]?.model_name || model?.name || `Model ${id}`}`, `<p class="modal-description">Enroll the first reference from an image’s detail view. Review matching collection faces in Face enrollment to add further references in bulk.</p>${list(data.references).length ? `<div class="refs-grid">${data.references.map(r => `<div class="ref-card"><button class="image-card-button" data-reference-image="${r.image_id}" aria-label="Open ${h(referenceFaceLabel(r))} reference, face ${Number(r.face_index) + 1}"><img src="/thumb/${r.image_id}" alt="${h(referenceFaceLabel(r))} · Face ${Number(r.face_index) + 1}" loading="lazy"></button><div class="ref-card-footer"><span class="reference-face-name" title="${h(referenceFaceLabel(r))}">${h(referenceFaceLabel(r))}<small>Face ${Number(r.face_index) + 1}</small></span><button class="icon-button" data-remove-ref="${r.id}" aria-label="Remove reference">${icon('trash')}</button></div></div>`).join('')}</div>` : empty('No references yet', 'Open an analyzed image with a visible face to enroll your first reference.', 'scan')}`);
    $$('[data-reference-image]').forEach(el => on(el, 'click', () => openImage(Number(el.dataset.referenceImage))));
    $$('[data-remove-ref]').forEach(el => on(el, 'click', async () => {if (!window.confirm('Remove this face reference? The image will remain in the library.')) return; await remove(`/api/references/${el.dataset.removeRef}`); await loadModels(); updateModels(); await openReferences(id); toast('Face reference removed.');}));
  }

  async function openModelTags(id) {
    const data = await api(`/api/models/${id}`), model = data.model;
    showModal(`Tags · ${model.name}`, `<p class="modal-description">Automatic collection tags summarize objects and categories found in this model’s assigned or confirmed images.</p><h3>Manual profile tags</h3><div class="tag-list">${list(model.tags).length ? model.tags.map(tag => `<span class="tag manual">${h(tag)}</span>`).join('') : '<span class="field-help">No manual profile tags.</span>'}</div><div class="detail-section"><h3>Automatic collection tags</h3>${tagEvidence(model)}</div><div class="form-actions"><a class="button secondary" href="#tagging">${icon('settings')}Tagging settings</a></div>`);
  }

  // Scheduled reputation searches collect evidence for owner review.
  const monitorStatuses = [['new', 'New findings'], ['reviewing', 'Under review'], ['irrelevant', 'Not relevant'], ['approved_for_removal', 'Removal approved'], ['submitted', 'Request submitted'], ['resolved', 'Resolved']];
  function monitorStatusName(value) {return monitorStatuses.find(([key]) => key === value)?.[1] || String(value || 'Unknown');}
  function monitorEngineName(id) {return state.monitorEngines.find(engine => engine.id === id || engine.engine === id)?.name || String(id || 'Unknown engine');}
  function monitorEngineState(engine) {return engine.available === true ? 'available' : engine.status || engine.availability || (engine.available === false ? 'unavailable' : 'check setup');}
  function monitorSignals(values) {return list(values).map(value => typeof value === 'string' ? value : value?.reason || value?.label || [value?.kind || value?.type, value?.value].filter(Boolean).join(': ')).filter(Boolean);}
  function monitorExternal(url, label, className = '') {const target = safeURL(url); return target ? `<a class="${h(className)}" href="${h(target)}" target="_blank" rel="noopener noreferrer">${h(label)} ${icon('external')}</a>` : `<span class="muted">${h(label)}</span>`;}
  function monitorModalActive(version) {return state.modalVersion === version && $('#modal').open && state.authenticated;}
  function openMonitoring(modelId = null) {
    state.monitorFilters = {model_id: modelId ? String(modelId) : '', status: 'new'};
    state.monitorPage = 1; state.monitorSelected.clear();
    if (state.route === 'monitoring') return renderMonitoring(state.routeToken);
    location.hash = 'monitoring';
  }
  async function renderMonitoring(token) {
    await loadModels(); if (token !== state.routeToken) return;
    if (state.monitorFilters.model_id && !state.models.some(model => String(model.id) === state.monitorFilters.model_id)) state.monitorFilters.model_id = '';
    state.monitorSelected.clear();
    setPage(pageHeader('Find mentions. Review the evidence.', 'Scheduled searches for model names, aliases, phone numbers and social handles, with a persistent review and removal-tracking queue.', `<button id="monitor-providers" class="button secondary">${icon('settings')}Search providers</button><button id="monitor-refresh" class="button secondary">${icon('refresh')}Refresh</button>`, 'REPUTATION MONITORING') + `
      <div class="callout">${icon('info')}<p>Searches send the saved identifiers you select to the selected providers. Results are possible matches until you review them. Removal drafts and tracking stay in this workspace; a submitted status records action you took separately.</p></div>
      <section id="monitor-summary" class="stat-grid monitor-stats section-gap" aria-label="Monitoring summary"></section>
      <div id="monitor-resurfaced-notice" class="monitor-resurfaced-notice" role="status" hidden></div>
      <div class="monitor-toolbar section-gap"><div class="field"><label for="monitor-model">Model</label><select id="monitor-model">${modelOptions(state.monitorFilters.model_id, 'All models')}</select></div><div class="field"><label for="monitor-status">Finding status</label><select id="monitor-status"><option value="all" ${state.monitorFilters.status === 'all' ? 'selected' : ''}>All findings</option>${monitorStatuses.map(([value, label]) => `<option value="${value}" ${state.monitorFilters.status === value ? 'selected' : ''}>${label}</option>`).join('')}</select></div><div class="monitor-toolbar-actions"><button id="monitor-configure" class="button secondary">${icon('clock')}Schedule & queries</button><button id="monitor-run" class="button primary">${icon('play')}Run once</button><button id="monitor-add-finding" class="button secondary">${icon('plus')}Add a URL</button></div></div>
      <p id="monitor-model-help" class="field-help"></p>
      <div class="monitor-layout section-gap"><section class="panel monitor-schedules-panel"><div class="panel-header"><div><h2>Schedules</h2><p>Runs require this server to stay running</p></div></div><div id="monitor-schedules"></div></section><section class="panel monitor-runs-panel"><div class="panel-header"><div><h2>Recent search coverage</h2><p>Completed, skipped and failed searches are reported separately</p></div></div><div id="monitor-runs"></div></section></div>
      <section class="monitor-selection section-gap" aria-label="Review selected findings"><label class="check-label"><input type="checkbox" id="monitor-select-all">Select this page</label><span id="monitor-selected-count" class="count-line">0 selected</span><button id="monitor-clear-selection" class="link-button">Clear</button><div class="monitor-bulk-actions"><button id="monitor-bulk-review" class="button secondary">${icon('edit')}Review selected</button><button id="monitor-bulk-ignore" class="button secondary">${icon('close')}Mark not relevant</button></div></section>
      <p id="monitor-feedback" class="review-feedback" role="status" hidden></p><div class="results-bar"><p id="monitor-finding-count" class="count-line">Loading findings…</p><span id="monitor-refresh-hint" class="field-help" role="status"></span></div><div id="monitor-findings"></div><div id="monitor-pagination"></div>`);
    for (const [selector, key] of [['#monitor-model', 'model_id'], ['#monitor-status', 'status']]) on($(selector), 'change', async event => {
      state.monitorFilters[key] = event.target.value; state.monitorPage = 1; state.monitorSelected.clear(); updateMonitorControls(); await loadMonitoring();
    });
    on($('#monitor-refresh'), 'click', () => loadMonitoring());
    on($('#monitor-providers'), 'click', openMonitorProviders);
    on($('#monitor-configure'), 'click', () => openMonitorSchedule(Number(state.monitorFilters.model_id)));
    on($('#monitor-run'), 'click', () => runMonitor(Number(state.monitorFilters.model_id)));
    on($('#monitor-add-finding'), 'click', () => openManualFinding(Number(state.monitorFilters.model_id)));
    on($('#monitor-select-all'), 'change', event => {state.monitorSelected.clear(); if (event.target.checked) state.monitorFindings.forEach(row => state.monitorSelected.add(Number(row.id))); syncMonitorSelection();});
    on($('#monitor-clear-selection'), 'click', () => {state.monitorSelected.clear(); syncMonitorSelection();});
    on($('#monitor-bulk-review'), 'click', () => reviewMonitorFindings('reviewing'));
    on($('#monitor-bulk-ignore'), 'click', () => reviewMonitorFindings('irrelevant'));
    updateMonitorControls(); await loadMonitoring();
  }
  function updateMonitorControls() {
    if (!$('#monitor-model')) return;
    const model = state.models.find(row => String(row.id) === String(state.monitorFilters.model_id));
    for (const id of ['#monitor-configure', '#monitor-run', '#monitor-add-finding']) $(id).disabled = !model || state.monitorBusy || state.monitorActions.has(Number(model?.id));
    $('#monitor-model-help').textContent = model ? `${model.name} · Search identifiers come from this model's saved profile. Configure its schedule and preview the exact queries before enabling it.` : 'Choose a model to configure its schedule, run a search or add a URL found manually.';
    $('#monitor-model').disabled = state.monitorBusy; $('#monitor-status').disabled = state.monitorBusy;
  }
  async function loadMonitoring({quiet = false} = {}) {
    const token = state.routeToken, request = ++state.monitorRequest, filters = {...state.monitorFilters};
    const query = new URLSearchParams({...filters, page: state.monitorPage, limit: 30});
    const [overview, runs, findings] = await Promise.all([api('/api/monitoring'), api(`/api/monitoring/runs?${new URLSearchParams({model_id: filters.model_id})}`), api(`/api/monitoring/findings?${query}`)]);
    if (token !== state.routeToken || state.route !== 'monitoring' || request !== state.monitorRequest || !$('#monitor-findings')) return;
    state.monitorSummary = overview; state.monitorEngines = list(overview.engines);
    paintMonitorOverview(overview, list(runs.runs)); updateMonitorControls();
    $('#monitor-finding-count').textContent = `${number(findings.total)} findings · ${filters.status === 'all' ? 'all statuses' : monitorStatusName(filters.status)}`;
    if (quiet && (state.monitorBusy || state.monitorSelected.size || $('#modal').open || document.activeElement?.closest?.('.monitor-finding'))) {$('#monitor-refresh-hint').textContent = 'Your review selection is held. Refresh to load updated findings.'; return;}
    const pages = Math.max(1, Number(findings.pages || 1)); state.monitorPages = pages;
    if (state.monitorPage > pages) {state.monitorPage = pages; await loadMonitoring(); return;}
    state.monitorFindings = list(findings.findings); state.monitorSelected.clear(); $('#monitor-refresh-hint').textContent = '';
    $('#monitor-findings').innerHTML = state.monitorFindings.length ? `<div class="monitor-finding-grid">${state.monitorFindings.map(monitorFindingCard).join('')}</div>` : empty('No findings in this view', 'Run a search for a model, review other statuses, or add a URL found through a manual search. An empty queue does not establish complete web coverage.', 'search');
    $$('[data-select-finding]').forEach(input => on(input, 'change', event => {const id = Number(event.target.dataset.selectFinding); if (event.target.checked) state.monitorSelected.add(id); else state.monitorSelected.delete(id); syncMonitorSelection();}));
    $$('[data-review-finding]').forEach(button => on(button, 'click', () => openMonitorFinding(Number(button.dataset.reviewFinding))));
    $('#monitor-pagination').innerHTML = pages > 1 ? `<div class="pagination"><button id="monitor-previous" class="button small" ${state.monitorPage <= 1 ? 'disabled' : ''}>Previous</button><span>Page ${state.monitorPage} of ${pages}</span><button id="monitor-next" class="button small" ${state.monitorPage >= pages ? 'disabled' : ''}>Next</button></div>` : '';
    on($('#monitor-previous'), 'click', async () => {state.monitorPage--; state.monitorSelected.clear(); await loadMonitoring();});
    on($('#monitor-next'), 'click', async () => {state.monitorPage++; state.monitorSelected.clear(); await loadMonitoring();});
    syncMonitorSelection();
  }
  function paintMonitorOverview(overview, runs) {
    const profiles = list(overview.profiles), selected = state.monitorFilters.model_id;
    const counts = overview.counts || {};
    const statistics = [['Enabled schedules', counts.enabled_profiles ?? profiles.filter(profile => profile.enabled).length], ['Active runs', counts.active_runs ?? runs.filter(run => ['queued', 'running'].includes(run.status)).length], ['New findings', counts.new_findings ?? counts.counts?.new ?? counts.new ?? '—']];
    $('#monitor-summary').innerHTML = statistics.map(([label, value]) => `<div class="stat-card"><div class="stat-label">${label}</div><div class="stat-value">${value === '—' ? '—' : number(value)}</div></div>`).join('');
    const resurfaced = Number(counts.resurfaced_count || 0), notice = $('#monitor-resurfaced-notice');
    notice.hidden = !resurfaced;
    notice.innerHTML = resurfaced ? `${icon('alert')}<p>${number(resurfaced)} previously resolved finding${resurfaced === 1 ? ' has' : 's have'} appeared again. The saved review status is retained.</p><button id="monitor-view-resurfaced" class="button secondary small">Review resolved findings</button>` : '';
    on($('#monitor-view-resurfaced'), 'click', async () => {state.monitorFilters = {model_id: '', status: 'resolved'}; state.monitorPage = 1; state.monitorSelected.clear(); $('#monitor-model').value = ''; $('#monitor-status').value = 'resolved'; updateMonitorControls(); await loadMonitoring();});
    const shown = profiles.filter(profile => !selected || String(profile.model_id) === selected);
    $('#monitor-schedules').innerHTML = shown.length ? shown.map(profile => `<article class="monitor-schedule"><div class="monitor-schedule-heading"><strong>${h(profile.model_name || `Model ${profile.model_id}`)}</strong>${badge(profile.enabled ? 'enabled' : 'paused')}</div><p>Every ${number(profile.interval_hours || 24)} hours · ${number(list(profile.engines).length)} selected engines</p><p class="field-help">Last run: ${time(profile.last_run_at)}<br>Next run: ${profile.enabled ? time(profile.next_run_at) : 'Paused'}</p><div class="monitor-card-actions"><button class="button secondary small" data-monitor-schedule="${Number(profile.model_id)}">${icon('settings')}Configure</button><button class="button small" data-monitor-toggle="${Number(profile.model_id)}" data-enabled="${profile.enabled ? '1' : '0'}">${icon(profile.enabled ? 'pause' : 'play')}${profile.enabled ? 'Pause' : 'Enable'}</button><button class="button small" data-monitor-once="${Number(profile.model_id)}">${icon('search')}Run once</button></div></article>`).join('') : empty('No saved schedule', 'Choose a model and open Schedule & queries. Monitoring is paused until you enable it.', 'clock');
    $$('[data-monitor-schedule]').forEach(button => on(button, 'click', () => openMonitorSchedule(Number(button.dataset.monitorSchedule))));
    $$('[data-monitor-once]').forEach(button => on(button, 'click', () => runMonitor(Number(button.dataset.monitorOnce))));
    $$('[data-monitor-toggle]').forEach(button => on(button, 'click', () => setMonitorEnabled(Number(button.dataset.monitorToggle), button.dataset.enabled !== '1')));
    $('#monitor-runs').innerHTML = runs.length ? runs.slice(0, 6).map(run => `<article class="monitor-run"><div class="monitor-schedule-heading"><strong>${h(run.model_name || `Model ${run.model_id}`)}</strong>${badge(run.status)}</div><p class="field-help">${time(run.started_at || run.created_at)}${run.finished_at ? ` · finished ${time(run.finished_at)}` : ''}</p>${monitorCoverageMarkup(run.coverage)}${run.error ? `<p class="form-error">${h(run.error)}</p>` : ''}<button class="link-button" data-monitor-run-details="${Number(run.id)}">View search outcomes ${icon('chevron')}</button></article>`).join('') : empty('No searches yet', 'Run once to check the saved identifiers and provider coverage.', 'search');
    $$('[data-monitor-run-details]').forEach(button => on(button, 'click', () => openMonitorRun(Number(button.dataset.monitorRunDetails))));
  }
  function monitorCoverageMarkup(value) {
    const rows = Array.isArray(value) ? value : Object.entries(value || {}).map(([engine, row]) => ({engine, ...row}));
    return rows.length ? `<div class="monitor-coverage">${rows.map(row => `<div><span>${h(monitorEngineName(row.engine || row.id))}</span><span>${number(row.completed || 0)}/${number(row.total || 0)} checked${row.unavailable ? ` · ${number(row.unavailable)} unavailable` : ''}${row.failed ? ` · ${number(row.failed)} failed` : ''}${row.pending ? ` · ${number(row.pending)} pending` : ''}${row.running ? ` · ${number(row.running)} running` : ''}${row.cancelled ? ` · ${number(row.cancelled)} cancelled` : ''}</span>${row.error ? `<small>${h(row.error)}</small>` : ''}</div>`).join('')}</div>` : '<p class="field-help">Coverage will appear as search tasks are processed.</p>';
  }
  function monitorFindingCard(finding) {
    const id = Number(finding.id), url = safeURL(finding.url), signals = monitorSignals(finding.signals);
    let host = ''; try {host = new URL(url).hostname;} catch {}
    return `<article class="panel monitor-finding"><div class="monitor-finding-top"><label class="check-label"><input type="checkbox" data-select-finding="${id}" aria-label="Select finding for ${h(finding.model_name || `Model ${finding.model_id}`)}"><span>${h(finding.model_name || `Model ${finding.model_id}`)}</span></label>${badge(monitorStatusName(finding.status))}</div>${finding.resurfaced ? `<p class="monitor-resurfaced">${icon('alert')}Found again after resolution · ${time(finding.last_resurfaced_at)}${finding.resurface_count ? ` · ${number(finding.resurface_count)} recurrence${Number(finding.resurface_count) === 1 ? '' : 's'}` : ''}</p>` : ''}<h3>${monitorExternal(url, finding.title || host || 'Untitled result')}</h3><p class="monitor-result-url">${h(url || 'Invalid result URL')}</p><p class="monitor-snippet">${h(finding.snippet || 'No search snippet was provided.')}</p>${signals.length ? `<div class="monitor-signals"><strong>Match signals</strong><ul>${signals.map(signal => `<li>${h(signal)}</li>`).join('')}</ul></div>` : '<p class="field-help">Search-result match; identity and removal reason still need review.</p>'}<div class="monitor-finding-meta"><span>First seen ${time(finding.first_seen)}</span><span>Last seen ${time(finding.last_seen)}</span><span>${h(list(finding.engines).map(monitorEngineName).join(' · ') || 'Manual entry')}</span></div>${finding.notes ? `<p class="monitor-saved-note">${h(finding.notes)}</p>` : ''}<button class="button secondary small" data-review-finding="${id}">${icon('edit')}Review & removal tracking</button></article>`;
  }
  function syncMonitorSelection() {
    if (!$('#monitor-selected-count')) return;
    const visible = new Set(state.monitorFindings.map(row => Number(row.id)));
    state.monitorSelected = new Set([...state.monitorSelected].filter(id => visible.has(id)));
    $$('[data-select-finding]').forEach(input => {input.checked = state.monitorSelected.has(Number(input.dataset.selectFinding)); input.disabled = state.monitorBusy;});
    const count = state.monitorSelected.size;
    $('#monitor-selected-count').textContent = `${number(count)} selected`;
    $('#monitor-select-all').checked = visible.size > 0 && count === visible.size;
    $('#monitor-select-all').indeterminate = count > 0 && count < visible.size;
    $('#monitor-select-all').disabled = state.monitorBusy || !visible.size;
    $('#monitor-clear-selection').disabled = state.monitorBusy || !count;
    $('#monitor-bulk-review').disabled = $('#monitor-bulk-ignore').disabled = state.monitorBusy || !count;
    for (const id of ['#monitor-previous', '#monitor-next']) if ($(id)) $(id).disabled = state.monitorBusy || (id === '#monitor-previous' ? state.monitorPage <= 1 : state.monitorPage >= state.monitorPages);
    updateMonitorControls();
  }
  async function reviewMonitorFindings(status) {
    if (state.monitorBusy || !state.monitorSelected.size) return;
    const ids = [...state.monitorSelected], token = state.routeToken;
    state.monitorBusy = true; syncMonitorSelection();
    try {
      const result = await post('/api/monitoring/findings/review', {ids, status});
      state.monitorSelected.clear();
      if (token === state.routeToken && state.route === 'monitoring') {
        await loadMonitoring();
        if (token !== state.routeToken || state.route !== 'monitoring' || !$('#monitor-feedback')) return;
        const skipped = list(result.results).filter(row => row.outcome === 'skipped');
        $('#monitor-feedback').hidden = false;
        $('#monitor-feedback').textContent = `${number(result.updated || 0)} findings marked ${monitorStatusName(status).toLowerCase()}${result.skipped ? `; ${number(result.skipped)} skipped` : ''}.${skipped.length ? ' ' + skipped.map(row => `#${row.id}: ${row.reason || 'No change saved'}`).join(' · ') : ''}`;
      }
    } finally {state.monitorBusy = false; syncMonitorSelection();}
  }
  async function runMonitor(modelId) {
    if (!modelId || state.monitorActions.has(modelId)) return;
    state.monitorActions.add(modelId); updateMonitorControls();
    try {const data = await post(`/api/models/${modelId}/monitoring/run`); toast(`Search run ${data.run?.id ? `#${data.run.id} ` : ''}queued. Provider coverage and errors will appear in Monitoring.`); if (state.route === 'monitoring') await loadMonitoring({quiet: true});}
    finally {state.monitorActions.delete(modelId); updateMonitorControls();}
  }
  async function setMonitorEnabled(modelId, enabled) {
    if (state.monitorActions.has(modelId)) return;
    state.monitorActions.add(modelId);
    try {await patch(`/api/models/${modelId}/monitoring`, {enabled}); toast(enabled ? 'Scheduled monitoring enabled.' : 'Scheduled monitoring paused.'); if (state.route === 'monitoring') await loadMonitoring({quiet: true});}
    finally {state.monitorActions.delete(modelId); updateMonitorControls();}
  }
  async function openMonitorSchedule(modelId) {
    if (!modelId) return;
    const before = state.modalVersion, route = state.routeToken;
    const [data, providers] = await Promise.all([api(`/api/models/${modelId}/monitoring`), api('/api/monitoring/providers')]);
    if (before !== state.modalVersion || route !== state.routeToken || !state.authenticated) return;
    const profile = data.profile || {}, preview = data.query_preview || {}, queries = list(preview.queries), engines = list(providers.engines);
    state.monitorEngines = engines;
    const fields = [['include_name', 'Primary name'], ['include_aliases', 'Possible aliases'], ['include_phones', 'Phone numbers'], ['include_emails', 'Email addresses'], ['include_social', 'Social usernames']];
    showModal(`Monitoring · ${profile.model_name || state.models.find(model => model.id === modelId)?.name || `Model ${modelId}`}`, `<form id="monitor-schedule-form"><label class="check-label"><input type="checkbox" name="enabled" ${profile.enabled ? 'checked' : ''}>Enable scheduled searches for this model</label><p class="field-help">The identifiers you select below are sent to the selected search providers when a run executes. This server must remain running for scheduled searches.</p>
      <div class="form-grid section-gap">${field('interval_hours', 'Repeat every (hours)', 'number', profile.interval_hours || 24, 'min="1" max="720" step="1" required', '24 hours is the default. Missed runs resume when the server starts.')}${field('results_per_query', 'Results per query', 'number', profile.results_per_query || 10, 'min="1" max="20" step="1" required')}${field('max_queries', 'Maximum queries per run', 'number', profile.max_queries || 400, 'min="1" max="400" step="1" required', 'Omitted queries are reported in the preview and run coverage.')}</div>
      <fieldset class="monitor-fieldset"><legend>Profile fields to search</legend><div class="monitor-check-grid">${fields.map(([key, label]) => `<label class="check-label"><input type="checkbox" name="${key}" ${profile[key] !== false ? 'checked' : ''}>${label}</label>`).join('')}</div></fieldset>
      <fieldset class="monitor-fieldset"><legend>Search engines</legend><div class="monitor-engine-choices">${engines.map(engine => {const id = engine.id || engine.engine; return `<label class="monitor-engine-choice"><input type="checkbox" name="engines" value="${h(id)}" ${list(profile.engines).includes(id) ? 'checked' : ''}><span><strong>${h(engine.name || id)}</strong><small>${h(engine.provider || engine.mode || '')}${engine.reason || engine.error ? ` · ${h(engine.reason || engine.error)}` : ''}</small></span>${badge(monitorEngineState(engine))}</label>`;}).join('')}</div></fieldset>
      <p id="monitor-request-estimate" class="monitor-estimate"></p><p class="field-help">Unavailable engines remain visible in run coverage. API providers may charge for searches; credentials and account limits are managed under Search providers.</p>
      <div class="field"><label for="monitor-flag-terms">Terms to flag for review</label><textarea id="monitor-flag-terms" name="flag_terms" rows="2" maxlength="10000" placeholder="Optional words or phrases, one per line">${h(list(profile.flag_terms).join('\n'))}</textarea><p class="field-help">Flagging highlights possible concerns for your review; it does not establish a policy violation.</p></div>
      <p class="form-error" role="alert"></p><div class="form-actions"><button type="submit" class="button primary">${icon('check')}Save monitoring settings</button></div></form>
      <section class="monitor-query-preview"><h3>Saved query preview</h3><p class="field-help">${number(preview.total ?? queries.length)} generated · ${number(queries.length)} included${preview.omitted ? ` · ${number(preview.omitted)} omitted by the query limit` : ''}. Save changed field choices to refresh this preview.</p>${list(preview.warnings).map(warning => `<p class="form-error">${h(warning)}</p>`).join('')}${queries.length ? `<div class="field"><label for="monitor-query-choice">Query and manual search links</label><select id="monitor-query-choice">${queries.map((query, index) => `<option value="${index}">${h(query.query)}</option>`).join('')}</select></div><p id="monitor-query-text" class="monitor-query-text"></p><div id="monitor-query-links" class="monitor-manual-links"></div>` : '<p class="field-help">Add identifiers to the model profile or choose fields to generate queries.</p>'}</section>`, true);
    const version = state.modalVersion; let busy = false;
    const estimate = () => {if (!monitorModalActive(version)) return; const selected = $$('input[name="engines"]', $('#monitor-schedule-form')).filter(input => input.checked).map(input => input.value), active = selected.filter(id => engines.some(engine => (engine.id || engine.engine) === id && engine.available === true)); $('#monitor-request-estimate').textContent = `${number(queries.length * selected.length)} planned query/engine checks from the saved preview; up to ${number(queries.length * active.length)} currently available provider requests.`;};
    $$('input[name="engines"]', $('#monitor-schedule-form')).forEach(input => on(input, 'change', estimate)); estimate();
    const showQuery = () => {const query = queries[Number($('#monitor-query-choice')?.value || 0)]; if (!query || !monitorModalActive(version)) return; $('#monitor-query-text').textContent = query.query; $('#monitor-query-links').innerHTML = list(query.links).map(link => monitorExternal(link.url, monitorEngineName(link.engine), 'button secondary small')).join('') || '<span class="field-help">No manual links were supplied for this query.</span>';};
    on($('#monitor-query-choice'), 'change', showQuery); showQuery();
    bindForm($('#monitor-schedule-form'), async form => {
      if (busy || !monitorModalActive(version)) return; busy = true;
      try {
        const payload = {enabled: form.has('enabled'), interval_hours: Number(form.get('interval_hours')), results_per_query: Number(form.get('results_per_query')), max_queries: Number(form.get('max_queries')), engines: form.getAll('engines'), flag_terms: tokens(form.get('flag_terms'))};
        fields.forEach(([key]) => {payload[key] = form.has(key);});
        if (!payload.engines.length) throw new Error('Select at least one search engine.');
        await patch(`/api/models/${modelId}/monitoring`, payload);
        if (monitorModalActive(version)) closeModal();
        toast(payload.enabled ? 'Monitoring schedule saved and enabled.' : 'Monitoring settings saved. Schedule remains paused.');
        if (state.route === 'monitoring') await loadMonitoring({quiet: true});
      } finally {busy = false;}
    });
  }
  async function openMonitorProviders() {
    const before = state.modalVersion, route = state.routeToken;
    const data = await api('/api/monitoring/providers');
    if (before !== state.modalVersion || route !== state.routeToken || !state.authenticated) return;
    state.monitorEngines = list(data.engines);
    showModal('Search provider settings', `<form id="monitor-provider-form"><p class="field-help">Configure a provider to make its supported engines available to scheduled searches. Saving credentials leaves each model's schedule unchanged. Keep a field blank to retain its stored key.</p>
      <div class="field"><label for="monitor-serpapi-key">SerpAPI key ${data.serpapi_configured ? '· configured' : '· not configured'}</label><input id="monitor-serpapi-key" name="serpapi_key" type="password" autocomplete="new-password" maxlength="500" placeholder="${data.serpapi_configured ? 'Leave blank to keep the stored key' : 'Enter provider API key'}"><label class="check-label"><input type="checkbox" name="clear_serpapi">Remove the stored SerpAPI key</label></div>
      <div class="field"><label for="monitor-brave-key">Brave Search API key ${data.brave_configured ? '· configured' : '· not configured'}</label><input id="monitor-brave-key" name="brave_key" type="password" autocomplete="new-password" maxlength="500" placeholder="${data.brave_configured ? 'Leave blank to keep the stored key' : 'Enter provider API key'}"><label class="check-label"><input type="checkbox" name="clear_brave">Remove the stored Brave key</label></div>
      <p class="form-error" role="alert"></p><div class="form-actions"><button class="button primary" type="submit">${icon('check')}Save provider settings</button></div></form>
      <section class="monitor-provider-coverage"><h3>Current engine coverage</h3>${state.monitorEngines.map(engine => `<div class="monitor-provider-row"><div><strong>${h(engine.name || engine.id || engine.engine)}</strong><p>${h(engine.provider || '')}${engine.mode ? ` · ${h(engine.mode)}` : ''}</p>${engine.reason || engine.error ? `<p>${h(engine.reason || engine.error)}</p>` : ''}${engine.coverage ? `<p>${h(engine.coverage)}</p>` : ''}</div>${badge(monitorEngineState(engine))}</div>`).join('')}</section>`, true);
    const version = state.modalVersion; let busy = false;
    bindForm($('#monitor-provider-form'), async form => {
      if (busy || !monitorModalActive(version)) return; busy = true;
      try {
        const payload = {serpapi_key: String(form.get('serpapi_key') || '').trim(), brave_key: String(form.get('brave_key') || '').trim(), clear_serpapi: form.has('clear_serpapi'), clear_brave: form.has('clear_brave')};
        if ((payload.clear_serpapi && payload.serpapi_key) || (payload.clear_brave && payload.brave_key)) throw new Error('Choose a replacement key or remove the stored key, not both.');
        await patch('/api/monitoring/providers', payload);
        if (monitorModalActive(version)) {$('#monitor-serpapi-key').value = ''; $('#monitor-brave-key').value = ''; closeModal();}
        toast('Search provider settings saved.'); if (state.route === 'monitoring') await loadMonitoring({quiet: true});
      } finally {busy = false;}
    });
  }
  async function openMonitorRun(runId) {
    const before = state.modalVersion, route = state.routeToken;
    const data = await api(`/api/monitoring/runs/${runId}`);
    if (before !== state.modalVersion || route !== state.routeToken || !state.authenticated) return;
    const run = data.run || {};
    showModal(`Search run #${runId}`, `<div class="monitor-run-detail"><div class="monitor-schedule-heading"><strong>${h(run.model_name || `Model ${run.model_id}`)}</strong>${badge(run.status)}</div><p class="field-help">Started ${time(run.started_at || run.created_at)} · finished ${time(run.finished_at)}</p>${monitorCoverageMarkup(run.coverage)}${list(run.warnings).map(warning => `<p class="form-error">${h(warning)}</p>`).join('')}${run.omitted_queries ? `<p class="form-error">${number(run.omitted_queries)} queries were omitted by the saved limit.</p>` : ''}<div class="monitor-task-list">${list(run.tasks).map(task => `<article class="monitor-task"><div><strong>${h(monitorEngineName(task.engine))}</strong>${badge(task.status)}</div><p class="monitor-query-text">${h(task.query || '')}</p><p class="field-help">${number(task.result_count || 0)} results${task.provider ? ` · ${h(task.provider)}` : ''}${task.mode ? ` · ${h(task.mode)}` : ''}</p>${task.error ? `<p class="form-error">${h(task.error)}</p>` : ''}</article>`).join('') || '<p class="field-help">No per-query outcomes have been recorded yet.</p>'}</div><button id="refresh-monitor-run" class="button secondary small">${icon('refresh')}Refresh this run</button></div>`, true);
    on($('#refresh-monitor-run'), 'click', () => openMonitorRun(runId));
  }
  async function openMonitorFinding(findingId) {
    const before = state.modalVersion, route = state.routeToken;
    const data = await api(`/api/monitoring/findings/${findingId}`);
    if (before !== state.modalVersion || route !== state.routeToken || !state.authenticated) return;
    const finding = data.finding || {}, signals = monitorSignals(finding.signals);
    showModal(`Review · ${finding.model_name || `Model ${finding.model_id}`}`, `<div class="monitor-finding-detail"><h3>${h(finding.title || 'Search finding')}</h3>${monitorExternal(finding.url, finding.url, 'monitor-detail-link')}<p class="monitor-snippet">${h(finding.snippet || 'No search snippet was provided.')}</p>${signals.length ? `<ul class="score-reasons">${signals.map(signal => `<li>${h(signal)}</li>`).join('')}</ul>` : ''}<p class="field-help">First seen ${time(finding.first_seen)} · last seen ${time(finding.last_seen)}. Search results may refer to another person; review the source and identity before approving a removal request.</p></div>
      <form id="monitor-finding-form"><div class="field"><label for="monitor-review-status">Review status</label><select id="monitor-review-status" name="status">${monitorStatuses.map(([value, label]) => `<option value="${value}" ${finding.status === value ? 'selected' : ''}>${label}</option>`).join('')}</select></div><div class="field"><label for="monitor-review-notes">Review notes</label><textarea id="monitor-review-notes" name="notes" rows="3" maxlength="10000">${h(finding.notes || '')}</textarea></div><div class="field"><label for="monitor-removal-reason">Reason for a removal request</label><textarea id="monitor-removal-reason" name="removal_reason" rows="3" maxlength="4000" placeholder="Describe the specific content and why you are requesting removal.">${h(finding.removal_reason || '')}</textarea></div><div class="field"><label for="monitor-request-reference">Submitted request or case reference</label><input id="monitor-request-reference" name="request_reference" maxlength="1000" value="${h(finding.request_reference || '')}" placeholder="Optional platform case ID or your reference"><p class="field-help">Submitted and resolved are tracking statuses. Saving this form does not send a report or remove content.</p></div><p class="form-error" role="alert"></p><div class="form-actions"><button id="monitor-save-review" class="button primary" type="submit">${icon('check')}Save review</button><button id="monitor-removal-draft" class="button secondary" type="button">${icon('edit')}Prepare removal draft</button></div></form><div id="monitor-draft-output" class="monitor-draft-output" hidden></div>`, true);
    const version = state.modalVersion; let busy = false;
    const saveReview = async form => {
      const payload = {ids: [findingId], status: String(form.get('status')), notes: String(form.get('notes') || ''), removal_reason: String(form.get('removal_reason') || ''), request_reference: String(form.get('request_reference') || '')};
      const result = await post('/api/monitoring/findings/review', payload);
      if (!result.updated) throw new Error(list(result.results).find(row => Number(row.id) === findingId)?.reason || 'The review was not saved. Refresh this finding before retrying.');
      Object.assign(finding, payload); return payload;
    };
    bindForm($('#monitor-finding-form'), async form => {
      if (busy || !monitorModalActive(version)) return; busy = true;
      try {await saveReview(form); if (monitorModalActive(version)) closeModal(); toast('Finding review saved.'); if (state.route === 'monitoring') await loadMonitoring({quiet: true});} finally {busy = false;}
    });
    on($('#monitor-removal-draft'), 'click', async event => {
      if (busy || !monitorModalActive(version)) return; busy = true; event.currentTarget.disabled = true;
      const error = $('.form-error', $('#monitor-finding-form'));
      try {
        const form = new FormData($('#monitor-finding-form'));
        if (!['approved_for_removal', 'submitted'].includes(form.get('status'))) throw new Error('Review the source and choose Removal approved before preparing a draft.');
        if (!String(form.get('removal_reason') || '').trim()) throw new Error('Enter the specific reason for the removal request.');
        await saveReview(form);
        const draft = await api(`/api/monitoring/findings/${findingId}/draft`);
        if (!monitorModalActive(version)) return;
        error.textContent = ''; renderMonitorDraft(draft);
        if (state.route === 'monitoring') await loadMonitoring({quiet: true});
      } catch (failure) {if (monitorModalActive(version)) error.textContent = failure.message;}
      finally {busy = false; if (monitorModalActive(version)) event.currentTarget.disabled = false;}
    });
  }
  function renderMonitorDraft(draft) {
    const output = $('#monitor-draft-output'); if (!output) return;
    const text = [draft.subject ? `Subject: ${draft.subject}` : '', draft.body || ''].filter(Boolean).join('\n\n');
    output.hidden = false;
    const links = list(draft.help_links || draft.reporting_links || draft.links);
    output.innerHTML = `<h3>Removal request draft</h3><p class="field-help">Review and edit this text before sending it yourself. Removing a source post and removing its search listing are separate requests. No request has been sent by this app.</p><div class="field"><label for="monitor-draft-text">Editable draft</label><textarea id="monitor-draft-text" rows="12"></textarea></div><button id="monitor-copy-draft" class="button secondary small">${icon('duplicate')}Copy draft</button><p id="monitor-copy-result" class="field-help" role="status"></p>${links.length ? `<h3 class="section-gap">Reporting options</h3><div class="monitor-reporting-links">${links.map(link => `<div>${monitorExternal(link.url, link.name || link.label || link.title || 'Reporting guidance')}${link.description ? `<p class="field-help">${h(link.description)}</p>` : ''}</div>`).join('')}</div>` : ''}`;
    $('#monitor-draft-text').value = text;
    on($('#monitor-copy-draft'), 'click', async () => {
      const textarea = $('#monitor-draft-text'), version = state.modalVersion;
      if (typeof navigator !== 'undefined' && navigator.clipboard?.writeText) {await navigator.clipboard.writeText(textarea.value); if (monitorModalActive(version)) $('#monitor-copy-result').textContent = 'Draft copied. Review it before submitting through the relevant site.';}
      else {textarea.focus(); textarea.select(); $('#monitor-copy-result').textContent = 'Draft selected. Use your browser or device Copy action.';}
    });
  }
  function openManualFinding(modelId) {
    const model = state.models.find(row => row.id === modelId); if (!model) return;
    showModal(`Add a finding · ${model.name}`, `<form id="monitor-manual-form"><p class="field-help">Keep a URL you found manually in this model's review queue. Saving it records the link and notes; it does not fetch the page or submit a report.</p>${field('monitor-manual-url', 'Post or page URL', 'url', '', 'required maxlength="8192" placeholder="https://example.com/post"')}${field('monitor-manual-title', 'Title (optional)', 'text', '', 'maxlength="2000"')}<div class="field"><label for="monitor-manual-notes">Notes</label><textarea id="monitor-manual-notes" name="notes" rows="3" maxlength="10000"></textarea></div><p class="form-error" role="alert"></p><div class="form-actions"><button class="button primary" type="submit">${icon('plus')}Add to review queue</button></div></form>`);
    const version = state.modalVersion; let busy = false;
    bindForm($('#monitor-manual-form'), async form => {
      if (busy || !monitorModalActive(version)) return; busy = true;
      try {const url = safeURL(form.get('monitor-manual-url')); if (!url) throw new Error('Enter a complete HTTP or HTTPS page URL.'); await post(`/api/models/${modelId}/monitoring/findings`, {url, title: String(form.get('monitor-manual-title') || ''), notes: String(form.get('notes') || '')}); if (monitorModalActive(version)) closeModal(); toast('URL added to the review queue.'); if (state.route === 'monitoring') await loadMonitoring({quiet: true});} finally {busy = false;}
    });
  }

  // Faces enter this queue as candidates; a user's selection enrolls references.
  function updateEnrollmentBadge(value) {
    const count = Number(value || 0), el = $('#nav-enrollment-count');
    if (el) {el.textContent = count ? number(count) : ''; el.setAttribute('aria-label', `${number(count)} faces pending review`);}
  }
  function openEnrollment(modelId = null) {
    state.enrollmentFilters = {model_id: modelId ? String(modelId) : '', status: 'pending'};
    state.enrollmentPage = 1; state.enrollmentSelected.clear();
    if (state.route === 'enrollment') return renderEnrollment(state.routeToken);
    location.hash = 'enrollment';
  }
  async function renderEnrollment(token) {
    await loadModels(); if (token !== state.routeToken) return;
    state.enrollmentSelected.clear();
    const f = state.enrollmentFilters;
    if (f.model_id && !state.models.some(m => String(m.id) === String(f.model_id))) f.model_id = '';
    setPage(pageHeader('Review the next references', 'Matching faces from model collections wait here until you confirm their enrollment.', `<button id="refresh-enrollment" class="button secondary">${icon('refresh')}Refresh queue</button>`, 'FACE ENROLLMENT') + `
      <div class="callout">${icon('scan')}<p>Each candidate matches a reference already enrolled for that model. Check the outlined face and the supporting reference, then select the faces you want to enroll.</p></div>
      <div class="enrollment-filters section-gap"><div class="field"><label for="enrollment-model">Model collection</label><select id="enrollment-model">${modelOptions(f.model_id, 'All model collections')}</select></div><div class="field"><label for="enrollment-status">Review status</label><select id="enrollment-status">${[['pending', 'Pending review'], ['confirmed', 'Confirmed'], ['rejected', 'Rejected'], ['stale', 'Needs a new scan']].map(([value, label]) => `<option value="${value}" ${f.status === value ? 'selected' : ''}>${label}</option>`).join('')}</select></div><div class="enrollment-filter-actions"><button id="scan-enrollment-model" class="button secondary">${icon('scan')}Scan collection</button><button id="collect-enrollment-model" class="button secondary">${icon('search')}Collect images</button></div></div>
      <p id="enrollment-model-help" class="field-help"></p><div id="enrollment-feedback" class="review-feedback" role="status" hidden></div>
      <section class="enrollment-selection" aria-label="Bulk face review"><label class="check-label"><input id="select-visible-faces" type="checkbox">Select visible pending faces</label><span id="enrollment-selected-count" class="count-line">0 selected</span><button id="clear-enrollment-selection" class="link-button">Clear selection</button><div class="enrollment-bulk-actions"><button id="reject-enrollment" class="button secondary">${icon('close')}Reject selected</button><button id="confirm-enrollment" class="button primary">${icon('check')}Confirm & enroll selected</button></div></section>
      <div class="results-bar"><p id="enrollment-count" class="count-line">Loading candidates…</p><span id="enrollment-refresh-hint" class="field-help" role="status"></span></div><div id="enrollment-grid"></div><div id="enrollment-pagination"></div>`);
    updateEnrollmentModelControls();
    for (const [selector, key] of [['#enrollment-model', 'model_id'], ['#enrollment-status', 'status']]) on($(selector), 'change', async e => {
      state.enrollmentFilters[key] = e.target.value; state.enrollmentPage = 1; state.enrollmentSelected.clear();
      $('#enrollment-feedback').hidden = true; updateEnrollmentModelControls(); await loadEnrollment();
    });
    on($('#refresh-enrollment'), 'click', async () => {await loadModels(); updateEnrollmentModelControls(); await loadEnrollment();});
    on($('#select-visible-faces'), 'change', e => {state.enrollmentSelected.clear(); if (e.target.checked) state.enrollmentItems.filter(c => c.status === 'pending').forEach(c => state.enrollmentSelected.add(Number(c.id))); syncEnrollmentSelection();});
    on($('#clear-enrollment-selection'), 'click', () => {state.enrollmentSelected.clear(); syncEnrollmentSelection();});
    on($('#confirm-enrollment'), 'click', () => reviewEnrollment('confirm'));
    on($('#reject-enrollment'), 'click', () => reviewEnrollment('reject'));
    on($('#collect-enrollment-model'), 'click', () => openJobForm(null, '', state.enrollmentFilters.model_id));
    on($('#scan-enrollment-model'), 'click', async e => {
      const modelId = state.enrollmentFilters.model_id; if (!modelId) return;
      e.currentTarget.disabled = true;
      try {const result = await post(`/api/models/${modelId}/scan`); toast(`${number(result.queued)} collection images queued for matching. Candidates will appear as analysis completes.`); await loadEnrollment();}
      finally {updateEnrollmentModelControls();}
    });
    await loadEnrollment();
  }
  function updateEnrollmentModelControls() {
    if (!$('#scan-enrollment-model')) return;
    const model = state.models.find(m => String(m.id) === String(state.enrollmentFilters.model_id));
    $('#scan-enrollment-model').disabled = state.enrollmentBusy || !model || !model.consent || !model.reference_count;
    $('#collect-enrollment-model').disabled = state.enrollmentBusy || !model;
    $('#enrollment-model-help').textContent = !model ? 'Choose a model collection to scan existing images or start a DuckDuckGo search.' : !model.consent ? 'Record permission in the model profile before enrolling references or matching faces.' : !model.reference_count ? 'Enroll the first reference from an image’s detail view. The collection will then be scanned for matching faces.' : `${model.name} · ${number(model.collection_count ?? model.image_count)} collection images · ${number(model.reference_count)} enrolled references. New images are matched automatically when analysis is enabled.`;
  }
  async function loadEnrollment({quiet = false} = {}) {
    const token = state.routeToken, request = ++state.enrollmentRequest;
    const query = new URLSearchParams({...state.enrollmentFilters, page: state.enrollmentPage, limit: 48});
    const data = await api(`/api/enrollment?${query}`);
    if (token !== state.routeToken || state.route !== 'enrollment' || request !== state.enrollmentRequest || !$('#enrollment-grid')) return;
    const scope = state.enrollmentFilters.model_id ? ' in this collection' : '';
    if (!state.enrollmentFilters.model_id) updateEnrollmentBadge(data.pending_count);
    $('#enrollment-count').innerHTML = `<strong>${number(data.total)}</strong> ${state.enrollmentFilters.status === 'pending' ? 'candidates awaiting review' : 'reviewed candidates'}${h(scope)} · ${number(data.pending_count)} pending`;
    if (quiet && (state.enrollmentBusy || state.enrollmentSelected.size || document.activeElement?.closest('.enrollment-grid'))) {
      $('#enrollment-refresh-hint').textContent = 'Your review selection is held. Refresh to load the latest queue.';
      return;
    }
    state.enrollmentItems = list(data.candidates); state.enrollmentSelected.clear();
    $('#enrollment-refresh-hint').textContent = '';
    const pages = Math.max(1, Number(data.pages || 1)); state.enrollmentPages = pages;
    if (state.enrollmentPage > pages) {state.enrollmentPage = pages; await loadEnrollment(); return;}
    $('#enrollment-grid').innerHTML = state.enrollmentItems.length ? `<div class="enrollment-grid">${state.enrollmentItems.map(enrollmentCard).join('')}</div>` : empty(state.enrollmentFilters.status === 'pending' ? 'No faces waiting for review' : 'No candidates in this view', state.enrollmentFilters.status === 'pending' ? 'Enroll a reference for a model, then collect or scan its images. Faces meeting your similarity threshold appear here automatically.' : 'Choose a different status or model collection to see other candidates.', 'scan');
    $$('[data-select-candidate]').forEach(el => on(el, 'change', e => {const id = Number(e.target.dataset.selectCandidate); if (e.target.checked) state.enrollmentSelected.add(id); else state.enrollmentSelected.delete(id); syncEnrollmentSelection();}));
    $$('[data-candidate-image]').forEach(el => on(el, 'click', () => openImage(Number(el.dataset.candidateImage))));
    $$('[data-candidate-reference]').forEach(el => on(el, 'click', () => openImage(Number(el.dataset.candidateReference))));
    $('#enrollment-pagination').innerHTML = pages > 1 ? `<div class="pagination"><button id="previous-enrollment-page" class="button small" ${state.enrollmentPage <= 1 ? 'disabled' : ''}>Previous</button><span>Page ${state.enrollmentPage} of ${pages}</span><button id="next-enrollment-page" class="button small" ${state.enrollmentPage >= pages ? 'disabled' : ''}>Next</button></div>` : '';
    on($('#previous-enrollment-page'), 'click', async () => {state.enrollmentPage--; state.enrollmentSelected.clear(); await loadEnrollment();});
    on($('#next-enrollment-page'), 'click', async () => {state.enrollmentPage++; state.enrollmentSelected.clear(); await loadEnrollment();});
    syncEnrollmentSelection();
  }
  function candidatePreview(candidate) {
    const width = Number(candidate.image_width), height = Number(candidate.image_height);
    const box = list(candidate.face?.bbox).map(Number);
    if (!(width > 0 && height > 0) || !Number.isFinite(width + height) || box.length < 4 || !box.every(Number.isFinite)) return `<img class="candidate-fallback" src="/thumb/${Number(candidate.image_id)}" alt="${h(candidateFaceLabel(candidate))} · Face ${Number(candidate.face_index) + 1}">`;
    const [x, y, bw, bh] = box;
    return `<svg class="candidate-preview" viewBox="0 0 ${width} ${height}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="${h(`${candidateFaceLabel(candidate)} · Face ${Number(candidate.face_index) + 1} outlined`)}"><image href="/thumb/${Number(candidate.image_id)}" x="0" y="0" width="${width}" height="${height}" preserveAspectRatio="xMidYMid meet"/><rect class="candidate-face-box" x="${Math.max(0, x)}" y="${Math.max(0, y)}" width="${Math.max(0, bw)}" height="${Math.max(0, bh)}" vector-effect="non-scaling-stroke"/></svg>`;
  }
  function enrollmentCard(candidate) {
    const pending = candidate.status === 'pending', id = Number(candidate.id), imageId = Number(candidate.image_id);
    return `<article class="candidate-card" data-candidate-card="${id}"><div class="candidate-heading"><label class="check-label"><input type="checkbox" data-select-candidate="${id}" ${pending ? '' : 'disabled'} aria-label="Select ${h(candidateFaceLabel(candidate))}, face ${Number(candidate.face_index) + 1} in image ${imageId}"><strong>${h(candidate.model_name || `Model ${candidate.model_id}`)}</strong></label>${badge(candidate.status)}</div><button class="candidate-image-button" data-candidate-image="${imageId}" aria-label="Open candidate image ${imageId} with detection boxes">${candidatePreview(candidate)}<span class="candidate-face-label" title="${h(candidateFaceLabel(candidate))}">${h(candidateFaceLabel(candidate))} · Face ${Number(candidate.face_index) + 1}</span></button><div class="candidate-details"><p class="candidate-title" title="${h(candidate.title)}">${h(candidate.title || `Image ${imageId}`)}</p><div class="candidate-score"><span>Cosine similarity</span><strong>${Number(candidate.score).toFixed(3)}</strong></div><p class="field-help">Higher scores mean closer face similarity; this is not a probability.</p>${candidate.reference_image_id ? `<button class="candidate-reference" data-candidate-reference="${Number(candidate.reference_image_id)}" aria-label="Open supporting reference for ${h(candidate.model_name || 'Unknown face')}, face ${Number(candidate.reference_face_index) + 1}"><img src="/thumb/${Number(candidate.reference_image_id)}" alt="${h(candidate.model_name || 'Unknown face')} reference" loading="lazy"><span><strong title="${h(candidate.model_name || 'Unknown face')}">${h(candidate.model_name || 'Unknown face')} reference</strong><span>Face ${Number(candidate.reference_face_index) + 1} · Image #${Number(candidate.reference_image_id)}</span><span>Open to compare ${icon('arrow')}</span></span></button>` : '<p class="field-help">The supporting reference is no longer available.</p>'}${candidate.reason ? `<p class="candidate-reason">${h(candidate.reason)}</p>` : ''}<p class="field-help">${candidate.status === 'pending' ? 'Queued' : 'Updated'} ${h(time(candidate.updated_at || candidate.created_at))}</p></div></article>`;
  }
  function syncEnrollmentSelection() {
    if (!$('#enrollment-selected-count')) return;
    const available = state.enrollmentItems.filter(c => c.status === 'pending').map(c => Number(c.id));
    const count = state.enrollmentSelected.size;
    $('#enrollment-selected-count').textContent = `${number(count)} selected`;
    const all = $('#select-visible-faces'); all.checked = available.length > 0 && available.every(id => state.enrollmentSelected.has(id)); all.indeterminate = count > 0 && !all.checked; all.disabled = state.enrollmentBusy || !available.length;
    for (const selector of ['#confirm-enrollment', '#reject-enrollment', '#clear-enrollment-selection']) $(selector).disabled = state.enrollmentBusy || count === 0;
    for (const selector of ['#enrollment-model', '#enrollment-status', '#refresh-enrollment']) {const el = $(selector); if (el) el.disabled = state.enrollmentBusy;}
    if ($('#previous-enrollment-page')) $('#previous-enrollment-page').disabled = state.enrollmentBusy || state.enrollmentPage <= 1;
    if ($('#next-enrollment-page')) $('#next-enrollment-page').disabled = state.enrollmentBusy || state.enrollmentPage >= state.enrollmentPages;
    $$('[data-select-candidate]').forEach(el => {const id = Number(el.dataset.selectCandidate); el.checked = state.enrollmentSelected.has(id); el.disabled = state.enrollmentBusy || !available.includes(id); const card = el.closest('.candidate-card'); if (card) card.classList.toggle('selected', el.checked);});
    updateEnrollmentModelControls();
  }
  async function reviewEnrollment(action) {
    if (state.enrollmentBusy || !state.enrollmentSelected.size) return;
    const ids = [...state.enrollmentSelected];
    if (ids.length > 100) throw new Error('Review up to 100 faces at a time.');
    const scope = state.enrollmentFilters.model_id;
    state.enrollmentBusy = true; syncEnrollmentSelection();
    const token = state.routeToken;
    try {
      const result = await post('/api/enrollment/review', {ids, action, ...(scope ? {model_id: Number(scope)} : {})});
      state.enrollmentSelected.clear();
      await loadModels(); updateEnrollmentBadge(state.models.reduce((sum, model) => sum + Number(model.pending_enrollment_count || 0), 0));
      if (token !== state.routeToken || state.route !== 'enrollment') return;
      await loadEnrollment();
      const summary = `${number(result.confirmed)} enrolled, ${number(result.rejected)} rejected, ${number(result.skipped)} skipped.`;
      const feedback = $('#enrollment-feedback'); feedback.hidden = false;
      const skipped = list(result.results).filter(item => item.error || item.status === 'stale' || item.status === 'skipped');
      feedback.innerHTML = `<strong>${h(summary)}</strong>${skipped.length ? `<ul>${skipped.map(item => `<li>Candidate #${Number(item.id)}: ${h(item.error || item.reason || item.status)}</li>`).join('')}</ul>` : ''}`;
      toast(summary, Number(result.skipped) > 0);
    } finally {state.enrollmentBusy = false; syncEnrollmentSelection();}
  }

  // Logical auto tags have their own provenance and never replace manual tags.
  async function renderTagging(token) {
    const data = await api('/api/tagging'); if (token !== state.routeToken) return;
    const settings = {enabled: true, min_confidence: .5, model_min_images: 2, model_min_fraction: .3, inherit_model_tags: true, ...(data.settings || {})};
    state.taggingDraft = {settings, rules: list(data.rules).map(rule => ({...rule}))};
    state.taggingStatus = data.status || {}; state.taggingDirty = false;
    setPage(pageHeader('Let the evidence organize', 'Generate explainable tags from objects, faces, confirmed model links, and logical rules.', `<button class="button secondary" id="reload-tagging">${icon('refresh')}Refresh</button><button class="button primary" id="rebuild-tags">${icon('tag')}Rebuild all auto tags</button>`, 'AUTOMATIC TAGGING') + `
      <div class="tagging-layout"><form id="tagging-form"><section class="panel"><div class="panel-header"><div><h2>Tagging settings</h2><p>Control the evidence required to generate a tag</p></div>${icon('tag')}</div>
        <label class="check-label tagging-switch"><input type="checkbox" name="enabled" ${settings.enabled ? 'checked' : ''}>Enable automatic tagging</label><p class="field-help">When disabled, retagging clears generated tags. Manual tags remain editable in image and model details.</p><div class="form-divider"></div><div class="form-grid">
        ${field('tag-min-confidence', 'Minimum detection confidence', 'number', settings.min_confidence, 'min="0" max="1" step="0.01" required', '0.50 means detections need at least 50% confidence.')}
        ${field('tag-model-min-images', 'Minimum supporting model images', 'number', settings.model_min_images, 'min="1" max="100000" step="1" required', 'A model collection tag needs evidence from at least this many images.')}
        ${field('tag-model-min-fraction', 'Minimum model support (%)', 'number', Number((settings.model_min_fraction * 100).toFixed(2)), 'min="0" max="100" step="0.01" required', 'The supporting images must also reach this share of the model’s assigned or confirmed collection.')}
        </div><label class="check-label"><input type="checkbox" name="inherit_model_tags" ${settings.inherit_model_tags ? 'checked' : ''}>Add profile tags from assigned or confirmed models to their images</label><p class="field-help">These use the model’s manual profile tags. Automatic model collection tags summarize the detected objects and categories.</p>
      </section><section class="panel section-gap"><div class="panel-header"><div><h2>Logical rules</h2><p>Every populated condition group must match</p></div><button type="button" class="button small" id="add-tag-rule">${icon('plus')}Add rule</button></div><div id="tag-rules-list"></div><p id="tagging-draft-status" class="field-help">Preview changes before saving. Rebuild applies saved settings to existing images and models.</p><p class="form-error" role="alert"></p><div class="form-actions"><button class="button primary" type="submit">${icon('check')}Save tagging settings</button></div></section></form>
      <div><section class="panel"><div class="panel-header"><h2>Collection rebuild</h2><span id="tagging-status-badge" class="badge">Ready</span></div><progress id="tagging-progress" class="tagging-progress" max="1" value="0" aria-label="Automatic tag rebuild progress"></progress><div class="tagging-status-grid"><span><strong id="tagging-processed">0</strong>Processed</span><span><strong id="tagging-total">0</strong>Total images</span><span><strong id="tagging-failed">0</strong>Failed</span></div><p id="tagging-progress-note" class="field-help">No rebuild has been started.</p><p id="tagging-last-error" class="form-error" hidden></p></section>
      <section class="panel section-gap"><div class="panel-header"><div><h2>Preview an image</h2><p>Uses this page’s current draft</p></div>${icon('search')}</div><form id="tag-preview-form"><div class="field"><label for="tag-preview-image">Image ID</label><input id="tag-preview-image" name="image_id" type="number" min="1" step="1" required placeholder="e.g. 12"><p class="field-help">The ID appears at the top of an image’s detail view.</p></div><p class="form-error" role="alert"></p><button class="button small" type="submit">Preview tags and reasons</button></form><div id="tag-preview-result" class="section-gap"></div></section>
      <section class="panel section-gap"><h3>How the tags connect</h3><div class="tag-examples"><span class="tag automatic">object:dog</span><p>Detector evidence above your confidence threshold.</p><span class="tag automatic">category:animal</span><p>A category derived from a detected object.</p><span class="tag automatic">model:example</span><p>A model that you assigned or confirmed.</p><span class="tag automatic">collection:object:dog</span><p>A model summary backed by enough associated images.</p></div><p class="field-help">Open an automatic tag in image or model details to inspect its evidence.</p></section></div></div>`);
    renderRules(); updateTaggingStatus(state.taggingStatus);
    on($('#tagging-form'), 'input', markTaggingDirty);
    on($('#add-tag-rule'), 'click', () => openRuleForm());
    on($('#reload-tagging'), 'click', async () => {
      if (state.taggingDirty && !window.confirm('Discard the unsaved tagging changes and reload the saved settings?')) return;
      await renderTagging(state.routeToken);
    });
    bindForm($('#tagging-form'), async () => {
      const result = await patch('/api/tagging', readTaggingDraft());
      state.taggingDirty = false; state.taggingDraft = {settings: result.settings, rules: list(result.rules)};
      toast('Tagging settings saved. Rebuild to apply them across your existing collection.');
      await renderTagging(state.routeToken);
    });
    bindForm($('#tag-preview-form'), async form => {
      if (!$('#tagging-form').reportValidity()) return;
      const result = await post('/api/tagging/preview', {image_id: Number(form.get('image_id')), ...readTaggingDraft()});
      const target = $('#tag-preview-result'); if (!target) return;
      target.innerHTML = `<div class="tag-preview-heading"><h3>Preview · Image #${h(result.image_id)}</h3><span class="badge">Not saved</span></div><h4 class="tag-group-title">Manual tags</h4><div class="tag-list">${list(result.manual_tags).length ? result.manual_tags.map(tag => `<span class="tag manual">${h(tag)}</span>`).join('') : '<span class="field-help">No manual tags.</span>'}</div><h4 class="tag-group-title">Automatic tags</h4>${tagEvidence({auto_tags: result.auto_tags, auto_tag_evidence: result.evidence}, false)}`;
    });
    on($('#rebuild-tags'), 'click', async e => {
      if (state.taggingDirty) {toast('Save your tagging changes before rebuilding.', true); return;}
      e.currentTarget.disabled = true;
      try {const result = await post('/api/tagging/rebuild'); updateTaggingStatus(result.status || result); toast('Automatic tag rebuild started. Progress appears here.');} catch (error) {updateTaggingStatus(state.taggingStatus); throw error;}
    });
  }
  function readTaggingDraft() {
    const form = $('#tagging-form');
    if (!form) return state.taggingDraft;
    const values = new FormData(form);
    return {settings: {enabled: values.has('enabled'), min_confidence: Number(values.get('tag-min-confidence')), model_min_images: Number(values.get('tag-model-min-images')), model_min_fraction: Number(values.get('tag-model-min-fraction')) / 100, inherit_model_tags: values.has('inherit_model_tags')}, rules: state.taggingDraft.rules.map(rule => ({...rule}))};
  }
  function markTaggingDirty() {
    state.taggingDirty = true;
    if ($('#tagging-draft-status')) $('#tagging-draft-status').textContent = 'Unsaved changes. Preview uses this draft; rebuild uses your saved settings.';
    updateTaggingStatus(state.taggingStatus);
  }
  function updateTaggingStatus(status) {
    state.taggingStatus = status || {};
    if (!$('#tagging-status-badge')) return;
    const total = Math.max(0, Number(status.total || 0)), processed = Math.max(0, Number(status.processed || 0)), failed = Math.max(0, Number(status.failed || 0));
    const finished = !status.running && (status.finished_at || (total > 0 && processed >= total)) && !(status.last_error && processed < total);
    const hasRun = !!status.started_at || !!status.finished_at || total > 0;
    const label = status.running ? 'Running' : finished ? (failed ? 'Finished with errors' : 'Finished') : status.last_error ? 'Stopped' : 'Ready';
    const badgeEl = $('#tagging-status-badge'); badgeEl.textContent = label; badgeEl.className = `badge ${status.running ? 'running' : failed || status.last_error ? 'error' : finished ? 'completed' : ''}`;
    $('#tagging-progress').max = Math.max(1, total); $('#tagging-progress').value = Math.min(processed, total);
    $('#tagging-processed').textContent = number(processed); $('#tagging-total').textContent = number(total); $('#tagging-failed').textContent = number(failed);
    $('#tagging-progress-note').textContent = status.running ? 'Rebuilding image tags and model collection summaries. You can continue using the workspace.' : hasRun ? `${number(processed)} of ${number(total)} images processed. Refresh a gallery or model view to see its latest tags.` : 'No rebuild has been started.';
    $('#tagging-last-error').hidden = !status.last_error; $('#tagging-last-error').textContent = status.last_error || '';
    $('#rebuild-tags').disabled = !!status.running || state.taggingDirty;
    $('#rebuild-tags').title = state.taggingDirty ? 'Save the current settings before rebuilding' : '';
    const saveButton = $('#tagging-form button[type=submit]');
    if (saveButton) {saveButton.disabled = !!status.running; saveButton.title = status.running ? 'Wait for the rebuild to finish before saving changes' : '';}
  }
  function ruleSummary(rule) {
    const parts = [];
    if (list(rule.all_objects).length) parts.push(`All objects: ${rule.all_objects.join(', ')}`);
    if (list(rule.any_objects).length) parts.push(`Any object: ${rule.any_objects.join(', ')}`);
    if (Number(rule.min_faces) > 0) parts.push(`At least ${rule.min_faces} detected face${Number(rule.min_faces) === 1 ? '' : 's'}`);
    if (list(rule.model_tags).length) parts.push(`Any manual model tag: ${rule.model_tags.join(', ')}`);
    return parts;
  }
  function renderRules() {
    if (!$('#tag-rules-list') || !state.taggingDraft) return;
    const rules = state.taggingDraft.rules;
    $('#tag-rules-list').innerHTML = rules.length ? rules.map((rule, index) => `<article class="rule-card"><div class="rule-heading"><label class="check-label"><input type="checkbox" data-rule-enabled="${index}" ${rule.enabled ? 'checked' : ''}><strong>${h(rule.name)}</strong></label><div class="rule-actions"><button class="icon-button" type="button" data-edit-rule="${index}" aria-label="Edit rule ${h(rule.name)}">${icon('edit')}</button><button class="icon-button" type="button" data-remove-rule="${index}" aria-label="Remove rule ${h(rule.name)}">${icon('trash')}</button></div></div><div class="rule-conditions">${ruleSummary(rule).map(part => `<span>${h(part)}</span>`).join('<b>AND</b>')}</div><div class="rule-emits"><span class="tag-group-label">Adds</span>${list(rule.emit_tags).map(tag => `<span class="tag automatic">${h(tag)}</span>`).join('')}</div></article>`).join('') : empty('Add a logical rule', 'Combine object detections, face counts, or manual model tags to generate useful context tags.', 'tag');
    $$('[data-rule-enabled]').forEach(el => on(el, 'change', e => {state.taggingDraft.rules[Number(el.dataset.ruleEnabled)].enabled = e.target.checked; markTaggingDirty();}));
    $$('[data-edit-rule]').forEach(el => on(el, 'click', () => openRuleForm(Number(el.dataset.editRule))));
    $$('[data-remove-rule]').forEach(el => on(el, 'click', () => {state.taggingDraft.rules.splice(Number(el.dataset.removeRule), 1); markTaggingDirty(); renderRules();}));
    $('#add-tag-rule').disabled = rules.length >= 50;
  }
  function openRuleForm(index = null) {
    const existing = index == null ? null : state.taggingDraft.rules[index];
    if (!existing && state.taggingDraft.rules.length >= 50) {toast('You can configure up to 50 logical rules.', true); return;}
    const rule = existing || {name: '', enabled: true, all_objects: [], any_objects: [], min_faces: 0, model_tags: [], emit_tags: []};
    showModal(existing ? 'Edit logical rule' : 'Add logical rule', `<p class="modal-description">Populated condition groups are joined with AND. The “any object” and manual model tag groups each match at least one of their listed values.</p><form id="tag-rule-form">${field('rule-name', 'Rule name', 'text', rule.name, 'required maxlength="120" placeholder="e.g. Person with bicycle"')}<label class="check-label"><input type="checkbox" name="rule-enabled" ${rule.enabled ? 'checked' : ''}>Enable this rule</label><div class="form-divider"></div><div class="form-grid">${field('rule-all-objects', 'All of these objects', 'text', list(rule.all_objects).join(', '), 'placeholder="person, bicycle"', 'Every listed detector class must be present above the confidence threshold.')}${field('rule-any-objects', 'Any of these objects', 'text', list(rule.any_objects).join(', '), 'placeholder="dog, cat"', 'At least one listed detector class must be present.')}${field('rule-min-faces', 'Minimum detected faces', 'number', rule.min_faces || 0, 'min="0" max="1000" step="1" required', 'Use 0 to leave the face-count condition inactive.')}${field('rule-model-tags', 'Any manual model tag', 'text', list(rule.model_tags).join(', '), 'placeholder="travel, outdoor"', 'Matches manual tags on assigned or confirmed models.')}</div>${field('rule-emit-tags', 'Tags to add', 'text', list(rule.emit_tags).join(', '), 'required placeholder="context:person-with-bicycle"', 'Separate tags with commas. Use descriptive labels for the visible context.')}<p class="form-error" role="alert"></p><div class="form-actions"><button type="button" class="button secondary" id="cancel-tag-rule">Cancel</button><button type="submit" class="button primary">${existing ? 'Update draft rule' : 'Add draft rule'}</button></div></form>`);
    on($('#cancel-tag-rule'), 'click', closeModal);
    bindForm($('#tag-rule-form'), async form => {
      const value = {id: existing?.id || `rule-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`, name: String(form.get('rule-name')).trim(), enabled: form.has('rule-enabled'), all_objects: tokens(form.get('rule-all-objects')).map(s => s.toLowerCase()), any_objects: tokens(form.get('rule-any-objects')).map(s => s.toLowerCase()), min_faces: Number(form.get('rule-min-faces')), model_tags: tokens(form.get('rule-model-tags')), emit_tags: tokens(form.get('rule-emit-tags'))};
      if (!value.all_objects.length && !value.any_objects.length && value.min_faces === 0 && !value.model_tags.length) throw new Error('Add at least one condition to this rule.');
      if (!value.emit_tags.length) throw new Error('Enter at least one tag for the rule to add.');
      if (value.emit_tags.length > 20 || value.emit_tags.some(tag => tag.length > 80)) throw new Error('Use at most 20 emitted tags, each up to 80 characters.');
      if (value.model_tags.length > 50 || value.model_tags.some(tag => tag.length > 80)) throw new Error('Use at most 50 model tags, each up to 80 characters.');
      if (value.all_objects.length > 80 || value.any_objects.length > 80) throw new Error('Use at most 80 labels in each object condition.');
      if (existing) state.taggingDraft.rules[index] = value; else state.taggingDraft.rules.push(value);
      closeModal(); markTaggingDirty(); renderRules();
    });
  }

  // Analysis settings and actual runtime capability reporting.
  async function renderRecognition(token) {
    const data = await api('/api/settings'); if (token !== state.routeToken) return;
    const s = data.settings || {}, c = data.capabilities || {};
    setPage(pageHeader('Make images searchable', 'Configure local face and object analysis, then process your collection.', `<button id="retry-analysis" class="button primary">${icon('refresh')}Retry pending analysis</button>`, 'RECOGNITION') + `
      <div class="settings-grid"><section class="panel"><div class="panel-header"><div><h2>Recognition settings</h2><p>Use absolute paths to installed ONNX weights</p></div>${icon('scan')}</div><form id="settings-form">
        ${field('yunet_path', 'YuNet face detector', 'text', s.yunet_path || c.model_paths?.yunet_path || '', 'placeholder="/absolute/path/face_detection_yunet_2023mar.onnx"')}
        ${field('sface_path', 'SFace recognition model', 'text', s.sface_path || c.model_paths?.sface_path || '', 'placeholder="/absolute/path/face_recognition_sface_2021dec.onnx"')}
        ${field('object_model_path', 'Object detector', 'text', s.object_model_path || c.model_paths?.object_model_path || '', 'placeholder="/absolute/path/object_detector.onnx"')}
        <div class="form-grid">${field('face_threshold', 'Face similarity threshold', 'number', s.face_threshold ?? 0.5, 'min="0" max="1" step="0.01" required', 'Higher values require a closer match to enrolled references.')}${field('object_threshold', 'Object confidence threshold', 'number', s.object_threshold ?? 0.4, 'min="0.01" max="1" step="0.01" required', 'Higher values retain fewer, more confident object detections.')}</div><p class="form-error" role="alert"></p><div class="form-actions"><button class="button primary" type="submit">Save settings</button></div></form></section>
        <div><section class="panel"><div class="panel-header"><h2>Runtime status</h2><button id="refresh-capabilities" class="icon-button" aria-label="Refresh recognition status">${icon('refresh')}</button></div>${[['opencv', 'OpenCV runtime'], ['faces', 'Face detection'], ['face_matching', 'Face matching'], ['objects', 'Object detection']].map(([key, label]) => {const item = c[key] || {}; return `<div class="setting-card"><div class="panel-header"><h3>${label}</h3>${badge(item.available ? 'ready' : 'unavailable')}</div>${item.version ? `<p class="field-help">Version ${h(item.version)}</p>` : ''}${item.error ? `<p class="capability-error">${h(item.error)}</p>` : ''}</div>`;}).join('')}</section>
        <section class="panel section-gap"><h3>Model installation</h3><p class="field-help">Install the supported weights from the command line, then refresh this view.</p><p class="data-location mono">.venv/bin/python -m imagedetector.model_assets install</p><p class="field-help">Downloaded weights and OpenCV are optional until you enable recognition.</p></section>
        <section class="panel section-gap"><h3>Workspace data</h3><p class="data-location mono">${h(data.data_dir || 'Configured on the server')}</p><a class="button small secondary" href="/api/export/catalog" download>${icon('download')}Export catalog JSON</a><p class="field-help">Catalog metadata export excludes face embeddings and credentials. Back up the data directory to preserve images and references.</p></section></div>
      </div>`);
    bindForm($('#settings-form'), async form => {await patch('/api/settings', {yunet_path: form.get('yunet_path'), sface_path: form.get('sface_path'), object_model_path: form.get('object_model_path'), face_threshold: Number(form.get('face_threshold')), object_threshold: Number(form.get('object_threshold'))}); toast('Recognition settings saved.'); await renderRecognition(state.routeToken);});
    on($('#refresh-capabilities'), 'click', () => renderRecognition(state.routeToken));
    on($('#retry-analysis'), 'click', async e => {e.currentTarget.disabled = true; try {const result = await post('/api/analysis/retry'); toast(`${number(result.queued)} images queued for analysis.`);} finally {if ($('#retry-analysis')) $('#retry-analysis').disabled = false;}});
  }

  // Persistent error log viewer, polled so it works through basic local proxies.
  async function renderLogs(token) {
    await loadJobs(); if (token !== state.routeToken) return;
    setPage(pageHeader('See what’s happening', 'Follow collection activity, recognition results, and errors as they arrive.', '', 'LIVE SYSTEM LOGS') + `<div class="logs-toolbar"><div class="field"><label for="log-level">Level</label><select id="log-level"><option value="">All levels</option><option value="ERROR">Errors</option><option value="WARNING">Warnings</option><option value="INFO">Information</option><option value="DEBUG">Debug</option></select></div><div class="field"><label for="log-job">Collection</label><select id="log-job"><option value="">All collections</option>${state.jobs.map(j => `<option value="${j.id}">${h(j.name)}</option>`).join('')}</select></div><span class="toolbar-spacer"></span><label class="check-label"><input type="checkbox" id="log-autoscroll" ${state.autoscroll ? 'checked' : ''}>Auto-scroll</label><button class="button small" id="pause-logs">${icon(state.logsPaused ? 'play' : 'pause')}${state.logsPaused ? 'Resume view' : 'Pause view'}</button><button class="button small secondary" id="clear-log-view">Clear view</button></div><div id="log-stream" class="log-stream" role="log" aria-label="Live application logs" aria-live="off" tabindex="0"></div><div class="logs-foot"><span id="log-count">No entries loaded</span><span>Refreshes every 3 seconds · Stored logs stay on disk</span></div>`);
    $('#log-level').value = state.logLevel; $('#log-job').value = state.logJob;
    on($('#log-level'), 'change', e => {state.logLevel = e.target.value; paintLogs();}); on($('#log-job'), 'change', e => {state.logJob = e.target.value; paintLogs();});
    on($('#log-autoscroll'), 'change', e => {state.autoscroll = e.target.checked;});
    on($('#pause-logs'), 'click', async () => {state.logsPaused = !state.logsPaused; $('#pause-logs').innerHTML = `${icon(state.logsPaused ? 'play' : 'pause')}${state.logsPaused ? 'Resume view' : 'Pause view'}`; if (!state.logsPaused) await fetchLogs();});
    on($('#clear-log-view'), 'click', () => {state.logs = []; paintLogs();});
    if (!state.logsPaused) await fetchLogs(); else paintLogs();
  }
  async function fetchLogs() {
    const data = await api(`/api/logs?after=${state.lastLog}`);
    const entries = list(data.logs);
    const known = new Set(state.logs.map(l => l.id)); state.logs.push(...entries.filter(l => !known.has(l.id))); state.logs = state.logs.slice(-1000);
    state.lastLog = Math.max(state.lastLog, Number(data.last_id || 0), ...entries.map(l => Number(l.id || 0)));
    if (state.route === 'logs') paintLogs();
  }
  function paintLogs() {
    const stream = $('#log-stream'); if (!stream) return;
    const logs = state.logs.filter(l => (!state.logLevel || String(l.level).toUpperCase() === state.logLevel || (state.logLevel === 'ERROR' && String(l.level).toUpperCase() === 'CRITICAL')) && (!state.logJob || String(l.job_id) === state.logJob));
    stream.innerHTML = logs.length ? logs.map(l => `<div class="log-entry level-${h(String(l.level || '').toLowerCase().replace(/[^a-z]/g, ''))}"><span class="log-time" title="${h(time(l.created_at))}">${h(clock(l.created_at))}</span><span class="log-level">${h(l.level)}</span><div class="log-message">${l.job_id ? `<span class="log-job">[Job ${h(l.job_id)}]</span>` : ''}${h(l.message)}${l.details ? `<div class="log-detail">${h(typeof l.details === 'object' ? JSON.stringify(l.details) : l.details)}</div>` : ''}</div></div>`).join('') : empty(state.logsPaused ? 'Log view is paused' : 'No matching log entries', 'Activity and errors will appear here as jobs run. Adjust the filters to see other entries.', 'terminal');
    $('#log-count').textContent = `${number(logs.length)} visible · ${number(state.logs.length)} buffered${state.logsPaused ? ' · paused' : ''}`;
    if (state.autoscroll) stream.scrollTop = stream.scrollHeight;
  }
  async function poll() {
    if (!state.authenticated || state.pollBusy || document.hidden) return;
    state.pollBusy = true; state.pollCount++;
    try {
      if (state.modelUpload && modelUploadActive(state.modelUpload)) await refreshModelReferenceUploads(state.modelUpload, true);
      if (state.route === 'overview') {const [overview, resources] = await Promise.all([api('/api/overview'), api('/api/resources')]); if (state.route === 'overview') {updateOverview(overview); updateResources(resources);}}
      else if (state.route === 'jobs') {await loadJobs(); if (state.route === 'jobs') updateJobsList();}
      else if (state.route === 'models' && !$('#modal').open && state.pollCount % 4 === 0) {await loadModels(); if (state.route === 'models') updateModels();}
      else if (state.route === 'monitoring' && !state.monitorBusy) await loadMonitoring({quiet: true});
      else if (state.route === 'enrollment' && !state.enrollmentBusy && !$('#modal').open) {await loadEnrollment({quiet: true}); if (state.enrollmentFilters.model_id && state.pollCount % 4 === 0) {const data = await api('/api/overview'); updateEnrollmentBadge(data.counts?.pending_enrollment);}}
      else if (state.route === 'tagging') {const data = await api('/api/tagging/status'); if (state.route === 'tagging') updateTaggingStatus(data.status || data);}
      else if (state.route === 'logs' && !state.logsPaused) await fetchLogs();
      else if (state.pollCount % 4 === 0) {const overview = await api('/api/overview'); $('#nav-image-count').textContent = number(overview.counts?.images); $('#nav-running-count').textContent = overview.counts?.running ? number(overview.counts.running) : ''; updateEnrollmentBadge(overview.counts?.pending_enrollment);}
    } catch {connected(false);} finally {state.pollBusy = false;}
  }

  // Initialization.
  icons();
  on($('#login-form'), 'submit', async e => {e.preventDefault(); const button = $('button', e.currentTarget); button.disabled = true; $('#login-error').textContent = ''; try {let session = await post('/api/login', {password: $('#password').value}); $('#password').value = ''; if (!session.csrf_token) session = await api('/api/session'); await startSession(session);} catch (error) {$('#login-error').textContent = error.message;} finally {button.disabled = false;}});
  on($('#logout-button'), 'click', async () => {await post('/api/logout'); state.logs = []; state.lastLog = 0; showLogin();});
  on($('#global-new-job'), 'click', () => openJobForm());
  on($('#modal-close'), 'click', closeModal);
  $('#modal').addEventListener('click', event => {if (event.target === $('#modal')) {const rect = $('#modal').getBoundingClientRect(); if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) closeModal();}});
  $('#modal').addEventListener('close', () => {state.modalVersion++; detachModelUpload(); state.modalImage = null; state.modalImageData = null;});
  on($('#menu-button'), 'click', () => {const open = !$('#sidebar').classList.contains('open'); $('#sidebar').classList.toggle('open', open); $('#nav-scrim').hidden = !open; $('#menu-button').setAttribute('aria-expanded', String(open));});
  on($('#nav-scrim'), 'click', closeNavigation);
  window.addEventListener('hashchange', () => {if ($('#modal').open) closeModal(); navigate();});
  window.addEventListener('resize', () => {drawChart($('#resource-chart'), state.resources); if (state.modalImageData) drawBoxes(state.modalImageData);});
  document.addEventListener('visibilitychange', () => {if (!document.hidden) poll();});
  api('/api/session').then(session => session.authenticated ? startSession(session) : showLogin()).catch(error => {showLogin(); $('#login-error').textContent = error.message;});
})();
