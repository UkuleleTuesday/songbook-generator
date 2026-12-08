// Lint tab: check one tab or a whole songbook against the tabbing guide's
// mechanical rules, using the API's /lint routes, and show a report.
//
// A songbook is linted tab by tab from here so the report fills in as it goes
// and no request has to read the whole book. The API runs on one instance
// that serves one request at a time, so two in flight is enough to hide the
// network round trip; more would only queue, and get 429s when it's busy.
//
// Deep links: #lint/tab/<doc id> and #lint/edition/<edition id> open the tab
// and run the lint.
(() => {
  const CONCURRENCY = 2;
  const RETRIES = 3;
  const DOC_URL_RE = /\/document\/d\/([-\w]{20,})/;
  const DOC_ID_RE = /^[-\w]{25,}$/;

  const $ = (id) => document.getElementById(id);
  let rules = {};            // code -> {code, name, title, guide_rule, summary}
  let rulesLoaded = null;
  // One run per scope, so switching between "One tab" and "Whole songbook"
  // shows each its own report, and Run again re-runs what's on screen.
  const runs = { tab: null, edition: null };
  let scope = 'tab';
  const current = () => runs[scope];
  const visible = (r) => r === runs[r.kind] && r.kind === scope;

  // --- small DOM helpers (text only: reports quote document text) ---------

  function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs)) {
      if (value === undefined || value === null || value === false) continue;
      if (key === 'class') node.className = value;
      else if (key === 'text') node.textContent = value;
      else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
      else node.setAttribute(key, value === true ? '' : value);
    }
    for (const child of children.flat()) {
      if (child === null || child === undefined || child === false) continue;
      node.append(child instanceof Node ? child : document.createTextNode(child));
    }
    return node;
  }

  const icon = (name) => el('i', { class: 'material-icons', 'aria-hidden': 'true', text: name });
  const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  async function getJson(path, signal, attempt = 0) {
    const res = await fetch(`${apiBase}${path}`, { signal });
    // Busy or cold-starting: back off and try again.
    if ((res.status === 429 || res.status === 503) && attempt < RETRIES) {
      await sleep(1000 * 2 ** attempt);
      if (signal && signal.aborted) throw new DOMException('Aborted', 'AbortError');
      return getJson(path, signal, attempt + 1);
    }
    let body = null;
    try { body = await res.json(); } catch (_) { /* not JSON */ }
    if (!res.ok) {
      const err = new Error((body && body.error) || `API returned ${res.status}`);
      err.status = res.status;
      throw err;
    }
    return body;
  }

  function loadRules() {
    if (!rulesLoaded) {
      rulesLoaded = getJson('/lint/rules')
        .then((body) => { rules = Object.fromEntries(body.rules.map((r) => [r.code, r])); })
        .catch(() => { rulesLoaded = null; });
    }
    return rulesLoaded;
  }

  // --- scope toggle and edition picker ------------------------------------

  function setScope(next) {
    scope = next;
    document.querySelector(`input[name="lint_scope"][value="${scope}"]`).checked = true;
    $('lint-tab-form').hidden = scope !== 'tab';
    $('lint-edition-form').hidden = scope !== 'edition';
    $('lint-matches').hidden = true;
    showError((current() && current().error) || '');
    // Bring back this scope's report, and its progress if it's still running.
    const r = current();
    setBusy(!!r && !r.done);
    if (r && !r.done && r.progress) showProgress(...r.progress);
    else hideProgress();
    renderReport();
    history.replaceState(null, '', r ? `#lint/${r.hash}` : '#lint');
  }

  function fillEditions(editions) {
    const select = $('lint-edition-select');
    select.replaceChildren(el('optgroup', { label: 'Everything' },
      el('option', { value: 'all', text: 'All tabs (every tab in the song sheet folders)' })));
    const usable = editions.filter((e) => e.status !== 'error');
    if (!usable.length) {
      select.append(el('option', { value: '', disabled: true, text: 'Could not load editions' }));
    }
    const groups = [['config', 'Standard'], ['drive', 'Google Drive']];
    for (const [source, label] of groups) {
      const items = usable.filter((e) => e.source === source);
      if (!items.length) continue;
      select.append(el('optgroup', { label },
        items.map((e) => el('option', { value: e.id, text: e.title || e.id }))));
    }
    const wanted = select.dataset.wanted || 'current';
    if ([...select.options].some((o) => o.value === wanted)) select.value = wanted;
  }

  // --- progress, errors ---------------------------------------------------

  function showProgress(done, total, text) {
    const box = $('lint-progress');
    box.hidden = false;
    const pct = total ? Math.round((done / total) * 100) : 0;
    box.querySelector('.lint-progress-fill').style.width = `${total ? pct : 100}%`;
    box.querySelector('.lint-progress-fill').classList.toggle('is-indeterminate', !total);
    box.querySelector('.lint-progress-text').textContent = text;
  }

  function hideProgress() { $('lint-progress').hidden = true; }

  function showError(message) {
    const box = $('lint-error');
    box.replaceChildren(icon('error_outline'), el('span', { text: message }));
    box.hidden = !message;
  }

  function setBusy(busy) {
    document.querySelectorAll('#lint-panel .lint-run-btn').forEach((b) => { b.disabled = busy; });
  }

  // --- runs -----------------------------------------------------------------

  function newRun(kind, title, hash) {
    if (runs[kind]) runs[kind].controller.abort();
    if (scope !== kind) setScope(kind);
    const run = {
      kind,                  // 'tab' or 'edition'
      title,
      hash,                  // the deep link: tab/<id> or edition/<id>
      progress: null,        // [done, total, text], to restore on scope switch
      error: '',             // why the run stopped, to restore on scope switch
      tabs: [],              // [{id, name, url}] in songbook order
      results: new Map(),    // id -> {report} or {error}
      controller: new AbortController(),
      filter: null,          // rule code to show, or null for all
      open: new Set(),       // tab ids whose details are open
      sort: 'issues',
      done: false,
    };
    runs[kind] = run;
    setHash(hash);
    showError('');
    $('lint-matches').hidden = true;
    $('lint-report').replaceChildren();
    setBusy(true);
    return run;
  }

  // Progress of run r, shown only while its scope is on screen.
  function progress(r, done, total, text) {
    r.progress = [done, total, text];
    if (visible(r)) showProgress(done, total, text);
  }

  function runError(r, message) {
    r.error = message;
    if (visible(r)) showError(message);
  }

  function finishRun(r) {
    if (r !== runs[r.kind]) return;
    r.done = true;
    if (!visible(r)) return;
    setBusy(false);
    hideProgress();
    renderReport();
  }

  async function lintTabs(r) {
    let next = 0;
    let finished = 0;
    const total = r.tabs.length;
    progress(r, 0, total, `Linting ${plural(total, 'tab')}…`);
    const worker = async () => {
      while (next < total && !r.controller.signal.aborted) {
        const tab = r.tabs[next++];
        try {
          const report = await getJson(`/lint/tab?id=${encodeURIComponent(tab.id)}`, r.controller.signal);
          r.results.set(tab.id, { report });
          if (r.kind === 'tab') r.title = report.tab.name;
        } catch (err) {
          if (err.name === 'AbortError') return;
          r.results.set(tab.id, { error: err.message });
        }
        finished++;
        if (r !== runs[r.kind]) return;
        progress(r, finished, total, `Linted ${finished} of ${total} — ${tab.name}`);
        if (visible(r)) renderReport();
      }
    };
    await Promise.all(Array.from({ length: Math.min(CONCURRENCY, total) }, worker));
  }

  async function lintOneTab(tab) {
    const r = newRun('tab', tab.name, `tab/${tab.id}`);
    r.tabs = [tab];
    r.open.add(tab.id);
    await loadRules();
    await lintTabs(r);
    finishRun(r);
  }

  async function lintEdition(editionId) {
    const option = [...$('lint-edition-select').options].find((o) => o.value === editionId);
    const label = option ? option.textContent : editionId;
    const r = newRun('edition', label, `edition/${editionId}`);
    r.editionId = editionId;
    progress(r, 0, 0, `Finding the songs in ${label}…`);
    try {
      const [body] = await Promise.all([
        getJson(`/lint/edition?id=${encodeURIComponent(editionId)}`, r.controller.signal),
        loadRules(),
      ]);
      r.title = body.edition.title || label;
      r.tabs = body.tabs;
    } catch (err) {
      if (err.name !== 'AbortError') runError(r, `Could not list the songs: ${err.message}`);
      r.done = true;
      if (visible(r)) { setBusy(false); hideProgress(); }
      return;
    }
    if (!r.tabs.length) {
      runError(r, `${r.title} has no Google Docs songs to lint.`);
      finishRun(r);
      return;
    }
    await lintTabs(r);
    finishRun(r);
  }

  async function lintFromInput(text) {
    text = text.trim();
    if (!text) return;
    const match = text.match(DOC_URL_RE);
    const id = match ? match[1] : (DOC_ID_RE.test(text) ? text : null);
    if (id) {
      await lintOneTab({ id, name: 'Tab', url: `https://docs.google.com/document/d/${id}/edit` });
      return;
    }
    showError('');
    setBusy(true);
    showProgress(0, 0, `Searching for “${text}”…`);
    // The search isn't a run: if the scope changed meanwhile, drop it.
    const stillHere = () => scope === 'tab';
    try {
      const body = await getJson(`/lint/search?q=${encodeURIComponent(text)}`);
      if (!stillHere()) return;
      hideProgress();
      setBusy(false);
      if (body.tabs.length === 1) {
        await lintOneTab(body.tabs[0]);
      } else if (!body.tabs.length) {
        showError(`No tab in the song sheet folders has “${text}” in its name.`);
      } else {
        showMatches(body.tabs);
      }
    } catch (err) {
      if (!stillHere()) return;
      hideProgress();
      setBusy(false);
      showError(`Search failed: ${err.message}`);
    }
  }

  function showMatches(tabs) {
    const box = $('lint-matches');
    box.replaceChildren(
      el('span', { class: 'editions-section-label', text: `${tabs.length} tabs match — pick one` }),
      el('ul', {}, tabs.map((tab) => el('li', {},
        el('button', { type: 'button', class: 'lint-match-btn', onclick: () => lintOneTab(tab) },
          icon('description'), tab.name)))),
    );
    box.hidden = false;
  }

  // --- the report -------------------------------------------------------------

  function tally(r) {
    const perRule = new Map();
    let issues = 0;
    let warnings = 0;
    let dirty = 0;
    let linted = 0;
    const failed = [];
    for (const tab of r.tabs) {
      const result = r.results.get(tab.id);
      if (!result) continue;
      if (result.error) { failed.push({ tab, error: result.error }); continue; }
      linted++;
      const { report } = result;
      if (report.count) dirty++;
      issues += report.count;
      warnings += report.count - (report.errors ?? report.count);
      for (const [code, s] of Object.entries(report.statistics)) {
        perRule.set(code, {
          rule: s.rule,
          severity: s.severity || 'error',
          count: (perRule.has(code) ? perRule.get(code).count : 0) + s.count,
        });
      }
    }
    return { perRule, issues, warnings, dirty, linted, failed };
  }

  function renderReport() {
    const r = current();
    if (!r) {
      $('lint-report').replaceChildren();
      return;
    }
    const t = tally(r);
    const root = $('lint-report');
    const parts = [renderSummary(r, t)];
    // One tab lists its issues right below; the chart only helps when there are many.
    if (t.perRule.size && (r.kind === 'edition' || t.issues > 5)) parts.push(renderRuleBar(r, t));
    parts.push(renderTabs(r));
    if (t.failed.length) parts.push(renderFailed(t.failed));
    root.replaceChildren(...parts);
  }

  function renderSummary(r, t) {
    const clean = r.done && !t.issues && !t.failed.length && t.linted;
    let headline;
    if (r.kind === 'tab') {
      const result = r.results.get(r.tabs[0].id);
      const tab = (result && result.report && result.report.tab) || r.tabs[0];
      headline = el('div', { class: 'lint-summary-title' },
        el('a', { href: tab.url, target: '_blank', rel: 'noopener noreferrer', text: tab.name }),
        el('a', { href: tab.url, target: '_blank', rel: 'noopener noreferrer', class: 'lint-open-doc', title: 'Open in Google Docs' }, icon('open_in_new')));
    } else {
      headline = el('div', { class: 'lint-summary-title', text: r.title });
    }
    let line;
    // "3 issues, 1 of them a warning": warnings are worth a look, not blockers.
    let ofWhich = '';
    if (t.warnings === t.issues && t.issues) ofWhich = t.issues === 1 ? ', a warning' : ', all warnings';
    else if (t.warnings) ofWhich = `, ${t.warnings} of them ${t.warnings === 1 ? 'a warning' : 'warnings'}`;
    if (r.kind === 'tab') {
      line = t.linted ? (t.issues ? plural(t.issues, 'issue') + ofWhich : 'No issues') : '';
    } else {
      line = `${plural(t.issues, 'issue')}${ofWhich}${ofWhich ? ',' : ''} in ${t.dirty} of ${plural(t.linted, 'tab')}` +
        (r.done ? '' : ` (${t.linted + t.failed.length} of ${r.tabs.length} checked)`);
    }
    const actions = el('div', { class: 'lint-summary-actions' },
      el('button', { type: 'button', class: 'lint-small-btn', title: 'Share a link that re-runs this report', onclick: (e) => shareLink(e.currentTarget) },
        icon('share'), 'Share'),
      r.done && (t.issues || t.failed.length)
        ? el('button', { type: 'button', class: 'lint-small-btn', onclick: (e) => copyMarkdown(e.currentTarget) },
          icon('content_copy'), 'Copy as Markdown')
        : null,
      r.done ? el('button', { type: 'button', class: 'lint-small-btn', onclick: rerun }, icon('refresh'), 'Run again') : null);
    let tone = '';
    if (clean) tone = ' lint-summary--clean';
    else if (t.issues > t.warnings) tone = ' lint-summary--errors';
    else if (t.issues) tone = ' lint-summary--warnings';
    return el('div', { class: `lint-summary${tone}` },
      icon(clean ? 'check_circle' : (t.issues ? 'rule' : 'hourglass_empty')),
      el('div', { class: 'lint-summary-body' },
        headline,
        el('div', { class: 'lint-summary-line', text: line }),
        clean ? el('div', { class: 'lint-summary-note', text: 'Follows every rule the linter checks. A reviewer still checks the rest of the guide.' }) : null),
      actions);
  }

  function ruleTitle(code, severity) {
    const rule = rules[code];
    const warning = severity === 'warning' ? 'Warning: worth a look, not a blocker.\n' : '';
    if (!rule) return warning + code;
    return `${warning}${rule.summary}\n${rule.guide_rule ? `Guide rule: ${rule.guide_rule}` : 'Not in the guide yet'}`;
  }

  // A rule's code as a badge: indigo for errors, amber for warnings.
  function codeChip(code, severity) {
    return el('span', {
      class: `lint-code${severity === 'warning' ? ' lint-code--warning' : ''}`,
      title: ruleTitle(code, severity),
      text: code,
    });
  }

  function renderRuleBar(r, t) {
    const entries = [...t.perRule.entries()].sort((a, b) => b[1].count - a[1].count || a[0].localeCompare(b[0]));
    const max = entries[0][1].count;
    return el('div', { class: 'lint-rules' },
      el('span', { class: 'editions-section-label', text: r.filter ? 'Showing one rule — click it again to show all' : 'Issues per rule — click one to filter' }),
      el('div', { class: 'lint-legend' },
        el('span', { class: 'lint-legend-item' }, el('span', { class: 'lint-legend-swatch' }), 'Error: must fix'),
        el('span', { class: 'lint-legend-item' }, el('span', { class: 'lint-legend-swatch lint-legend-swatch--warning' }), 'Warning: worth a look, not a blocker')),
      entries.map(([code, { rule, count, severity }]) => el('button', {
        type: 'button',
        class: `lint-rule-row${r.filter === code ? ' is-selected' : ''}${r.filter && r.filter !== code ? ' is-dimmed' : ''}${severity === 'warning' ? ' lint-rule-row--warning' : ''}`,
        title: ruleTitle(code, severity),
        onclick: () => { r.filter = r.filter === code ? null : code; renderReport(); },
      },
      codeChip(code, severity),
      el('span', { class: 'lint-rule-name', text: (rules[code] && (rules[code].title || rules[code].guide_rule)) || rule }),
      el('span', { class: 'lint-rule-bar' }, el('span', { style: `width:${Math.max(4, (count / max) * 100)}%` })),
      el('span', { class: 'lint-rule-count', text: count }))));
  }

  function findingsFor(r, report) {
    return r.filter ? report.findings.filter((f) => f.code === r.filter) : report.findings;
  }

  function renderTabs(r) {
    const rows = [];
    let cleanTabs = [];
    for (const tab of r.tabs) {
      const result = r.results.get(tab.id);
      if (!result || result.error) continue;
      const findings = findingsFor(r, result.report);
      if (findings.length) rows.push({ tab: result.report.tab, findings });
      else if (!result.report.count) cleanTabs.push(result.report.tab);
    }
    if (r.sort === 'issues') rows.sort((a, b) => b.findings.length - a.findings.length);

    const container = el('div', { class: 'lint-tabs' });
    if (r.kind === 'edition' && rows.length > 1) {
      container.append(el('div', { class: 'lint-tabs-toolbar' },
        el('span', { class: 'editions-section-label', text: `${plural(rows.length, 'tab')} with issues` }),
        el('span', { class: 'lint-sort' }, 'Sort: ',
          sortLink(r, 'issues', 'most issues'), ' · ', sortLink(r, 'book', 'songbook order')),
        el('button', { type: 'button', class: 'lint-small-btn', onclick: () => toggleAll(r, rows) },
          rows.every((row) => r.open.has(row.tab.id)) ? 'Collapse all' : 'Expand all')));
    }
    for (const { tab, findings } of rows) container.append(renderTab(r, tab, findings));
    if (r.kind === 'edition' && cleanTabs.length && !r.filter) {
      container.append(el('details', { class: 'lint-clean-list' },
        el('summary', {}, icon('check_circle'), `${plural(cleanTabs.length, 'tab')} with no issues`),
        el('ul', {}, cleanTabs.map((tab) => el('li', {},
          el('a', { href: tab.url, target: '_blank', rel: 'noopener noreferrer', text: tab.name }))))));
    }
    return container;
  }

  function sortLink(r, sort, label) {
    if (r.sort === sort) return el('strong', { text: label });
    return el('button', { type: 'button', class: 'lint-link-btn', text: label, onclick: () => { r.sort = sort; renderReport(); } });
  }

  function toggleAll(r, rows) {
    const openAll = !rows.every((row) => r.open.has(row.tab.id));
    rows.forEach((row) => (openAll ? r.open.add(row.tab.id) : r.open.delete(row.tab.id)));
    renderReport();
  }

  function renderTab(r, tab, findings) {
    const details = el('details', { class: 'lint-tab', open: r.open.has(tab.id) },
      el('summary', {},
        el('span', { class: 'lint-tab-name', text: tab.name }),
        el('span', {
          class: `lint-tab-count${findings.every((f) => f.severity === 'warning') ? ' lint-tab-count--warning' : ''}`,
          text: findings.length,
        })),
      el('ol', { class: 'lint-findings' }, findings.map(renderFinding)),
      el('a', { class: 'lint-open-link', href: tab.url, target: '_blank', rel: 'noopener noreferrer' },
        icon('open_in_new'), 'Open in Google Docs'));
    details.addEventListener('toggle', () => {
      if (details.open) r.open.add(tab.id); else r.open.delete(tab.id);
    });
    if (r.kind === 'tab') {
      // One tab: no need for a collapsible wrapper.
      details.open = true;
      details.classList.add('lint-tab--single');
    }
    return details;
  }

  function renderFinding(f) {
    return el('li', { class: `lint-finding${f.severity === 'warning' ? ' lint-finding--warning' : ''}` },
      el('span', { class: 'lint-line', text: f.line ? `line ${f.line}` : 'whole tab' }),
      el('div', { class: 'lint-finding-body' },
        el('div', { class: 'lint-message' },
          codeChip(f.code, f.severity),
          f.message),
        f.quote ? el('code', { class: 'lint-quote', text: f.quote }) : null));
  }

  function renderFailed(failed) {
    return el('details', { class: 'lint-failed', open: true },
      el('summary', {}, icon('warning'), `Couldn't lint ${plural(failed.length, 'tab')}`),
      el('ul', {}, failed.map(({ tab, error }) => el('li', {},
        el('a', { href: tab.url, target: '_blank', rel: 'noopener noreferrer', text: tab.name }),
        ` — ${error}`))));
  }

  // --- export, re-run, deep links -------------------------------------------

  function toMarkdown(r) {
    const t = tally(r);
    const out = [`## Lint: ${r.title}`, ''];
    out.push(r.kind === 'tab'
      ? `${plural(t.issues, 'issue')}.`
      : `${plural(t.issues, 'issue')} in ${t.dirty} of ${plural(t.linted, 'tab')}.`, '');
    for (const tab of r.tabs) {
      const result = r.results.get(tab.id);
      if (!result || result.error || !result.report.count) continue;
      const { report } = result;
      out.push(`### [${report.tab.name}](${report.tab.url})`, '');
      for (const f of report.findings) {
        const where = f.line ? `line ${f.line}` : 'whole tab';
        const level = f.severity === 'warning' ? ' (warning)' : '';
        out.push(`- ${where} · \`${f.code}\`${level} ${f.message}${f.quote ? ` — “${f.quote}”` : ''}`);
      }
      out.push('');
    }
    if (t.failed.length) {
      out.push("### Couldn't lint", '');
      t.failed.forEach(({ tab, error }) => out.push(`- ${tab.name}: ${error}`));
    }
    return out.join('\n');
  }

  // Show `text` on a button for a moment, then put its label back.
  function flash(button, text) {
    const label = button.lastChild;
    const original = label.textContent;
    label.textContent = text;
    setTimeout(() => { label.textContent = original; }, 2000);
  }

  async function copyMarkdown(button) {
    try {
      await navigator.clipboard.writeText(toMarkdown(current()));
      flash(button, 'Copied');
    } catch (_) {
      flash(button, 'Copy failed');
    }
  }

  // The page's URL re-runs this report (#lint/tab/<id>, #lint/edition/<id>).
  // Phones get the system share sheet; elsewhere the link is copied.
  async function shareLink(button) {
    const url = location.href;
    if (navigator.share && window.matchMedia('(pointer: coarse)').matches) {
      try {
        await navigator.share({ title: `Lint: ${current().title}`, url });
        return;
      } catch (err) {
        if (err.name === 'AbortError') return;
      }
    }
    try {
      await navigator.clipboard.writeText(url);
      flash(button, 'Link copied');
    } catch (_) {
      window.prompt('Copy this link:', url);
    }
  }

  // Re-runs the report on screen: the same tab, or the same songbook even if
  // the picker has changed since.
  function rerun() {
    const r = current();
    if (!r) return;
    if (r.kind === 'tab') lintOneTab(r.tabs[0]);
    else lintEdition(r.editionId);
  }

  function setHash(path) {
    history.replaceState(null, '', `#lint/${path}`);
  }

  function activateLintTab() {
    const tab = $('lint-tab');
    if (!tab.classList.contains('is-active')) tab.click();
  }

  function runFromHash() {
    const m = location.hash.match(/^#lint(?:\/(tab|edition)\/([^/]+))?$/);
    if (!m) return;
    activateLintTab();
    if (!m[1]) return;
    const id = decodeURIComponent(m[2]);
    if (m[1] === 'tab') {
      setScope('tab');
      $('lint-tab-input').value = `https://docs.google.com/document/d/${id}/edit`;
      lintOneTab({ id, name: 'Tab', url: `https://docs.google.com/document/d/${id}/edit` });
    } else {
      setScope('edition');
      const select = $('lint-edition-select');
      select.dataset.wanted = id;
      if ([...select.options].some((o) => o.value === id)) select.value = id;
      lintEdition(id);
    }
  }

  // --- wiring ---------------------------------------------------------------

  document.addEventListener('editions-loaded', (e) => fillEditions(e.detail || []));

  document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('input[name="lint_scope"]').forEach((radio) =>
      radio.addEventListener('change', () => setScope(radio.value)));
    $('lint-tab-form').addEventListener('submit', (e) => {
      e.preventDefault();
      lintFromInput($('lint-tab-input').value);
    });
    $('lint-edition-form').addEventListener('submit', (e) => {
      e.preventDefault();
      const id = $('lint-edition-select').value;
      if (id) lintEdition(id);
    });
    $('lint-progress').querySelector('.lint-cancel-btn').addEventListener('click', () => {
      const r = current();
      if (!r) return;
      r.controller.abort();
      finishRun(r);
    });
    $('lint-tab').addEventListener('click', () => {
      document.querySelector('.mdl-card').classList.add('mdl-card--wide');
      if (!location.hash.startsWith('#lint')) history.replaceState(null, '', '#lint');
      loadRules();
    });
    $('generator-tab').addEventListener('click', () => {
      document.querySelector('.mdl-card').classList.remove('mdl-card--wide');
      history.replaceState(null, '', location.pathname + location.search);
    });
  });

  // MDL wires up its tabs on load; deep links need that done first.
  window.addEventListener('load', runFromHash);
})();
