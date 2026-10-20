// Real saved investigation UI checks. Explicit session/output required.
// GET-only: no fixture response injection, interview actions, or model calls.
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createHash } = require('node:crypto');
let browser;

// A projection may annotate accepted records, but it must preserve their saved
// fields and must never replace them with an unaccepted proposal's preview.
function acceptedRecords(snapshot) {
  const rows = new Map();
  const add = (kind, records, key) => (records || []).forEach(record => rows.set(record[key], { kind, record }));
  add('claim', snapshot.venture?.claims, 'claim_id');
  add('condition', snapshot.venture?.conditions, 'condition_id');
  add('hypothesis', snapshot.venture?.hypotheses, 'hypothesis_id');
  add('target', snapshot.plan?.targets, 'target_id');
  (snapshot.plan?.targets || []).forEach(target => add('information_requirement', target.resolution_contract?.information_requirements, 'requirement_id'));
  add('context', snapshot.context_graph?.nodes, 'node_id');
  (snapshot.lookups || []).forEach(lookup => add('source', lookup.chunks, 'chunk_id'));
  return rows;
}
function assertAcceptedGraph(view, snapshot) {
  const accepted = acceptedRecords(snapshot), projected = new Map(view.graph.nodes.map(node => [node.id, node]));
  for (const [id, { kind, record }] of accepted) {
    const node = projected.get(id); assert(node, `Saved accepted ${kind} is missing: ${id}`);
    assert.equal(node.kind, kind);
    for (const [key, value] of Object.entries(record)) assert.deepEqual(node.record[key], value, `${id}.${key} must be the selected snapshot's accepted value.`);
  }
  const inspectedKinds = new Set(['claim', 'condition', 'hypothesis', 'target', 'information_requirement', 'context', 'source']);
  view.graph.nodes.filter(node => inspectedKinds.has(node.kind)).forEach(node => assert(accepted.has(node.id), `Unaccepted or future ${node.kind} entered the graph: ${node.id}`));
  return accepted;
}

(async () => {
  assert(process.env.INVESTIGATION_SESSION_URL, 'Set INVESTIGATION_SESSION_URL to a saved live investigation.');
  assert(process.env.INVESTIGATION_BROWSER_EVIDENCE_DIR, 'Set a separate INVESTIGATION_BROWSER_EVIDENCE_DIR for real evidence.');
  const url = new URL(process.env.INVESTIGATION_SESSION_URL);
  assert(['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname), 'Only local app inspection is supported.');
  const sid = url.searchParams.get('session');
  assert(sid && /^session_[a-zA-Z0-9_-]+$/.test(sid), 'A saved session ID is required.');
  const out = path.resolve(process.env.INVESTIGATION_BROWSER_EVIDENCE_DIR);
  assert(!fs.existsSync(out) || fs.readdirSync(out).length === 0, 'Use a fresh evidence directory; screenshots and records from earlier attempts must not be overwritten.');
  const api = `/api/sessions/${encodeURIComponent(sid)}`;
  const get = async pathname => {
    const response = await fetch(new URL(pathname, url), { method: 'GET', redirect: 'error', headers: { Accept: 'application/json' } });
    assert(response.ok, `GET ${pathname} returned ${response.status}`);
    return response.json();
  };
  const digest = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');
  const health = await get('/api/health'); assert.equal(health.mode, 'live');
  const before = await get(`${api}/trace`);
  assert.equal(before.session.session_id, sid); assert.equal(before.session.mode, 'live');
  assert(['ready', 'active', 'finished'].includes(before.session.status), 'Wait until the saved loop reaches ready, active, or finished before running this harness.');
  assert.equal(before.session.investigation?.version, 'investigation_v1');
  const initial = await get(`${api}/evolution`);
  assert.equal(initial.as_of_revision, before.session.revision);
  assert.equal(initial.investigation.as_of_revision, before.session.revision);
  assert.equal(initial.investigation.basis, 'recorded_state');
  assertAcceptedGraph(initial, before.session);
  const events = initial.investigation.events || [], research = initial.investigation.research || [];
  assert(events.length > 0, 'The real session must have saved loop events.');
  assert(events.some(event => event.kind === 'review'), 'No real review event is available.');
  assert(events.some(event => event.kind === 'strategy'), 'No real strategy event is available.');
  assert.equal(new Set(events.map(event => event.event_id)).size, events.length);
  events.forEach((event, index) => {
    assert(event.revision <= before.session.revision, 'An event cannot be newer than its saved snapshot.');
    if (index) assert(event.revision >= events[index - 1].revision, 'Events must retain chronological revision order.');
  });
  const historyDigest = digest(before.revisions), callsDigest = digest(before.session.model_calls), investigationDigest = digest(before.session.investigation);
  fs.mkdirSync(out, { recursive: true });
  fs.writeFileSync(path.join(out, 'initial-evolution.json'), JSON.stringify(initial, null, 2));
  const checks = [], errors = [], blockedWrites = [], offOriginRequests = [], reads = new Set();
  const pass = (check, detail = {}) => checks.push({ check, status: 'passed', ...detail });
  const absent = (check, reason) => checks.push({ check, status: 'not_recorded', reason });

  browser = await chromium.launch({ headless: true, ...(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {}) });
  const context = await browser.newContext({ viewport: { width: 1440, height: 1050 }, reducedMotion: 'reduce' });
  await context.route('**/*', async route => {
    const request = route.request(), requestUrl = new URL(request.url());
    if (request.method() !== 'GET') { blockedWrites.push({ method: request.method(), path: requestUrl.pathname }); return route.abort('blockedbyclient'); }
    if (requestUrl.origin !== url.origin) { offOriginRequests.push(requestUrl.href); return route.abort('blockedbyclient'); }
    if (requestUrl.pathname.startsWith('/api/')) reads.add(`${requestUrl.pathname}${requestUrl.search}`);
    return route.continue();
  });
  const page = await context.newPage(); page.on('pageerror', error => errors.push(error.message));
  const atRevision = revision => page.waitForFunction(revision => document.querySelector('#graph-dialog').dataset.asOfRevision === String(revision)
    && document.querySelector('#graph-loading').hidden && document.querySelector('#graph-error').hidden, revision);
  const screenshot = (locator, name) => locator.screenshot({ path: path.join(out, name), animations: 'disabled' });
  const openDetails = async locator => { if (!await locator.evaluate(node => node.open)) await locator.locator(':scope > summary').click(); };
  const alignInPanel = async locator => locator.evaluate(node => {
    const scroller = document.querySelector('#graph-strategy-content');
    scroller.scrollTop += node.getBoundingClientRect().top - scroller.getBoundingClientRect().top;
  });
  // Select IDs via DOM data rather than interpolating model text into selectors.
  const findByData = async (selector, key, value) => {
    const all = page.locator(selector);
    const index = await all.evaluateAll((nodes, { key, value }) => nodes.findIndex(node => node.dataset[key] === value), { key, value });
    assert(index >= 0, `Missing rendered ${key}: ${value}`); return all.nth(index);
  };
  const mobilePanel = async (name, anchor) => {
    await page.setViewportSize({ width: 390, height: 844 });
    // Responsive reflow changes offsets inside the scrollable strategy panel.
    // Realign the intended record so the filename describes the visible content.
    if (anchor) await alignInPanel(anchor);
    assert.equal(await page.locator('#graph-dialog').evaluate(node => node.scrollWidth <= node.clientWidth + 1), true);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true);
    await screenshot(page.locator('#graph-strategy'), `${name}-mobile.png`);
    await page.setViewportSize({ width: 1440, height: 1050 });
    if (anchor) await alignInPanel(anchor);
  };
  await page.goto(url.href);
  await page.waitForFunction(status => document.querySelector('#session-status').textContent === status.toUpperCase(), before.session.status);
  assert.match(await page.locator('#session-mode').innerText(), /live/i);
  assert.equal(await page.locator('#contrast-demo-panel').isVisible(), false);
  await page.locator('#open-graph-button').click(); await atRevision(before.session.revision);
  await page.locator('#graph-follow-toggle').uncheck(); // Pin this completed saved boundary while inspecting.
  const renderedIds = await page.locator('.investigation-event[data-event-id]').evaluateAll(nodes => nodes.map(node => node.dataset.eventId));
  assert.deepEqual(renderedIds, events.map(event => event.event_id));
  assert.match(await page.locator('#graph-investigation-phase').innerText(), new RegExp(`revision ${before.session.revision}`));
  pass('real_chronological_events_and_exact_snapshot', { event_count: events.length });

  const reviews = events.filter(event => event.kind === 'review');
  for (const event of reviews) {
    const node = await findByData('.investigation-event[data-event-id]', 'eventId', event.event_id);
    await openDetails(node);
    const text = await node.innerText();
    if (event.data.summary) assert(text.includes(event.data.summary));
    for (const issue of event.data.issues || []) { assert(text.includes(issue.issue)); assert(text.includes(issue.required_change)); }
    assert(!text.includes('[object Object]'));
  }
  const lastReview = await findByData('.investigation-event[data-event-id]', 'eventId', reviews.at(-1).event_id);
  await alignInPanel(lastReview);
  await screenshot(page.locator('#graph-strategy'), 'review-trail-desktop.png'); await mobilePanel('review-trail', lastReview);
  pass('real_review_summaries_and_issues', { reviews: reviews.length });

  let searchSuggestions = 0;
  for (let index = 0; index < research.length; index += 1) {
    const record = research[index];
    const event = events.find(event => event.kind === 'research' && event.data.research_id === record.research_id);
    if (event) await openDetails(await findByData('.investigation-event[data-event-id]', 'eventId', event.event_id));
    else {
      const wrapper = await findByData('details[data-research-id]', 'researchId', record.research_id); await openDetails(wrapper);
    }
    const card = await findByData('.investigation-research', 'researchId', record.research_id);
    const text = await card.innerText();
    assert(text.includes(record.query)); assert(text.includes(record.summary));
    assert.match(text, /PUBLIC RESEARCH/); assert.match(text, /NOT FOUNDER EVIDENCE/);
    assert(text.includes(String(record.grounding_status).replaceAll('_', ' ')));
    const sourceLinks = await card.locator('.investigation-source a').evaluateAll(nodes => nodes.map(node => node.href));
    for (const source of record.sources || []) assert(sourceLinks.includes(new URL(source.url).href), 'Every saved safe source should be available as a link.');
    const sources = new Map((record.sources || []).map(source => [source.source_id, source]));
    const sourceRows = card.locator('.investigation-source');
    assert.equal(await sourceRows.count(), sources.size);
    for (let sourceIndex = 0; sourceIndex < (record.sources || []).length; sourceIndex += 1) {
      const source = record.sources[sourceIndex], row = sourceRows.nth(sourceIndex);
      assert((await row.innerText()).includes(source.source_id));
      assert.equal(await row.locator('a').getAttribute('href'), new URL(source.url).href);
    }
    const findingRows = card.locator('.investigation-finding');
    assert.equal(await findingRows.count(), (record.findings || []).length);
    for (let findingIndex = 0; findingIndex < (record.findings || []).length; findingIndex += 1) {
      const finding = record.findings[findingIndex], row = findingRows.nth(findingIndex);
      assert.equal(await row.locator(':scope > p').textContent(), finding.text);
      const cited = finding.source_ids.map(id => { assert(sources.has(id), `Missing original source ID ${id}`); return sources.get(id); });
      assert.deepEqual(await row.locator('a').evaluateAll(nodes => nodes.map(node => node.href)), cited.map(source => new URL(source.url).href));
      assert.deepEqual([...new Set(finding.grounding_chunk_indices)], cited.map(source => source.grounding_chunk_index), 'Original provider source ordinals must not be renumbered after filtering.');
      const segment = finding.segment, part = record.response_parts.find(part => part.part_index === segment.part_index);
      assert(part, 'A grounded finding must refer to a saved response part.');
      assert.equal(Buffer.from(part.text, 'utf8').subarray(segment.start_index, segment.end_index).toString('utf8'), finding.text);
    }
    const urls = await card.locator('a').evaluateAll(nodes => nodes.map(node => node.href));
    assert(urls.every(value => ['http:', 'https:'].includes(new URL(value).protocol)));
    if (!record.sources?.length) assert.match(text, /ungrounded context/);
    await alignInPanel(card);
    await screenshot(page.locator('#graph-strategy'), `research-${index + 1}-desktop.png`); await mobilePanel(`research-${index + 1}`, card);
    if (record.search_entry_point_html?.trim()) {
      const suggestions = card.locator('.investigation-search-entrypoint'); await openDetails(suggestions);
      const frame = suggestions.locator('iframe');
      assert.equal(await frame.getAttribute('sandbox'), '');
      const srcdoc = await frame.getAttribute('srcdoc');
      assert(srcdoc.includes("default-src 'none'") && srcdoc.includes("script-src 'none'"));
      assert(!/<script\b|<iframe\b|<img\b|\son[a-z]+\s*=/i.test(srcdoc));
      const expectedLinks = await page.evaluate(html => {
        const template = document.createElement('template'); template.innerHTML = html;
        return [...new Set([...template.content.querySelectorAll('a[href]')].flatMap(node => {
          try { const url = new URL(node.getAttribute('href')); return ['http:', 'https:'].includes(url.protocol) ? [url.href] : []; } catch { return []; }
        }))];
      }, record.search_entry_point_html);
      const safeLinks = await suggestions.locator(':scope > a').evaluateAll(nodes => nodes.map(node => node.href));
      assert.deepEqual(safeLinks.sort(), expectedLinks.sort());
      await alignInPanel(suggestions); await screenshot(page.locator('#graph-strategy'), `search-suggestions-${index + 1}.png`);
      await mobilePanel(`search-suggestions-${index + 1}`, suggestions);
      searchSuggestions += 1;
    }
    for (const passage of record.passages || []) {
      const node = initial.graph.nodes.find(node => node.id === passage.chunk_id);
      assert(node, 'Accepted research passages must remain inspectable in the graph.');
      assert.equal(node.group, 'context'); assert.equal(node.kind, 'source');
      assert.equal(node.record.source_role, 'google_search_grounded_generated_segment');
      assert.equal(node.record.text, passage.text);
      assert.deepEqual(node.record.sources, passage.sources);
      assert.deepEqual(node.record.grounding_chunk_indices, passage.grounding_chunk_indices);
      assert.equal(node.record.session_id, sid);
      assert(passage.source_ids.every(id => sources.has(id)));
    }
    if (record.passages?.length) {
      const passage = record.passages[0], node = await findByData('.graph-node[data-node-id]', 'nodeId', passage.chunk_id);
      await node.focus(); await page.keyboard.press('Enter');
      assert.match(await page.locator('#graph-inspector').innerText(), /SOURCE CONTEXT/);
      assert.equal(await page.locator('#graph-inspector blockquote').textContent(), passage.text);
      assert((await page.locator('#graph-inspector').innerText()).includes(passage.interpretation_limit));
      await screenshot(page.locator('#graph-inspector'), `research-${index + 1}-source-context.png`);
    }
  }
  if (research.length) pass('real_research_detail_provenance_and_graph_context', { research_records: research.length });
  else absent('real_research_detail_provenance_and_graph_context', 'This saved session did not record a research action.');
  if (searchSuggestions) pass('google_search_suggestions_sandbox_and_safe_links', { records: searchSuggestions });
  else absent('google_search_suggestions_sandbox_and_safe_links', 'No Search Suggestions HTML was returned in this saved session.');
  assert.equal(await page.locator('#graph-investigation-loop script, #graph-investigation-loop img').count(), 0);

  const firstResearch = research[0];
  const beforeResearch = firstResearch && [...before.revisions].reverse().find(snapshot => snapshot.revision < before.session.revision
    && snapshot.investigation && !(snapshot.investigation.research || []).some(record => record.research_id === firstResearch.research_id));
  if (beforeResearch) {
    const historical = await get(`${api}/evolution?revision=${beforeResearch.revision}`);
    assert.equal(historical.investigation.as_of_revision, beforeResearch.revision);
    assertAcceptedGraph(historical, beforeResearch);
    assert.deepEqual(historical.investigation.research, beforeResearch.investigation.research);
    assert(!historical.investigation.research.some(record => record.research_id === firstResearch.research_id));
    await page.locator('#graph-revision-select').selectOption(String(beforeResearch.revision)); await atRevision(beforeResearch.revision);
    const ids = await page.locator('.investigation-research').evaluateAll(nodes => nodes.map(node => node.dataset.researchId));
    assert(!ids.includes(firstResearch.research_id));
    const futurePassageIds = new Set((firstResearch.passages || []).map(passage => passage.chunk_id));
    assert(historical.graph.nodes.every(node => !futurePassageIds.has(node.id)), 'Future public passages cannot enter the historical accepted graph.');
    assert.deepEqual(await page.locator('.investigation-event[data-event-id]').evaluateAll(nodes => nodes.map(node => node.dataset.eventId)), beforeResearch.investigation.events.map(event => event.event_id));
    assert.equal(await page.locator('.investigation-search-entrypoint').count(), 0);
    await screenshot(page.locator('#graph-strategy'), 'before-first-research.png');
    pass('historical_revision_excludes_future_research', { revision: beforeResearch.revision });
  } else absent('historical_revision_excludes_future_research', 'No research boundary exists in the supplied saved session.');

  const proposed = before.revisions.filter(snapshot => snapshot.investigation?.pending && ['preparing', 'processing', 'error'].includes(snapshot.status));
  const previews = proposed.filter(snapshot => snapshot.investigation.pending.preview);
  const quarantined = [...new Map([previews[0], previews.at(-1), proposed.find(snapshot => snapshot.investigation.pending.kind === 'strategy'), [...proposed].reverse().find(snapshot => snapshot.status === 'error')]
    .filter(Boolean).map(snapshot => [snapshot.revision, snapshot])).values()];
  if (quarantined.length) {
    for (const snapshot of quarantined) {
      const projected = await get(`${api}/evolution?revision=${snapshot.revision}`);
      const accepted = assertAcceptedGraph(projected, snapshot);
      assert.deepEqual(projected.investigation.pending, snapshot.investigation.pending);
      assert.equal(projected.strategy.selected, null); assert.deepEqual(projected.strategy.candidates, []);
      const preview = acceptedRecords(snapshot.investigation.pending.preview || {});
      for (const id of preview.keys()) if (!accepted.has(id)) assert(!projected.graph.nodes.some(node => node.id === id), `Pending preview record leaked into accepted graph: ${id}`);
      await page.locator('#graph-revision-select').selectOption(String(snapshot.revision)); await atRevision(snapshot.revision);
      assert.equal(await page.locator('.evolution-selected-question').count(), 0);
      assert.equal(await page.locator('#graph-strategy-content').getAttribute('data-strategy-status'), snapshot.status === 'error' ? 'error' : 'pending');
      assert.match(await page.locator('#graph-investigation-loop').innerText(), /Proposals and reviews remain provisional until accepted/);
      assert.deepEqual((await page.locator('.graph-node[data-node-id]').evaluateAll(nodes => nodes.map(node => node.dataset.nodeId))).sort(), projected.graph.nodes.map(node => node.id).sort());
      const pending = page.locator('.investigation-pending'); await openDetails(pending);
      const exact = pending.locator('details'); await openDetails(exact);
      assert.deepEqual(JSON.parse(await exact.locator('pre').textContent()), snapshot.investigation.pending);
      await exact.locator(':scope > summary').click(); await alignInPanel(pending);
      await screenshot(page.locator('#graph-strategy'), `pending-proposal-r${snapshot.revision}.png`);
    }
    await mobilePanel('pending-proposal', page.locator('.investigation-pending'));
    pass('pending_proposals_stay_separate_from_exact_accepted_graph', { revisions: quarantined.map(snapshot => snapshot.revision), preview_revisions: previews.map(snapshot => snapshot.revision) });
  } else absent('pending_proposals_stay_separate_from_exact_accepted_graph', 'No saved pending proposal boundary exists in the supplied history.');

  const selectionSnapshot = [...before.revisions].reverse().find(snapshot => ['ready', 'active', 'finished'].includes(snapshot.status)
    && snapshot.decisions.some(decision => decision.revision === snapshot.revision && decision.selector === 'gemini_strategy_v1'));
  if (selectionSnapshot) {
    const selected = await get(`${api}/evolution?revision=${selectionSnapshot.revision}`);
    assert.equal(selected.strategy.selection_policy?.basis, 'recorded_model_selection');
    assert.deepEqual(selected.strategy.selection_policy.ordering, []);
    assert(selected.strategy.candidates.every(candidate => candidate.selection.feasible_rank === null && candidate.selection.sort_key === null));
    await page.locator('#graph-revision-select').selectOption(String(selectionSnapshot.revision)); await atRevision(selectionSnapshot.revision);
    const alternatives = page.locator('.evolution-alternatives');
    if (await alternatives.count()) {
      await openDetails(alternatives); const text = await alternatives.innerText();
      // The policy explicitly says no feasible rank is inferred; reject a displayed
      // numbered rank or the deterministic label, not that honest limitation.
      assert(!/feasible rank\s+\d/i.test(text) && !text.includes('Exact candidate and ranking'));
      assert(text.includes('Exact recorded candidate'));
      await alignInPanel(alternatives);
    }
    await screenshot(page.locator('#graph-strategy'), 'model-selection-desktop.png');
    await mobilePanel('model-selection', await alternatives.count() ? alternatives : page.locator('#graph-strategy-content'));
    pass('real_model_selection_has_no_invented_deterministic_rank', { revision: selectionSnapshot.revision });
  } else absent('real_model_selection_has_no_invented_deterministic_rank', 'No saved released/prepared question selection exists at this boundary.');
  await page.locator('#graph-revision-select').selectOption(String(before.session.revision)); await atRevision(before.session.revision);
  await screenshot(page.locator('#graph-changes'), 'accepted-graph-changes.png');
  await screenshot(page.locator('#graph-evolution-status'), 'replay-status.png');
  await page.locator('#close-graph-button').click();

  const after = await get(`${api}/trace`);
  assert.equal(after.session.revision, before.session.revision);
  assert.equal(after.session.status, before.session.status);
  assert.equal(digest(after.session.model_calls), callsDigest);
  assert.equal(digest(after.session.investigation), investigationDigest);
  assert.equal(digest(after.revisions), historyDigest);
  assert.deepEqual(blockedWrites, []); assert.deepEqual(offOriginRequests, []); assert.deepEqual(errors, []);
  pass('saved_state_history_and_model_calls_unchanged'); pass('desktop_mobile_readability_and_no_browser_errors');
  const verification = { checked_at: new Date().toISOString(), passed: true, fixture: null, evidence_type: 'real_saved_investigation',
    session_id: sid, revision: before.session.revision, status: before.session.status, mode: health.mode, provider: health.reasoning_provider,
    saved_model_calls: before.session.model_calls.length, saved_history_revisions: before.revisions.length,
    model_calls_during_check: 0, investigation_digest: investigationDigest, history_digest: historyDigest,
    checks, browser_errors: errors, blocked_write_attempts: blockedWrites, off_origin_requests: offOriginRequests,
    api_reads: [...reads].sort(), screenshots: fs.readdirSync(out).filter(name => name.endsWith('.png')) };
  fs.writeFileSync(path.join(out, 'verification.json'), JSON.stringify(verification, null, 2));
  console.log(JSON.stringify(verification, null, 2));
  await browser.close();
})().catch(async error => { console.error(error); if (browser) await browser.close(); process.exitCode = 1; });
