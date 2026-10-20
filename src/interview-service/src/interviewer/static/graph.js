/* Read-only, dependency-free graph explorer. Layout is a view of saved typed
 * records, never a model inference or an alternate source of interview state. */
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const svgNS = 'http://www.w3.org/2000/svg';
  const graph = { session: null, data: null, evolution: null, cache: new Map(), revision: '', target: '', focusNotice: '', request: 0, controller: null, selected: null, zoom: 1, layout: null, trigger: null, scroll: null, nodes: new Map(), nodeElements: new Map(), edgeElements: new Map(), slots: new Map(), follow: true, followTimer: null, loading: false, centerNext: true };
  const array = (value) => Array.isArray(value) ? value : [];
  const human = (value) => String(value ?? '').replaceAll('_', ' ');
  const text = (value) => value === undefined || value === null ? 'Not recorded' : typeof value === 'object' ? JSON.stringify(value, null, 2) : String(value);
  function el(tag, className, value) { const node = document.createElement(tag); if (className) node.className = className; if (value !== undefined) node.textContent = text(value); return node; }
  function svg(tag, attributes, value) { const node = document.createElementNS(svgNS, tag); Object.entries(attributes || {}).forEach(([key, val]) => node.setAttribute(key, String(val))); if (value !== undefined) node.textContent = String(value); return node; }
  function clean(node) { node.replaceChildren(); return node; }
  function field(node, label, value) {
    if (value === undefined || value === null || value === '' || (Array.isArray(value) && !value.length)) return;
    node.append(el('p', 'detail-label', label));
    if (Array.isArray(value)) { const list = el('ul', 'graph-inspector-list'); value.forEach((item) => list.append(el('li', '', text(item)))); node.append(list); }
    else node.append(el('p', 'detail-copy', text(value)));
  }
  function badge(value, extra = '') { return el('span', `tag ${extra}`, human(value)); }
  function details(label, value) { const node = el('details', 'graph-record-details'); node.append(el('summary', '', label), el('pre', '', JSON.stringify(value, null, 2))); return node; }
  function safeLink(url) {
    if (typeof url !== 'string') return null;
    try { const parsed = new URL(url); if (!['http:', 'https:'].includes(parsed.protocol)) return null; const node = el('a', '', 'Open original source ↗'); node.href = parsed.href; node.target = '_blank'; node.rel = 'noopener noreferrer'; return node; } catch { return null; }
  }
  const kindLabels = { claim: 'Reported claim', condition: 'Condition', hypothesis: 'Hypothesis', target: 'Inquiry target', information_requirement: 'Information requirement', criterion: 'Program criterion', context: 'Source context', source: 'Source passage', question: 'Interview question' };
  const kindLabel = (kind) => kindLabels[kind] || human(kind);
  const isContext = (node) => node && (node.group === 'context' || ['context', 'source'].includes(node.kind));
  function scheduleFollow() {
    clearTimeout(graph.followTimer); graph.followTimer = null;
    if (graph.follow && graph.revision === '' && graph.session && $('graph-dialog').open && !document.hidden) graph.followTimer = setTimeout(() => load(true, true), 2000);
  }
  function setFollowing(value) {
    graph.follow = value; window.ApertureEvolution?.setFollowing(value);
    clearTimeout(graph.followTimer); graph.followTimer = null;
    if (value) { graph.revision = ''; if ($('graph-dialog').open) load(true); }
    else {
      if (graph.loading && graph.revision === '') { graph.request += 1; graph.controller?.abort(); graph.loading = false; $('graph-loading').hidden = true; $('graph-canvas').setAttribute('aria-busy', 'false'); $('download-graph-button').disabled = !graph.data; $('download-evolution-button').disabled = !graph.evolution; }
      if (graph.revision === '' && graph.data) { graph.revision = String(graph.data.as_of_revision); renderFilters(); }
      updateStatus();
    }
  }
  function updateStatus() {
    const data = graph.data; const session = graph.session;
    if (!data || !session) { $('graph-snapshot-status').textContent = 'Select a saved state to inspect.'; return; }
    const latest = Math.max(data.current_revision || 0, session.revision || 0);
    const processing = ['preparing', 'processing'].includes(data.status);
    const newer = latest > data.as_of_revision;
    $('graph-snapshot-status').textContent = `Saved revision ${data.as_of_revision} · ${human(data.status)} · ${data.mode === 'demo' ? 'scripted demo' : 'live interview'} · ${array(data.nodes).length} records and ${array(data.edges).length} relationships.${processing ? ' This saved stage is processing; it does not predict the next accepted strategy.' : newer ? ` The session is now at revision ${latest}; this historical snapshot stays unchanged.` : ' This is the latest saved state.'}`;
    if (graph.focusNotice) $('graph-snapshot-status').append(document.createTextNode(` ${graph.focusNotice}`));
    $('graph-dialog').dataset.revision = String(data.as_of_revision); $('graph-dialog').dataset.sessionId = data.session_id;
    $('graph-dialog').dataset.asOfRevision = String(data.as_of_revision); $('graph-dialog').dataset.currentRevision = String(latest);
    $('graph-dialog').dataset.following = String(graph.follow); $('graph-dialog').dataset.status = data.status;
  }
  function setSession(session) {
    if (graph.session?.session_id !== session?.session_id) {
      graph.request += 1; graph.controller?.abort(); graph.data = null; graph.evolution = null; graph.cache.clear(); graph.revision = ''; graph.target = ''; graph.focusNotice = ''; graph.selected = null; graph.slots.clear(); graph.follow = true; graph.centerNext = true; graph.zoom = 1;
      clearTimeout(graph.followTimer); graph.followTimer = null; window.ApertureEvolution?.reset();
      graph.trigger = null; graph.scroll = null;
      if ($('graph-dialog').open) $('graph-dialog').close();
    }
    graph.session = session; $('reviewer-graph-button').disabled = !session; $('open-graph-button').disabled = !session;
    if ($('graph-dialog').open) updateStatus();
  }
  async function open(trigger) {
    if (!graph.session) return;
    graph.trigger = trigger || document.activeElement;
    graph.scroll = { left: window.scrollX, top: window.scrollY, conversation: $('conversation').scrollTop };
    if (!$('graph-dialog').open) $('graph-dialog').showModal();
    await load();
  }
  async function load(refresh = false, quiet = false) {
    if (!graph.session) return;
    clearTimeout(graph.followTimer); graph.followTimer = null;
    const sid = graph.session.session_id; const revision = graph.revision; const target = graph.target;
    const key = JSON.stringify([sid, revision || `latest:${graph.session.revision}`, target]);
    const request = ++graph.request; graph.controller?.abort(); graph.controller = new AbortController();
    const controller = graph.controller;
    graph.loading = true; $('graph-loading').hidden = quiet; $('graph-error').hidden = true; $('graph-canvas').setAttribute('aria-busy', 'true');
    if (!quiet) $('graph-snapshot-status').textContent = `Loading ${revision === '' ? 'the latest saved state' : `saved revision ${revision}`}${graph.data ? `. The previous graph remains visible at revision ${graph.data.as_of_revision}.` : '.'}`;
    $('download-graph-button').disabled = true; $('download-evolution-button').disabled = true;
    try {
      // Exact historical revisions are immutable. "Latest" must be read again
      // to discover saves from another tab, even if this tab's state is older.
      let result = !refresh && revision !== '' ? graph.cache.get(key) : null;
      if (!result) {
        const params = new URLSearchParams(); if (revision !== '') params.set('revision', revision); if (target) params.set('target_id', target);
        const timeout = setTimeout(() => controller.abort(), 30000);
        try {
          const response = await fetch(`/api/sessions/${encodeURIComponent(sid)}/evolution${params.size ? `?${params}` : ''}`, { headers: { Accept: 'application/json' }, signal: controller.signal });
          result = await response.json(); if (!response.ok) throw new Error(text(result.detail || result.error || `Request failed (${response.status}).`));
        } finally { clearTimeout(timeout); }
      }
      if (request !== graph.request || graph.session?.session_id !== sid || !$('graph-dialog').open) return;
      if (result.session_id !== sid) throw new Error('The graph response belongs to a different session.');
      if (revision !== '' && Number(result.as_of_revision) !== Number(revision)) throw new Error('The server did not return the exact requested saved revision.');
      if (!result.graph || result.graph.session_id !== sid || Number(result.graph.as_of_revision) !== Number(result.as_of_revision)) throw new Error('The graph and evolution snapshots do not match.');
      const sameSnapshot = graph.data?.as_of_revision === result.as_of_revision && graph.data?.target_id === result.graph.target_id && graph.target === target;
      if (revision !== '') graph.cache.set(key, result);
      // Cached historical graph records remain immutable; timeline navigation
      // may still include newer revisions discovered by a previous live read.
      if ((graph.evolution?.current_revision || 0) > (result.current_revision || 0)) result = { ...result, current_revision: graph.evolution.current_revision, timeline: graph.evolution.timeline, graph: { ...result.graph, current_revision: graph.evolution.current_revision, revisions: graph.evolution.graph.revisions } };
      graph.evolution = result; graph.data = result.graph;
      if (!quiet || !sameSnapshot) render(); else updateStatus();
    } catch (error) {
      if (request !== graph.request || graph.session?.session_id !== sid || !$('graph-dialog').open) return;
      $('graph-error').textContent = error.name === 'AbortError' ? 'The saved graph did not load in time. Select Refresh to try again.' : `Unable to load this saved graph: ${error.message}`;
      $('graph-error').hidden = false;
      window.ApertureEvolution?.pause();
      updateStatus();
    } finally {
      if (request === graph.request) { graph.loading = false; $('graph-loading').hidden = true; $('graph-canvas').setAttribute('aria-busy', 'false'); $('download-graph-button').disabled = !graph.data; $('download-evolution-button').disabled = !graph.evolution; scheduleFollow(); }
    }
  }
  function renderFilters() {
    const revisionSelect = clean($('graph-revision-select')); const latest = el('option', '', 'Latest saved state'); latest.value = ''; revisionSelect.append(latest);
    array(graph.data.revisions).forEach((revision) => { const option = el('option', '', revision.label || `Revision ${revision.revision} · ${human(revision.status)}`); option.value = String(revision.revision); revisionSelect.append(option); });
    revisionSelect.value = graph.revision;
    const targetSelect = clean($('graph-target-select')); const all = el('option', '', 'Full graph'); all.value = ''; targetSelect.append(all);
    array(graph.data.targets).forEach((target) => { const option = el('option', '', target.question || target.target_id); option.value = target.target_id; targetSelect.append(option); });
    if (graph.target && !array(graph.data.targets).some((target) => target.target_id === graph.target)) { const absent = el('option', '', 'Selected target is not present in this revision'); absent.value = graph.target; targetSelect.append(absent); }
    targetSelect.value = graph.target;
  }
  function computeLayout(nodes) {
    const width = 232, height = 114, gapX = 84, gapY = 36, margin = 36;
    const titles = ['Reported evidence', 'Conditions', 'Hypotheses', 'Investigation', 'Information needed', 'Questions & other records', 'Retrieved passages', 'Context & inferences', 'Program criteria'];
    const laneFor = (node) => isContext(node) ? node.kind === 'source' ? 6 : node.kind === 'criterion' ? 8 : 7 : ({ claim: 0, condition: 1, hypothesis: 2, target: 3, information_requirement: 4 })[node.kind] ?? 5;
    // A persistent slot belongs to an entity, not its array index. Adding a
    // claim or switching revisions never rearranges existing graph records.
    nodes.forEach((node) => {
      if (!graph.slots.has(node.id)) { const lane = laneFor(node); const used = [...graph.slots.values()].filter((slot) => slot.lane === lane).map((slot) => slot.row); graph.slots.set(node.id, { lane, row: used.length ? Math.max(...used) + 1 : 0 }); }
    });
    const positions = new Map(); const presentLanes = new Set(); let maxRow = 0, maxLane = 0;
    nodes.forEach((node) => { const slot = graph.slots.get(node.id); maxRow = Math.max(maxRow, slot.row); maxLane = Math.max(maxLane, slot.lane); presentLanes.add(slot.lane); positions.set(node.id, { x: margin + slot.lane * (width + gapX), y: 84 + slot.row * (height + gapY), width, height }); });
    const headings = [...presentLanes].sort((a, b) => a - b).map((lane) => ({ x: margin + lane * (width + gapX), y: 64, title: titles[lane] }));
    return { width: Math.max(700, margin * 2 + (maxLane + 1) * (width + gapX) - gapX), height: 120 + (maxRow + 1) * (height + gapY), positions, headings, contextX: nodes.some(isContext) ? margin + 6 * (width + gapX) - 16 : null };
  }
  function wrapLabel(value, maxChars = 29, maxLines = 3) {
    const words = String(value || '').replace(/\s+/g, ' ').trim().split(' '); const lines = []; let line = '';
    words.forEach((word) => { if (line && `${line} ${word}`.length > maxChars) { lines.push(line); line = word; } else line = line ? `${line} ${word}` : word; }); if (line) lines.push(line);
    const shown = lines.slice(0, maxLines).map((part) => part.length > maxChars + 3 ? `${part.slice(0, maxChars)}…` : part);
    if (lines.length > maxLines) shown[maxLines - 1] = `${shown[maxLines - 1].slice(0, maxChars - 1)}…`;
    return shown.length ? shown : ['Untitled record'];
  }
  function render() {
    const oldCanvas = $('graph-canvas'); const position = { left: oldCanvas.scrollLeft, top: oldCanvas.scrollTop };
    const dialogScroll = $('graph-dialog').scrollTop; const inspectorScroll = $('graph-inspector').scrollTop;
    const focused = document.activeElement; const focusedId = focused?.dataset?.nodeId || focused?.dataset?.edgeId;
    const focusedKind = focused?.dataset?.nodeId ? 'node' : 'edge';
    const expandedInspector = [...$('graph-inspector').querySelectorAll('details[open]')].map((item) => item.querySelector('summary')?.textContent);
    window.ApertureEvolution?.render(graph.evolution);
    renderFilters(); updateStatus(); renderRag(); renderLimits();
    const canvas = clean($('graph-canvas')); graph.nodes = new Map(array(graph.data.nodes).map((node) => [node.id, node])); graph.nodeElements.clear(); graph.edgeElements.clear();
    if (!graph.nodes.size) {
      const empty = el('div', 'graph-empty'); empty.append(el('span', 'empty-glyph', '◎'), el('h3', '', 'No graph records in this selection'), el('p', '', 'Choose another saved revision or Full graph. Records appear as preparation and interview steps are saved.')); canvas.append(empty);
      clean($('graph-inspector')).append(el('p', 'empty-copy', 'There is no selected record.')); graph.layout = null; return;
    }
    graph.layout = computeLayout([...graph.nodes.values()]);
    const layout = graph.layout; const root = svg('svg', { viewBox: `0 0 ${layout.width} ${layout.height}`, role: 'group', 'aria-label': 'Typed evidence graph', 'data-graph-svg': 'true' });
    const defs = svg('defs'); const marker = svg('marker', { id: 'graph-arrow', viewBox: '0 0 10 10', refX: 9, refY: 5, markerWidth: 6, markerHeight: 6, orient: 'auto-start-reverse' }); marker.append(svg('path', { d: 'M 0 0 L 10 5 L 0 10 z', fill: '#8b978c' })); defs.append(marker); root.append(defs);
    root.append(svg('rect', { width: layout.width, height: layout.height, fill: '#fafbf6' }));
    root.append(svg('text', { x: 36, y: 27, class: 'graph-band-label' }, 'VENTURE · ATTRIBUTED EVIDENCE AND INVESTIGATION'));
    if (layout.contextX !== null) {
      root.append(svg('rect', { x: layout.contextX, y: 10, width: layout.width - layout.contextX - 12, height: layout.height - 22, rx: 10, class: 'graph-context-band' }));
      root.append(svg('text', { x: layout.contextX + 16, y: 27, class: 'graph-band-label context-band-label' }, 'PROGRAM AND SOURCE CONTEXT · NOT COMPANY EVIDENCE'));
    }
    layout.headings.forEach((heading) => root.append(svg('text', { x: heading.x, y: heading.y, class: 'graph-lane-label' }, heading.title)));
    const edgesLayer = svg('g', { class: 'graph-edges' }); root.append(edgesLayer);
    array(graph.data.edges).forEach((edge, index) => {
      const from = layout.positions.get(edge.source), to = layout.positions.get(edge.target); if (!from || !to) return;
      const direction = to.x >= from.x ? 1 : -1; const sx = from.x + (direction > 0 ? from.width : 0), sy = from.y + from.height / 2; const tx = to.x + (direction > 0 ? 0 : to.width), ty = to.y + to.height / 2;
      const sameLane = from.x === to.x; const midpointX = sameLane ? Math.max(sx, tx) + 55 + (index % 3) * 9 : (sx + tx) / 2;
      const offset = ((index % 5) - 2) * 10; const d = `M ${sx} ${sy} C ${midpointX} ${sy + offset}, ${midpointX} ${ty + offset}, ${tx} ${ty}`;
      const sourceContext = isContext(graph.nodes.get(edge.source)) || isContext(graph.nodes.get(edge.target));
      const group = svg('g', { class: `graph-edge${edge.active === false ? ' inactive' : ''}${sourceContext ? ' context-edge' : ''}${edge.relation === 'supports' ? ' supports-edge' : edge.relation === 'challenges' ? ' challenges-edge' : ''}`, role: 'button', tabindex: 0, 'aria-label': `${human(edge.relation)}: ${graph.nodes.get(edge.source).label} → ${graph.nodes.get(edge.target).label}${edge.active === false ? ', superseded relationship' : ''}`, 'aria-pressed': 'false', 'data-edge-id': edge.id });
      group.append(svg('title', {}, `${human(edge.relation)} · ${edge.basis || 'recorded relationship'}`), svg('path', { d, class: 'graph-edge-hit' }), svg('path', { d, class: 'graph-edge-line', 'marker-end': 'url(#graph-arrow)' }));
      const label = human(edge.relation); const lx = sameLane ? midpointX - 10 : midpointX, ly = (sy + ty) / 2 + offset * .75;
      const labelGroup = svg('g', { class: 'graph-edge-label', 'aria-hidden': 'true' });
      labelGroup.append(svg('rect', { x: lx - Math.min(166, label.length * 5.1 + 12) / 2, y: ly - 9, width: Math.min(166, label.length * 5.1 + 12), height: 18, rx: 4 }), svg('text', { x: lx, y: ly + 3, 'text-anchor': 'middle' }, label)); group.append(labelGroup);
      group.addEventListener('click', () => select('edge', edge.id)); group.addEventListener('keydown', (event) => { if (['Enter', ' '].includes(event.key)) { event.preventDefault(); select('edge', edge.id); } });
      graph.edgeElements.set(edge.id, group); edgesLayer.append(group);
    });
    const nodesLayer = svg('g', { class: 'graph-nodes' }); root.append(nodesLayer);
    graph.nodes.forEach((node) => {
      const p = layout.positions.get(node.id); const context = isContext(node); const inactive = node.active === false || node.status === 'superseded';
      const group = svg('g', { transform: `translate(${p.x} ${p.y})`, class: `graph-node${context ? ' context-node' : ' venture-node'}${inactive ? ' inactive' : ''}`, role: 'button', tabindex: 0, 'aria-label': `${kindLabel(node.kind)}: ${node.label}. ${human(node.status)}${inactive ? '. Superseded record' : ''}`, 'aria-pressed': 'false', 'data-node-id': node.id, 'data-node-kind': node.kind });
      group.append(svg('title', {}, `${kindLabel(node.kind)} · ${node.label}`), svg('rect', { width: p.width, height: p.height, rx: 8, class: 'graph-node-box' }));
      group.append(svg('rect', { x: 0, y: 12, width: 3, height: p.height - 24, rx: 1.5, class: 'graph-node-accent' }));
      group.append(svg('text', { x: 13, y: 21, class: 'graph-node-kind' }, kindLabel(node.kind).toUpperCase()));
      wrapLabel(node.label).forEach((line, index) => group.append(svg('text', { x: 13, y: 43 + index * 16, class: 'graph-node-title' }, line)));
      group.append(svg('text', { x: 13, y: 100, class: 'graph-node-status' }, human(inactive ? 'superseded' : node.status || 'saved record').slice(0, 36)));
      group.addEventListener('click', () => select('node', node.id));
      group.addEventListener('keydown', (event) => {
        if (['Enter', ' '].includes(event.key)) { event.preventDefault(); select('node', node.id); }
        if (['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(event.key)) { event.preventDefault(); moveFocus(node.id, event.key); }
      }); graph.nodeElements.set(node.id, group); nodesLayer.append(group);
    });
    canvas.append(root); setZoom(graph.zoom, false);
    const existing = graph.selected?.kind === 'node' ? graph.nodes.has(graph.selected.id) : graph.edgeElements.has(graph.selected?.id);
    if (!existing) graph.selected = { kind: 'node', id: (graph.nodes.has(graph.session?.pending_question?.inquiry_target_id) ? graph.session.pending_question.inquiry_target_id : [...graph.nodes.values()].find((node) => node.kind === 'target')?.id) || graph.nodes.keys().next().value };
    select(graph.selected.kind, graph.selected.id);
    highlightChanges();
    if (graph.centerNext) { centerNode(graph.selected.id, false); graph.centerNext = false; }
    else { canvas.scrollLeft = position.left; canvas.scrollTop = position.top; }
    $('graph-inspector').querySelectorAll('details').forEach((item) => { if (expandedInspector.includes(item.querySelector('summary')?.textContent)) item.open = true; });
    $('graph-inspector').scrollTop = inspectorScroll; $('graph-dialog').scrollTop = dialogScroll;
    if (focusedId) (focusedKind === 'node' ? graph.nodeElements : graph.edgeElements).get(focusedId)?.focus({ preventScroll: true });
  }
  function highlightChanges() {
    const changes = graph.evolution?.changes || {};
    for (const [suffix, elements] of [['nodes', graph.nodeElements], ['edges', graph.edgeElements]]) {
      array(changes[`added_${suffix}`]).forEach((record) => elements.get(record.id)?.classList.add('change-added'));
      array(changes[`changed_${suffix}`]).forEach((change) => { const superseded = (change.after?.active === false || change.after?.status === 'superseded') && change.before?.active !== false && change.before?.status !== 'superseded'; elements.get(change.id)?.classList.add(superseded ? 'change-superseded' : 'change-changed'); });
    }
  }
  function moveFocus(id, key) {
    const from = graph.layout.positions.get(id); const horizontal = key === 'ArrowLeft' || key === 'ArrowRight'; const positive = key === 'ArrowRight' || key === 'ArrowDown';
    const choices = [...graph.layout.positions].filter(([other, pos]) => other !== id && (horizontal ? positive ? pos.x > from.x : pos.x < from.x : positive ? pos.y > from.y : pos.y < from.y));
    choices.sort(([, a], [, b]) => {
      const cost = (p) => horizontal ? Math.abs(p.x - from.x) + Math.abs(p.y - from.y) * 2 : Math.abs(p.y - from.y) + Math.abs(p.x - from.x) * 2;
      return cost(a) - cost(b);
    });
    if (choices.length) { const next = choices[0][0]; graph.nodeElements.get(next).focus({ preventScroll: true }); select('node', next, true); }
  }
  function select(kind, id, center = false) {
    graph.selected = { kind, id }; const adjacent = new Set(); const relevantEdges = new Set();
    if (kind === 'node') {
      adjacent.add(id); array(graph.data.edges).forEach((edge) => { if (edge.source === id || edge.target === id) { adjacent.add(edge.source); adjacent.add(edge.target); relevantEdges.add(edge.id); } });
      inspectNode(graph.nodes.get(id));
    } else {
      const edge = array(graph.data.edges).find((item) => item.id === id); if (!edge) return;
      adjacent.add(edge.source); adjacent.add(edge.target); relevantEdges.add(id); inspectEdge(edge);
    }
    graph.nodeElements.forEach((element, nodeId) => { element.classList.toggle('selected', kind === 'node' && id === nodeId); element.classList.toggle('dimmed', !adjacent.has(nodeId)); element.setAttribute('aria-pressed', String(kind === 'node' && id === nodeId)); });
    graph.edgeElements.forEach((element, edgeId) => { element.classList.toggle('relevant', relevantEdges.has(edgeId)); element.classList.toggle('selected', kind === 'edge' && id === edgeId); element.setAttribute('aria-pressed', String(kind === 'edge' && id === edgeId)); });
    if (center && kind === 'node') centerNode(id);
    $('graph-canvas').classList.toggle('all-labels', $('graph-labels-toggle').checked);
  }
  function centerNode(id, smooth = true) {
    const p = graph.layout?.positions.get(id); if (!p) return; const canvas = $('graph-canvas');
    canvas.scrollTo({ left: Math.max(0, (p.x + p.width / 2) * graph.zoom - canvas.clientWidth / 2), top: Math.max(0, (p.y + p.height / 2) * graph.zoom - canvas.clientHeight / 2), behavior: smooth && !window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'smooth' : 'instant' });
  }
  function nodeLink(id, prefix = '') {
    const node = graph.nodes.get(id); if (!node) return el('code', 'graph-reference-id', id);
    const button = el('button', 'graph-reference-button', `${prefix}${kindLabel(node.kind)} · ${String(node.label).slice(0, 85)}`); button.type = 'button'; button.addEventListener('click', () => select('node', id, true)); return button;
  }
  function connectedLinks(node, id) {
    const edges = array(graph.data.edges).filter((edge) => edge.source === id || edge.target === id); if (!edges.length) return;
    node.append(el('p', 'detail-label', 'Connected records'));
    edges.forEach((edge) => {
      const row = el('div', 'graph-connection'); const other = edge.source === id ? edge.target : edge.source;
      const inspect = el('button', 'graph-relation-button', `${human(edge.relation)}${edge.active === false ? ' · superseded' : ''}`); inspect.type = 'button'; inspect.addEventListener('click', () => select('edge', edge.id));
      row.append(inspect, nodeLink(other)); node.append(row);
    });
  }
  function inspectNode(node) {
    const inspector = clean($('graph-inspector')); if (!node) return;
    const record = node.kind === 'question' ? { ...(node.record?.selection || {}), ...(node.record?.question || {}), ...(node.record?.pending_record || {}) } : node.record || {}; const context = isContext(node);
    inspector.append(el('p', 'eyebrow', context ? 'SOURCE CONTEXT' : 'VENTURE RECORD'), el('h3', '', kindLabel(node.kind)), el('p', 'graph-inspector-title', node.label));
    const badges = el('div', 'tag-row'); badges.append(badge(node.status || 'recorded'), badge(context ? 'context, not company proof' : 'attributed / interpreted'));
    if (node.active === false) badges.append(badge('superseded', 'orange')); inspector.append(badges, el('p', 'claim-source', node.id));
    if (record.quote || record.exact_quote) { inspector.append(el('p', 'detail-label', 'Exact attributed quote'), el('blockquote', 'claim-quote', record.quote || record.exact_quote)); }
    if (node.kind === 'source' && (record.text || record.passage)) { inspector.append(el('p', 'detail-label', 'Retrieved passage'), el('blockquote', 'claim-quote', record.text || record.passage)); }
    const fields = ['provenance', 'source_type', 'source_id', 'source_role', 'scope', 'category', 'period', 'units', 'interpretation', 'qualifications', 'mechanism', 'missing_evidence', 'disposition_reason', 'materiality_reason', 'remaining_gaps', 'information_need', 'acceptable_evidence_forms', 'definition', 'mapping_origin', 'source_refs', 'rationale', 'answer_distinction', 'basis', 'applicability', 'qualification', 'interpretation_limit', 'as_of', 'geography'];
    fields.push('knowledge_type', 'topics', 'business_models', 'stages', 'case_company', 'case_outcome_context', 'publication_date');
    fields.forEach((key) => field(inspector, human(key), record[key]));
    if (record.resolution_contract) {
      field(inspector, 'Adequacy checks', record.resolution_contract.adequacy_checks); field(inspector, 'Accepted uncertainty', record.resolution_contract.accepted_uncertainty);
      field(inspector, 'External verification', record.resolution_contract.external_verification_needs); field(inspector, 'Reopening triggers', record.resolution_contract.reopening_triggers);
    }
    if (record.assessment) {
      field(inspector, 'Criterion interpretation', record.assessment.interpretation); field(inspector, 'Favorable indications', record.assessment.favorable_indications);
      field(inspector, 'Concerns', record.assessment.concerns); field(inspector, 'Unknowns', record.assessment.unknowns);
    }
    for (const [key, label] of [['supporting_claim_ids', 'Supporting claims'], ['challenging_claim_ids', 'Challenging claims'], ['supersedes', 'Corrects'], ['superseded_by', 'Superseded by'], ['source_chunk_ids', 'Source passages']]) {
      if (array(record[key]).length) { inspector.append(el('p', 'detail-label', label)); record[key].forEach((id) => inspector.append(nodeLink(id))); }
    }
    const link = safeLink(record.url || record.source_url || record.metadata?.url); if (link) inspector.append(link);
    connectedLinks(inspector, node.id); inspector.append(details('Complete saved record', node)); inspector.scrollTop = 0;
  }
  function inspectEdge(edge) {
    const inspector = clean($('graph-inspector')); inspector.append(el('p', 'eyebrow', 'RECORDED RELATIONSHIP'), el('h3', '', human(edge.relation)));
    const row = el('div', 'tag-row'); row.append(badge(edge.basis || 'recorded basis')); if (edge.active === false) row.append(badge('superseded', 'orange')); inspector.append(row);
    field(inspector, 'Qualification', edge.qualification); inspector.append(el('p', 'detail-label', 'From'), nodeLink(edge.source), el('p', 'detail-label', 'To'), nodeLink(edge.target));
    if (array(edge.source_refs).length) { inspector.append(el('p', 'detail-label', 'Source references')); edge.source_refs.forEach((id) => inspector.append(nodeLink(id))); }
    if (edge.active === false) inspector.append(el('p', 'graph-inspector-note', 'This historical relationship remains visible but is no longer active in this saved revision.'));
    inspector.append(details('Complete saved relationship', edge)); inspector.scrollTop = 0;
  }
  function setZoom(value, preserveCenter = true) {
    graph.zoom = Math.max(.1, Math.min(1.8, value)); const canvas = $('graph-canvas'); const root = canvas.querySelector('svg');
    const old = Number(root?.getAttribute('data-zoom')) || graph.zoom; const cx = (canvas.scrollLeft + canvas.clientWidth / 2) / old, cy = (canvas.scrollTop + canvas.clientHeight / 2) / old;
    if (root && graph.layout) { root.setAttribute('width', String(Math.round(graph.layout.width * graph.zoom))); root.setAttribute('height', String(Math.round(graph.layout.height * graph.zoom))); root.setAttribute('data-zoom', String(graph.zoom)); }
    $('graph-zoom-label').textContent = `${Math.round(graph.zoom * 100)}%`;
    if (preserveCenter) { canvas.scrollLeft = Math.max(0, cx * graph.zoom - canvas.clientWidth / 2); canvas.scrollTop = Math.max(0, cy * graph.zoom - canvas.clientHeight / 2); }
  }
  function renderRag() {
    const root = clean($('graph-rag-content')); const lookups = array(graph.data.lookups);
    if (!lookups.length) { root.append(el('p', 'empty-copy', 'No retrieval was recorded at this revision. Source expertise must not be inferred from an empty trail.')); return; }
    lookups.forEach((lookup, index) => {
      const group = el('section', 'graph-lookup'); group.append(el('h4', '', `Lookup ${index + 1} · ${human(lookup.route || 'retrieval')}`));
      field(group, 'Query', lookup.query || 'No query recorded'); field(group, 'Purpose', lookup.expected_use || lookup.purpose); field(group, 'Reason', lookup.reason);
      const filters = lookup.filters || {}; const filterTags = el('div', 'tag-row'); [filters.scope, filters.profile_id, ...(array(filters.sectors))].filter(Boolean).forEach((value) => filterTags.append(badge(value))); group.append(filterTags);
      const passages = array(lookup.chunks || lookup.passages || lookup.results || lookup.hits);
      if (!passages.length) group.append(el('p', 'empty-copy', lookup.gap || (lookup.route === 'no_lookup' ? 'This saved step made no retrieval request.' : 'This lookup returned no passages.')));
      passages.forEach((passage) => {
        const detailsNode = el('details', 'graph-passage'); detailsNode.append(el('summary', '', passage.title || passage.source_id || passage.chunk_id || 'Retrieved passage'));
        detailsNode.append(el('p', 'claim-source', [passage.source_id, passage.chunk_id, passage.scope].filter(Boolean).join(' · ')), el('blockquote', 'claim-quote', passage.text || passage.passage || passage.content || 'Passage text is unavailable.'));
        const link = safeLink(passage.url || passage.source_url || passage.metadata?.url); if (link) detailsNode.append(link);
        field(detailsNode, 'Interpretation limit', passage.interpretation_limit); detailsNode.append(details('Retrieval metadata', passage)); group.append(detailsNode);
      }); group.append(details('Query and scope record', lookup)); root.append(group);
    });
  }
  function renderLimits() { const root = clean($('graph-limits-content')); const list = el('ul', 'graph-inspector-list'); [...new Set([...array(graph.data.limits), ...array(graph.evolution?.limits)])].forEach((limit) => list.append(el('li', '', limit))); root.append(list); }
  $('open-graph-button').addEventListener('click', (event) => open(event.currentTarget));
  $('reviewer-graph-button').addEventListener('click', (event) => open(event.currentTarget));
  $('close-graph-button').addEventListener('click', () => $('graph-dialog').close());
  $('graph-dialog').addEventListener('close', () => {
    graph.request += 1; graph.controller?.abort(); clearTimeout(graph.followTimer); graph.followTimer = null; window.ApertureEvolution?.pause();
    if (graph.trigger?.isConnected) graph.trigger.focus({ preventScroll: true });
    if (graph.scroll) { window.scrollTo({ left: graph.scroll.left, top: graph.scroll.top, behavior: 'instant' }); $('conversation').scrollTop = graph.scroll.conversation; }
  });
  function resetHistoricalFocus() {
    if (graph.target) graph.focusNotice = 'Target focus was cleared for replay: targets can change between revisions. Showing the full graph.';
    graph.target = ''; $('graph-target-select').value = '';
  }
  $('graph-revision-select').addEventListener('change', (event) => { window.ApertureEvolution?.pause(); graph.revision = event.target.value; graph.follow = graph.revision === ''; window.ApertureEvolution?.setFollowing(graph.follow); resetHistoricalFocus(); load(); });
  $('graph-target-select').addEventListener('change', (event) => { window.ApertureEvolution?.pause(); graph.target = event.target.value; graph.focusNotice = ''; graph.centerNext = true; if (graph.target) graph.selected = { kind: 'node', id: graph.target }; load(); });
  $('refresh-graph-button').addEventListener('click', () => load(true));
  $('graph-labels-toggle').addEventListener('change', () => $('graph-canvas').classList.toggle('all-labels', $('graph-labels-toggle').checked));
  $('graph-zoom-in').addEventListener('click', () => setZoom(graph.zoom + .15));
  $('graph-zoom-out').addEventListener('click', () => setZoom(graph.zoom - .15));
  $('graph-zoom-fit').addEventListener('click', () => { if (graph.layout) setZoom(Math.min(1, ($('graph-canvas').clientWidth - 8) / graph.layout.width)); });
  function download(data, prefix) {
    if (!data) return; const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }));
    const link = el('a'); link.href = url; link.download = `aperture-${prefix}-${data.session_id}-r${data.as_of_revision}.json`; document.body.append(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  $('download-graph-button').addEventListener('click', () => download(graph.data, 'graph'));
  $('download-evolution-button').addEventListener('click', () => download(graph.evolution, 'evolution'));
  window.ApertureEvolution?.init({
    navigate: async (revision) => { graph.revision = revision; graph.follow = false; resetHistoricalFocus(); return load(); },
    follow: setFollowing,
    selectRecord: (kind, id, fallback) => {
      const present = kind === 'node' ? graph.nodes.has(id) : graph.edgeElements.has(id);
      if (present) { select(kind, id, true); if (kind === 'edge') { const edge = array(graph.data.edges).find((item) => item.id === id); if (edge) centerNode(edge.target); } }
      else if (fallback) { if (kind === 'node') inspectNode(fallback); else inspectEdge(fallback); $('graph-inspector').prepend(el('p', 'graph-inspector-note', 'Earlier or filtered-out record. This exact record is not in the displayed graph.'));
      } else return;
      $('graph-inspector').tabIndex = -1; $('graph-inspector').focus({ preventScroll: true });
      $('graph-workspace')?.scrollIntoView({ block: 'nearest', behavior: 'instant' });
    },
  });
  document.addEventListener('visibilitychange', () => { if (document.hidden) { clearTimeout(graph.followTimer); graph.followTimer = null; } else scheduleFollow(); });
  window.ApertureGraph = Object.freeze({ setSession, open });
})();
