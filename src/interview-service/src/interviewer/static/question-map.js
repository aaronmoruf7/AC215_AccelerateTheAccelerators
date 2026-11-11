/* The focused question map is independent of interview state. Only an explicit
 * form submission calls the model; restores and pending refreshes are GETs. */
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const NS = 'http://www.w3.org/2000/svg';
  const state = { record: null, generation: 0, busy: false, poll: null, started: null, nodes: new Map(), edges: [], selection: null };
  const array = (value) => Array.isArray(value) ? value : [];
  const text = (value) => typeof value === 'string' ? value : value == null ? '' : String(value);
  const sample = {
    application: 'FICTIONAL TEST CASE — ShiftLedger helps small staffing agencies reconcile approved shifts, client invoices, and payroll records. Today, operations staff compare spreadsheets and chase missing approvals before each payroll run. Our service-assisted software imports those records, flags mismatches, and prepares an exception list for a manager to resolve.\n\nTwo agencies are paying for six-week pilots. One pays $600 per month and the other $900, including onboarding and weekly support. Both use the exception list, but neither has reached a renewal decision. We have not agreed on a standard package or long-term price. The second onboarding took fewer calendar days than the first, but a founder spent more hours preparing its data. We do not yet know whether delivery is becoming repeatable.\n\nOne customer reports that reconciliation feels faster. During the pilot, it also assigned a more experienced operations manager and changed its approval deadline, so we cannot isolate the software’s contribution. We have not measured total customer or founder time consistently. Our next step is to track effort across comparable payroll cycles, identify which exceptions repeat, and learn whether customers will renew without intensive founder support.',
    team_context: 'Fictional team: one founder previously managed staffing-agency operations; the other builds data integrations. Both still handle onboarding and weekly support. No independent performance verification is claimed.',
  };

  function el(tag, className, content) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (content !== undefined) node.textContent = text(content);
    return node;
  }
  function svg(tag, attrs = {}, content) {
    const node = document.createElementNS(NS, tag);
    Object.entries(attrs).forEach(([name, value]) => node.setAttribute(name, String(value)));
    if (content !== undefined) node.textContent = text(content);
    return node;
  }
  function error(message) { $('map-error').textContent = message; $('map-error').hidden = !message; }
  function setBusy(busy) {
    state.busy = busy;
    ['map-generate', 'map-sample', 'map-application', 'map-team-context', 'map-profile-name'].forEach((id) => { $(id).disabled = busy; });
    $('map-form').setAttribute('aria-busy', String(busy));
    $('map-generate').textContent = busy ? 'Working…' : 'Generate questions & graph ↗';
  }
  async function api(path, body) {
    const response = await fetch(`/api${path}`, {
      method: body === undefined ? 'GET' : 'POST',
      headers: body === undefined ? { Accept: 'application/json' } : { Accept: 'application/json', 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    let result;
    try { result = await response.json(); }
    catch { throw new Error(`The server returned an unreadable response (${response.status}).`); }
    if (!response.ok) {
      const detail = result.detail || result.error || `Request failed (${response.status}).`;
      throw new Error(typeof detail === 'string' ? detail : JSON.stringify(detail));
    }
    return result;
  }
  function progress(kind) {
    $('map-progress').hidden = !kind;
    if (!kind) { state.started = null; return; }
    $('map-progress-title').textContent = kind === 'generate' ? 'Reading your proposal' : kind === 'pending' ? 'Checking the saved request' : 'Loading saved information';
    $('map-progress-text').textContent = kind === 'generate'
      ? 'One Gemini request is running. It may take 1–2 minutes or longer; this is not a guaranteed completion time. No automatic retries are made.'
      : kind === 'pending' ? 'This saved request has not completed. This page cannot tell whether the original request is still running. We are checking saved status without making another model call.'
        : 'Reading existing information. This does not make a model call or change the interview.';
    updateElapsed();
  }
  function updateElapsed() {
    const elapsed = state.started ? Math.max(0, Math.floor((Date.now() - state.started) / 1000)) : 0;
    $('map-elapsed').textContent = state.started ? `${Math.floor(elapsed / 60)}m ${String(elapsed % 60).padStart(2, '0')}s elapsed in this page` : '';
  }
  function rememberId(id) {
    const url = new URL(location.href); url.searchParams.set('map', id); url.searchParams.delete('from_session');
    history.replaceState({}, '', url);
  }
  function fillInput(input) {
    if (!input) return;
    $('map-application').value = text(input.application);
    $('map-team-context').value = text(input.team_context);
    $('map-profile-name').value = text(input.profile_name);
  }
  function scheduleRead() {
    clearTimeout(state.poll);
    if (state.record?.status !== 'pending') return;
    const generation = state.generation; const id = state.record.id;
    state.poll = setTimeout(async () => {
      try {
        const record = await api(`/question-maps/${encodeURIComponent(id)}`);
        if (generation !== state.generation || state.record?.id !== id) return;
        accept(record);
      } catch (failure) {
        if (generation !== state.generation || state.record?.id !== id) return;
        error(`Unable to refresh this saved request: ${failure.message} No model retry was made.`);
        scheduleRead();
      }
    }, 2500);
  }
  function accept(record) {
    if (!record?.id) throw new Error('The server did not return a saved map ID.');
    state.record = record; rememberId(record.id); error('');
    $('map-results').hidden = record.status !== 'ready' || !record.result;
    if (record.status === 'pending') { progress('pending'); scheduleRead(); return; }
    clearTimeout(state.poll); progress(null);
    if (record.status === 'error') {
      error(`The saved question-map request could not complete. ${text(record.error || 'No detailed error was recorded.')} No automatic retry was made.`);
      return;
    }
    if (!record.result) throw new Error('The saved map has no question result.');
    render(record);
  }
  function render(record) {
    const result = record.result;
    $('map-result-title').textContent = result.title || 'A question map for your proposal';
    $('map-result-summary').textContent = result.summary || '';
    $('map-result-meta').textContent = [record.id, record.model && `Model: ${record.model}`, record.created_at && `Saved ${new Date(record.created_at).toLocaleString()}`, 'Proposal-based draft · unverified founder reports'].filter(Boolean).join(' · ');
    const questions = array(result.questions);
    $('map-question-count').textContent = `${questions.length} QUESTIONS`;
    $('map-questions').replaceChildren();
    questions.forEach((question) => {
      const card = el('article', 'question-card'); card.dataset.questionId = question.id;
      card.append(el('span', 'eyebrow', question.id), el('h4', '', question.text), el('p', '', question.rationale));
      card.append(el('p', 'map-question-links', [`Hypotheses: ${array(question.hypothesis_ids).join(', ') || 'none linked'}`, `Evidence: ${array(question.evidence_ids).join(', ') || 'none linked'}`].join(' · ')));
      const focus = el('button', 'text-button', 'Inspect connections ↗'); focus.type = 'button';
      focus.addEventListener('click', () => {
        selectNode(question.id);
        $('map-graph-section').scrollIntoView({ block: 'start', behavior: 'auto' });
      });
      card.append(focus); $('map-questions').append(card);
    });
    renderGraph(result);
  }
  function wrap(content, max = 35, lines = 4) {
    const words = text(content).replace(/\s+/g, ' ').trim().split(' '); const result = []; let line = '';
    words.forEach((word) => {
      if (line && line.length + word.length + 1 > max) { result.push(line); line = ''; }
      while (word.length > max) { if (line) { result.push(line); line = ''; } result.push(word.slice(0, max)); word = word.slice(max); }
      line += `${line ? ' ' : ''}${word}`;
    });
    if (line) result.push(line);
    if (result.length > lines) return [...result.slice(0, lines - 1), `${result[lines - 1].slice(0, max - 1)}…`];
    return result;
  }
  function selectable(node, label, action) {
    node.setAttribute('role', 'button'); node.setAttribute('tabindex', '0'); node.setAttribute('aria-label', label);
    node.addEventListener('click', action);
    node.addEventListener('keydown', (event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); action(); } });
  }
  function renderGraph(result) {
    state.nodes.clear(); state.edges = []; state.selection = null;
    const columns = [
      { kind: 'evidence', label: 'REPORTED EVIDENCE', values: array(result.evidence) },
      { kind: 'hypothesis', label: 'PROVISIONAL HYPOTHESES', values: array(result.hypotheses) },
      { kind: 'question', label: 'QUESTIONS TO EXPLORE', values: array(result.questions) },
    ];
    columns.forEach((column, columnIndex) => column.values.forEach((record, index) => {
      if (!record?.id || state.nodes.has(record.id)) return;
      state.nodes.set(record.id, { id: record.id, kind: column.kind, record, label: record.quote || record.statement || record.text || record.id, x: 24 + columnIndex * 366, y: 58 + index * 154 });
    }));
    function edge(source, target, relation) {
      if (!state.nodes.has(source) || !state.nodes.has(target)) return;
      state.edges.push({ id: `link-${state.edges.length + 1}`, source, target, relation });
    }
    array(result.hypotheses).forEach((hypothesis) => array(hypothesis.evidence_ids).forEach((id) => edge(id, hypothesis.id, 'informs')));
    array(result.questions).forEach((question) => {
      array(question.hypothesis_ids).forEach((id) => edge(id, question.id, 'investigates'));
      array(question.evidence_ids).forEach((id) => edge(id, question.id, 'question context'));
    });
    const graph = $('map-graph'); graph.replaceChildren();
    const height = Math.max(380, 70 + Math.max(...columns.map((column) => column.values.length)) * 154);
    graph.setAttribute('viewBox', `0 0 1080 ${height}`); graph.setAttribute('height', String(height));
    columns.forEach((column, index) => graph.append(svg('text', { x: 24 + index * 366, y: 30, class: 'map-column-label' }, column.label)));
    state.edges.forEach((edge) => {
      const source = state.nodes.get(edge.source), target = state.nodes.get(edge.target);
      const x1 = source.x + 290, y1 = source.y + 64, x2 = target.x, y2 = target.y + 64;
      const bend = Math.max(42, (x2 - x1) / 2);
      const path = `M${x1} ${y1} C${x1 + bend} ${y1},${x2 - bend} ${y2},${x2} ${y2}`;
      const group = svg('g', { class: 'map-edge', 'data-edge-id': edge.id, 'data-relation': edge.relation });
      selectable(group, `${edge.source} → ${edge.target}: ${edge.relation}`, () => selectEdge(edge.id));
      group.append(svg('path', { d: path, class: 'map-edge-hit' }), svg('path', { d: path, class: 'map-edge-line' }));
      if (edge.relation !== 'question context') group.append(svg('text', { x: (x1 + x2) / 2, y: (y1 + y2) / 2 - 7, 'text-anchor': 'middle', class: 'map-edge-label' }, edge.relation));
      graph.append(group);
    });
    state.nodes.forEach((node) => {
      const group = svg('g', { class: 'map-node', 'data-node-id': node.id, 'data-kind': node.kind, transform: `translate(${node.x},${node.y})` });
      selectable(group, `${node.id}, ${node.kind}: ${node.label}`, () => selectNode(node.id));
      group.append(svg('rect', { width: 290, height: 128, rx: 8 }), svg('text', { x: 15, y: 23, class: 'map-node-id' }, `${node.id} · ${node.kind === 'evidence' ? 'REPORTED' : node.kind === 'hypothesis' ? 'PROVISIONAL' : 'PROPOSED QUESTION'}`));
      const label = svg('text', { x: 15, y: 46 });
      wrap(node.label).forEach((line, index) => label.append(svg('tspan', { x: 15, dy: index ? 18 : 0 }, line)));
      group.append(label); graph.append(group);
    });
    const firstQuestion = array(result.questions)[0]?.id;
    if (firstQuestion) selectNode(firstQuestion);
    else $('map-inspector').replaceChildren(el('p', '', 'No question nodes were recorded.'));
  }
  function highlight(kind, id) {
    state.selection = { kind, id };
    const selectedEdge = kind === 'edge' ? state.edges.find((edge) => edge.id === id) : null;
    const linkedEdges = kind === 'node' ? state.edges.filter((edge) => edge.source === id || edge.target === id) : [selectedEdge].filter(Boolean);
    const linkedNodes = new Set([...(kind === 'node' ? [id] : []), ...linkedEdges.flatMap((edge) => [edge.source, edge.target])]);
    $('map-graph').querySelectorAll('[data-node-id]').forEach((node) => {
      const selected = kind === 'node' && node.dataset.nodeId === id;
      node.classList.toggle('selected', selected); node.classList.toggle('dimmed', !linkedNodes.has(node.dataset.nodeId)); node.setAttribute('aria-pressed', String(selected));
    });
    $('map-graph').querySelectorAll('[data-edge-id]').forEach((node) => {
      node.classList.toggle('selected', linkedEdges.some((edge) => edge.id === node.dataset.edgeId));
      node.classList.toggle('dimmed', !linkedEdges.some((edge) => edge.id === node.dataset.edgeId));
      node.setAttribute('aria-pressed', String(kind === 'edge' && node.dataset.edgeId === id));
    });
  }
  function detail(label, value) {
    if (!value) return;
    $('map-inspector').append(el('h5', '', label), el('p', '', value));
  }
  function related(ids) {
    const row = el('div', 'map-related');
    [...new Set(ids)].filter((id) => state.nodes.has(id)).forEach((id) => {
      const button = el('button', '', id); button.type = 'button'; button.setAttribute('aria-label', `Inspect ${id}`);
      button.addEventListener('click', () => selectNode(id)); row.append(button);
    });
    if (row.children.length) $('map-inspector').append(row);
  }
  function selectNode(id) {
    const node = state.nodes.get(id); if (!node) return;
    highlight('node', id);
    const inspector = $('map-inspector'); inspector.replaceChildren(el('span', 'eyebrow', node.kind === 'evidence' ? 'UNVERIFIED FOUNDER REPORT' : node.kind === 'hypothesis' ? 'PROVISIONAL HYPOTHESIS' : 'PROPOSED QUESTION'), el('h4', '', id));
    if (node.kind === 'evidence') {
      inspector.append(el('blockquote', '', node.record.quote));
      detail('Original source', node.record.source === 'team_context' ? 'Founder / team context' : 'Venture proposal');
      detail('Attribution', 'An exact quote supplied by the applicant. It has not been independently verified.');
    } else if (node.kind === 'hypothesis') {
      detail('Provisional interpretation', node.record.statement); detail('What remains uncertain', node.record.uncertainty || 'No uncertainty explanation was recorded.');
    } else { detail('Question', node.record.text); detail('Why ask', node.record.rationale); }
    const links = state.edges.filter((edge) => edge.source === id || edge.target === id);
    if (links.length) { inspector.append(el('h5', '', 'Connected records')); related(links.map((edge) => edge.source === id ? edge.target : edge.source)); }
    inspector.scrollTop = 0;
  }
  function selectEdge(id) {
    const edge = state.edges.find((item) => item.id === id); if (!edge) return;
    highlight('edge', id);
    $('map-inspector').replaceChildren(el('span', 'eyebrow', 'MODEL-PROPOSED CONNECTION'), el('h4', '', `${edge.source} → ${edge.target}`));
    detail('Relationship', edge.relation);
    detail('How to read this', edge.relation === 'investigates' ? 'This question explores the linked provisional hypothesis.' : 'The model linked this founder report as context. The link does not establish that a hypothesis is true.');
    const source = state.nodes.get(edge.source);
    if (source.kind === 'evidence') $('map-inspector').append(el('h5', '', 'Exact source quote'), el('blockquote', '', source.record.quote));
    related([edge.source, edge.target]); $('map-inspector').scrollTop = 0;
  }
  function fitGraph(fit) {
    $('map-graph-scroll').classList.toggle('fit', fit);
    $('map-fit').setAttribute('aria-pressed', String(fit));
    $('map-fit').textContent = fit ? 'Show actual size' : 'Fit all columns';
  }
  function download(content, type, name) {
    const url = URL.createObjectURL(new Blob([content], { type }));
    const link = el('a'); link.href = url; link.download = name; document.body.append(link); link.click(); link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  function downloadGraph() {
    if (!state.record?.result) return;
    const source = $('map-graph'); const height = Number(source.getAttribute('height'));
    const output = svg('svg', { xmlns: NS, width: 1080, height: height + 118, viewBox: `0 0 1080 ${height + 118}`, role: 'img' });
    output.append(svg('title', {}, `${state.record.result.title} — proposal-based question map`));
    output.append(svg('style', {}, `text{font-family:Arial,Helvetica,sans-serif;fill:#232b29}.map-column-label{font-size:12px;font-weight:600;fill:#727975;letter-spacing:.8px}.map-node rect{fill:#fffefa;stroke:#b9c6af;stroke-width:1.4}.map-node[data-kind="evidence"] rect{fill:#f5eee3;stroke:#d2b79b}.map-node[data-kind="question"] rect{fill:#e9eee3;stroke:#a9bda3}.map-node text{font-size:13px}.map-node .map-node-id{font-size:10px;font-weight:600;fill:#727975;letter-spacing:.4px}.map-edge-line{fill:none;stroke:#acb6a5;stroke-width:1.4}.map-edge[data-relation="question context"] .map-edge-line{stroke-dasharray:4 4}.map-edge-hit{fill:none;stroke:none}.map-edge-label{font-size:10px;fill:#5c675d;stroke:#f6f6ef;stroke-width:4;paint-order:stroke}`));
    output.append(svg('rect', { width: 1080, height: height + 118, fill: '#f6f6ef' }));
    wrap(state.record.result.title || 'Venture question map', 84, 2).forEach((line, index) => output.append(svg('text', { x: 24, y: 30 + index * 26, 'font-size': 21, 'font-weight': 600 }, line)));
    output.append(svg('text', { x: 24, y: 77, 'font-size': 12 }, `Model: ${state.record.model || 'not recorded'} · proposal-based draft`));
    output.append(svg('text', { x: 24, y: 97, 'font-size': 12 }, 'Unverified founder reports · hypotheses provisional · no independent review'));
    const graph = svg('g', { transform: 'translate(0,118)' });
    [...source.children].forEach((child) => graph.append(child.cloneNode(true)));
    graph.querySelectorAll('.selected,.dimmed').forEach((node) => node.classList.remove('selected', 'dimmed'));
    graph.querySelectorAll('[tabindex]').forEach((node) => { node.removeAttribute('tabindex'); node.removeAttribute('aria-pressed'); });
    graph.querySelectorAll('[data-node-id]').forEach((node) => {
      const record = state.nodes.get(node.dataset.nodeId);
      node.prepend(svg('title', {}, `${record.id}: ${record.label}${record.record.uncertainty ? ` — Uncertainty: ${record.record.uncertainty}` : ''}`));
    });
    output.append(graph);
    download(new XMLSerializer().serializeToString(output), 'image/svg+xml', `aperture-question-map-${state.record.id}.svg`);
  }

  $('map-sample').addEventListener('click', () => {
    fillInput({ ...sample, profile_name: 'Early-stage accelerator discussion' });
    $('map-input-status').textContent = 'Fictional ShiftLedger brief loaded. No request has been sent.'; $('map-application').focus();
  });
  $('map-form').addEventListener('submit', async (event) => {
    event.preventDefault(); if (state.busy || !$('map-form').reportValidity()) return;
    const application = $('map-application').value.trim();
    if (application.length < 30) { error('Please provide at least 30 characters about the venture.'); return; }
    const payload = { application, team_context: $('map-team-context').value.trim() };
    if ($('map-profile-name').value.trim()) payload.profile_name = $('map-profile-name').value.trim();
    const generation = ++state.generation; clearTimeout(state.poll); state.record = null; state.started = Date.now();
    const url = new URL(location.href); url.searchParams.delete('map'); history.replaceState({}, '', url);
    error(''); $('map-results').hidden = true; setBusy(true); progress('generate');
    try {
      const record = await api('/question-maps', payload);
      if (generation === state.generation) accept(record);
    } catch (failure) {
      if (generation === state.generation) {
        progress(null); error(`The request did not return a completed map. ${failure.message} The server may still have saved a result. No automatic retry was made.`);
      }
    } finally { if (generation === state.generation) setBusy(false); }
  });
  $('map-download').addEventListener('click', () => {
    if (!state.record) return;
    download(JSON.stringify(state.record, null, 2), 'application/json', `aperture-question-map-${state.record.id}.json`);
  });
  $('map-download-svg').addEventListener('click', downloadGraph);
  $('map-fit').addEventListener('click', () => fitGraph(!$('map-graph-scroll').classList.contains('fit')));
  const desktop = window.matchMedia('(min-width: 901px)');
  fitGraph(desktop.matches); desktop.addEventListener('change', (event) => fitGraph(event.matches));
  setInterval(updateElapsed, 1000);
  async function initialize() {
    const params = new URL(location.href).searchParams; const id = params.get('map'); const sessionId = params.get('from_session');
    if (!id && !sessionId) return;
    const generation = ++state.generation; setBusy(true); progress('load');
    try {
      if (id) {
        const record = await api(`/question-maps/${encodeURIComponent(id)}`);
        if (generation !== state.generation) return;
        fillInput(record.input); accept(record);
      } else {
        const result = await api(`/sessions/${encodeURIComponent(sessionId)}`);
        if (generation !== state.generation) return;
        const session = result.session || result;
        fillInput({ application: session.application, team_context: session.team_context, profile_name: session.profile_snapshot?.name });
        $('map-input-status').textContent = 'Original proposal copied from the saved interview. The interview is unchanged. Generate only when you are ready.';
        progress(null);
      }
    } catch (failure) { if (generation === state.generation) { progress(null); error(`Unable to load saved information: ${failure.message}`); } }
    finally { if (generation === state.generation) setBusy(false); }
  }
  initialize();
})();
