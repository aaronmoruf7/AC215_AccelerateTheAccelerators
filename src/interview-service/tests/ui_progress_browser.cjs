// Isolated browser regression: local assets and synthetic responses only.
// Never connects to the app server or invokes a provider. Optional Node/Playwright
// dependencies match tests/view_dimensions_browser.cjs.
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const assets = path.join(__dirname, '../src/interviewer/static');
const origin = 'http://aperture-ui.test';
const checks = [];
const output = process.env.UI_PROGRESS_OUTPUT_DIR;
let browser;

async function capture(page, name) {
  if (output) fs.writeFileSync(path.join(output, `${name}.png`), await page.screenshot({ fullPage: true }), { flag: 'wx' });
}

function session(overrides = {}) {
  return {
    session_id: 'session-a', revision: 1, status: 'preparing', mode: 'live',
    profile_id: 'test-profile', profile_snapshot: { profile_id: 'test-profile', name: 'Synthetic profile' },
    runtime_snapshot: { provider: 'google_vertex' }, recovery_stage: 'investigate_propose',
    investigation: { phase: 'propose', proposal_kind: 'initialize', events: [] },
    started_at: null, turn_count: 0, max_turns: 6, clock_mode: 'untimed',
    transcript: [], assessments: [], decisions: [], lookups: [], processed_messages: {},
    venture: {}, plan: { targets: [] }, context_graph: { nodes: [], edges: [] },
    ...overrides,
  };
}

async function fixture(initial = null, storage = {}, deferRestore = false) {
  const context = await browser.newContext({ viewport: { width: 1200, height: 900 } });
  const external = [], errors = [];
  await context.route('**/*', async route => {
    const url = new URL(route.request().url());
    const file = url.pathname === '/' ? 'index.html' : url.pathname.replace(/^\/static\//, '');
    if (url.origin !== origin || (url.pathname !== '/' && !url.pathname.startsWith('/static/'))
        || file.includes('/') || !fs.existsSync(path.join(assets, file))) {
      external.push(route.request().url()); await route.abort(); return;
    }
    const contentType = file.endsWith('.js') ? 'text/javascript' : file.endsWith('.css') ? 'text/css' : 'text/html';
    await route.fulfill({ body: fs.readFileSync(path.join(assets, file)), contentType });
  });
  await context.addInitScript(({ storage }) => {
    Object.entries(storage).forEach(([key, value]) => localStorage.setItem(`aperture:${key}`, value));
    window.fixtureRequests = [];
    window.fixtureResponse = (id, body, status = 200) => {
      const request = window.fixtureRequests.find(item => item.id === id);
      if (!request || request.settled) throw new Error(`Unexpected fixture response ${id}`);
      request.settled = true;
      request.resolve(new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }));
    };
    // All application fetches terminate here, including synthetic POSTs.
    window.fetch = (url, options = {}) => {
      const pathname = new URL(url, location.href).pathname;
      if (pathname === '/api/health') return Promise.resolve(new Response(JSON.stringify({ mode: 'live', reasoning_provider: 'google_vertex', demo_routes: false })));
      if (pathname === '/api/profiles') return Promise.resolve(new Response(JSON.stringify({ profiles: [{ profile_id: 'test-profile', name: 'Synthetic profile' }] })));
      return new Promise((resolve, reject) => {
        const request = { id: window.fixtureRequests.length + 1, path: String(url), method: options.method || 'GET', body: options.body ? JSON.parse(options.body) : null, settled: false, resolve };
        window.fixtureRequests.push(request);
        options.signal?.addEventListener('abort', () => {
          if (request.settled) return;
          request.settled = true; request.aborted = true;
          reject(new DOMException('Synthetic browser wait expired.', 'AbortError'));
        }, { once: true });
      });
    };
  }, { storage });
  const page = await context.newPage();
  page.on('pageerror', error => errors.push(error.message));
  await page.clock.install({ time: new Date('2026-10-23T12:00:00Z') });
  await page.goto(`${origin}/?${initial ? `session=${initial.session_id}` : 'new=1'}`);
  await page.waitForFunction(() => !document.getElementById('profile-select').disabled);
  if (initial && !deferRestore) {
    const request = await nextRequest(page, 'GET', `/api/sessions/${initial.session_id}`);
    await respond(page, request, initial);
    await savedRevision(page, initial.revision);
  }
  return {
    page,
    async close() {
      assert.deepEqual(external, [], 'No external or app-server network requests are allowed');
      assert.deepEqual(errors, [], 'No browser runtime errors');
      await context.close();
    },
  };
}

async function nextRequest(page, method, requestPath, after = 0) {
  const match = { method, requestPath, after };
  await page.waitForFunction(({ method, requestPath, after }) => window.fixtureRequests.some(request => request.id > after && request.method === method && request.path === requestPath && !request.settled), match);
  return page.evaluate(({ method, requestPath, after }) => {
    const request = window.fixtureRequests.find(item => item.id > after && item.method === method && item.path === requestPath && !item.settled);
    return { id: request.id, body: request.body };
  }, match);
}
async function respond(page, request, body, status = 200) {
  await page.evaluate(({ id, body, status }) => window.fixtureResponse(id, body, status), { id: request.id, body, status });
}
async function savedRevision(page, revision) {
  await page.waitForFunction(revision => document.getElementById('save-status').textContent === `Saved · revision ${revision}`, revision);
}
async function poll(page, sid = 'session-a', after = 0) {
  await page.clock.fastForward(2600);
  return nextRequest(page, 'GET', `/api/sessions/${sid}`, after);
}
async function prepare(page, saved = session()) {
  await page.locator('[data-sample="industrial"]').click();
  await page.locator('#prepare-button').click();
  const create = await nextRequest(page, 'POST', '/api/sessions?defer_prepare=true');
  await respond(page, create, saved);
  const retry = await nextRequest(page, 'POST', `/api/sessions/${saved.session_id}/retry`);
  await savedRevision(page, saved.revision);
  return retry;
}
async function neutral(page, running) {
  const notice = page.locator('#session-error');
  assert.equal(await notice.isVisible(), true);
  assert.equal(await notice.getAttribute('role'), 'status');
  assert.equal(await notice.evaluate(node => node.classList.contains('error')), false);
  const tones = await notice.evaluate(node => {
    const tone = element => ({ color: getComputedStyle(element).color, background: getComputedStyle(element).backgroundColor });
    const error = node.cloneNode(false); error.removeAttribute('id'); error.classList.add('error'); node.after(error);
    const result = { progress: tone(node), error: tone(error) }; error.remove(); return result;
  });
  assert.notEqual(tones.progress.color, tones.error.color, 'Progress text must not inherit the error color');
  assert.notEqual(tones.progress.background, tones.error.background, 'Progress must not inherit the error background');
  assert.equal(await page.locator('#retry-button').isVisible(), !running);
  if (running) assert.doesNotMatch(await notice.innerText(), /interrupt|continue|retry/i);
  if (!running) assert.equal(await page.locator('#retry-button').isEnabled(), true);
}

(async () => {
  if (output) fs.mkdirSync(output); // Explicit new directory: never overwrite evidence.
  browser = await chromium.launch({ headless: true, ...(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {}) });

  // A local request is still running: stage GETs must continue, with no retry.
  {
    const f = await fixture(); const { page } = f;
    const pending = await prepare(page);
    await neutral(page, true);
    const research = await poll(page);
    await page.clock.fastForward(5200);
    assert.equal(await page.evaluate(() => window.fixtureRequests.filter(r => r.method === 'GET' && r.path === '/api/sessions/session-a').length), 1, 'A slow GET must not create overlapping polls');
    await respond(page, research, session({ revision: 2, recovery_stage: 'investigate_research', investigation: { phase: 'research', proposal_kind: 'strategy', events: [] } }));
    await savedRevision(page, 2); await neutral(page, true);
    assert.match(await page.locator('#session-error').innerText(), /research/i);
    assert.equal(await page.locator('#session-error').getAttribute('data-stage'), 'investigate_research');
    const review = await poll(page, 'session-a', research.id);
    await respond(page, review, session({ revision: 3, recovery_stage: 'investigate_review', investigation: { phase: 'review', proposal_kind: 'refine', events: [] } }));
    await savedRevision(page, 3); await neutral(page, true);
    assert.match(await page.locator('#session-error').innerText(), /review/i);
    await capture(page, 'synthetic-running-desktop');
    await page.setViewportSize({ width: 390, height: 844 });
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true);
    await neutral(page, true); await capture(page, 'synthetic-running-mobile');
    assert.equal(await page.evaluate(id => window.fixtureRequests.find(r => r.id === id).settled, pending.id), false);
    assert.equal(await page.evaluate(() => window.fixtureRequests.filter(r => r.method === 'POST').length), 2);
    await f.close(); checks.push('neutral_progress_and_stage_polling_during_pending_prepare');
  }

  // Restoring a checkpoint does not establish whether another worker is alive.
  {
    const f = await fixture(session({ status: 'processing', recovery_stage: 'investigate_review', investigation: { phase: 'review', proposal_kind: 'update', events: [] } }));
    await neutral(f.page, false);
    assert.match(await f.page.locator('#session-error').innerText(), /continue|resume/i);
    assert.match(await f.page.locator('#session-error').innerText(), /another|still|whether|confirm|unknown/i);
    assert.equal(await f.page.evaluate(() => window.fixtureRequests.some(r => r.method === 'POST')), false);
    await f.close(); checks.push('restored_processing_has_cautious_explicit_recovery');
  }

  // Older engines and unknown future stages still have useful, neutral labels.
  for (const [saved, expected] of [
    [session({ status: 'processing', recovery_stage: 'update', investigation: null }), /considering your answer/i],
    [session({ recovery_stage: 'future_stage', investigation: null }), /preparing your interview/i],
  ]) {
    const f = await fixture(saved); await neutral(f.page, false);
    assert.match(await f.page.locator('#session-progress-stage').innerText(), expected);
    await f.close();
  }
  checks.push('legacy_and_unknown_stage_neutral_fallbacks');

  // A proposal's original operation name does not turn a repair into a first read.
  for (const [investigation, stage, expected] of [
    [{ proposal_kind: 'initialize', repairs: 1, pending: { review: { verdict: 'revise' } } }, 'investigate_propose', /revising the initial proposed graph after review/i],
    [{ proposal_kind: 'update', repairs: 1, pending: { review: { verdict: 'revise' } } }, 'investigate_propose', /revising the proposed answer assessment after review/i],
    [{ proposal_kind: 'strategy', repairs: 1, pending: { bundle: {} } }, 'investigate_propose', /revising the proposed next action after checks/i],
    [{ proposal_kind: 'refine', repairs: 1, pending: { review: { verdict: 'revise' } } }, 'investigate_propose', /revising the proposed graph after review/i],
    [{ proposal_kind: 'initialize', repairs: 1 }, 'investigate_review', /reviewing the revised proposal/i],
    [{ proposal_kind: 'initialize', repairs: 0, review_repairs: 1 }, 'investigate_review', /completing the review after checks/i],
    [{ proposal_kind: 'initialize', repairs: 0, pending: { assessment_repairs: 1 } }, 'investigate_assess_requirements', /revising the source-evidence assessment/i],
    [{ proposal_kind: 'initialize', repairs: 0, review_feedback: { verdict: 'revise' } }, 'investigate_propose', /reading your application/i],
  ]) {
    const f = await fixture(session({ recovery_stage: stage, investigation: { phase: stage.replace('investigate_', ''), events: [], ...investigation } }));
    await neutral(f.page, false);
    assert.match(await f.page.locator('#session-progress-stage').innerText(), expected);
    assert.match(await f.page.locator('#session-progress-stage').innerText(), /last saved stage/i);
    assert.equal(await f.page.evaluate(() => window.fixtureRequests.some(r => r.method !== 'GET')), false);
    await f.close();
  }
  checks.push('proposal_review_and_assessment_repairs_use_current_saved_markers');

  // Batch position describes saved review work, never overall completion or a
  // new provider call. A repaired review retains its distinct stage wording.
  {
    const batches = { active_index: 1, obligation_groups: [['a'], ['b'], ['c'], ['d']], complete: false };
    for (const [stage, reviewRepairs, complete, expected] of [
      ['investigate_review', 0, false, /reviewing the proposed changes and open questions — batch 2 of 4/i],
      ['investigate_review', 1, false, /completing the review after checks — batch 2 of 4/i],
      ['investigate_review_validate', 0, false, /checking the review — batch 2 of 4/i],
      ['investigate_review_validate', 0, true, /checking the review$/i],
    ]) {
      const f = await fixture(session({ recovery_stage: stage, investigation: {
        phase: stage.replace('investigate_', ''), proposal_kind: 'initialize', review_repairs: reviewRepairs,
        pending: { review_batches: { ...batches, complete } }, events: [],
      } }));
      await neutral(f.page, false);
      assert.match(await f.page.locator('#session-progress-stage').innerText(), expected);
      assert.equal(await f.page.evaluate(() => window.fixtureRequests.some(r => r.method !== 'GET')), false);
      await f.close();
    }
    checks.push('saved_review_batch_position_preserves_repair_and_completion_labels');
  }

  // The demonstrated initialize repair can fail at transport without becoming
  // a fresh initial read or an accepted graph. Preserve the saved error verbatim.
  {
    const message = 'Synthetic Google initialize failed (ReadTimeout). Successful stages remain saved.';
    const f = await fixture(session({ revision: 23, status: 'error', error: message,
      investigation: { phase: 'propose', proposal_kind: 'initialize', repairs: 1,
        pending: { review: { verdict: 'revise', summary: 'A renewal requirement remains unavailable.' } },
        review_feedback: { verdict: 'revise' }, events: [] } }));
    assert.equal(await f.page.locator('#session-error-text').innerText(), message);
    assert.equal(await f.page.locator('#session-error').getAttribute('role'), 'alert');
    assert.match(await f.page.locator('#session-progress-stage').innerText(), /last saved stage: revising the initial proposed graph after review/i);
    assert.doesNotMatch(await f.page.locator('#session-error').innerText(), /reading your application/i);
    assert.equal(await f.page.locator('#retry-button').isEnabled(), true);
    await capture(f.page, 'synthetic-initial-repair-timeout');
    await f.close(); checks.push('saved_initialize_repair_timeout_keeps_stage_and_error_distinct');
  }

  // A browser wait timeout is not a recorded provider failure and never causes
  // another model request. It reads the saved state before offering recovery.
  {
    const f = await fixture(); const { page } = f;
    const pending = await prepare(page);
    await page.clock.fastForward(240100);
    await page.locator('#global-error').waitFor({ state: 'visible' });
    assert.match(await page.locator('#global-error').innerText(), /this page stopped waiting after four minutes/i);
    assert.doesNotMatch(await page.locator('#global-error').innerText(), /refresh to recover|credentials/i);
    assert.equal(await page.evaluate(id => window.fixtureRequests.find(r => r.id === id).aborted, pending.id), true);
    const reads = await page.evaluate(() => window.fixtureRequests.filter(r => r.method === 'GET' && r.path === '/api/sessions/session-a' && !r.settled).map(r => ({ id: r.id })));
    assert.ok(reads.length > 0, 'Timeout recovery must read durable state');
    for (const request of reads) await respond(page, request, session({ revision: 2 }));
    await page.waitForFunction(() => !document.getElementById('retry-button').disabled);
    await neutral(page, false);
    assert.match(await page.locator('#session-error-text').innerText(), /cannot tell whether the server is still working/i);
    assert.equal(await page.evaluate(() => window.fixtureRequests.filter(r => r.method === 'POST').length), 2);
    await f.close(); checks.push('browser_wait_timeout_reads_state_without_reload_or_model_retry');
  }

  // Unchanged saved-state polls must not collapse a review the user is reading.
  {
    const saved = session({ status: 'processing', recovery_stage: 'investigate_review' });
    const f = await fixture(saved); const { page } = f;
    await page.locator('#reviewer-tab').click();
    await page.locator('#venture-model details > summary').click();
    const detail = await page.locator('#venture-model details').elementHandle();
    const refresh = await poll(page);
    await respond(page, refresh, saved);
    assert.equal(await detail.evaluate(node => node.isConnected && node.open), true);
    assert.equal(await page.locator('#reviewer-view').isVisible(), true);
    await f.close(); checks.push('equal_revision_poll_preserves_open_reviewer_details');
  }

  // A saved error remains distinct from ordinary work in progress.
  {
    const f = await fixture(session({ status: 'error', error: 'Synthetic HTTP 429: provider request failed.', recovery_stage: 'investigate_review' }));
    const notice = f.page.locator('#session-error');
    assert.equal(await notice.getAttribute('role'), 'alert');
    assert.equal(await notice.evaluate(node => node.classList.contains('error')), true);
    assert.match(await notice.innerText(), /Synthetic HTTP 429: provider request failed/);
    assert.equal(await f.page.locator('#retry-button').isEnabled(), true);
    assert.match(await f.page.locator('#retry-button').innerText(), /retry/i);
    const colors = await notice.evaluate(node => ({ foreground: getComputedStyle(node).color, error: getComputedStyle(document.documentElement).getPropertyValue('--error').trim() }));
    const expectedColor = await f.page.evaluate(color => { const probe = document.createElement('span'); probe.style.color = color; document.body.append(probe); const value = getComputedStyle(probe).color; probe.remove(); return value; }, colors.error);
    assert.equal(colors.foreground, expectedColor, 'Actual errors retain the error color');
    await capture(f.page, 'synthetic-error-desktop');
    await f.close(); checks.push('explicit_error_is_alert_with_retry');
  }

  // Exhaustion is a saved failure, not an inference from a slow final call.
  {
    const error = 'InvalidProposal: Investigation model-call budget reached.';
    for (const startedAt of [null, '2026-10-23T11:59:00Z']) {
      const saved = session({ revision: 90, status: 'error', error, started_at: startedAt,
        recovery_stage: 'investigate_review', investigation: {
          phase: 'review', proposal_kind: 'strategy', budget: { calls: 24 }, limits: { calls: 24 },
          pending: { kind: 'strategy', bundle: { action: 'ask', candidate: { text: 'Unreviewed candidate must stay quarantined.' } } }, events: [],
        } });
      const f = await fixture(saved); const { page } = f;
      assert.equal(await page.locator('#session-error').getAttribute('role'), 'alert');
      assert.equal(await page.locator('#session-error-text').innerText(), error);
      assert.equal(await page.locator('#retry-button').isVisible(), false);
      assert.equal(await page.locator('#retry-button').isEnabled(), false);
      assert.match(await page.locator('#session-recovery-options').innerText(), /saved graph, research, and history remain available/i);
      assert.match(await page.locator('#session-recovery-options').innerText(), /new interview/i);
      assert.equal(await page.locator('#finish-button').isVisible(), !!startedAt);
      assert.equal(await page.locator('#session-recovery-options').innerText().then(text => /use Finish interview/.test(text)), !!startedAt);
      assert.equal(await page.locator('#new-session-button').isEnabled(), true);
      assert.equal(await page.locator('#open-graph-button').isEnabled(), true);
      assert.equal(await page.locator('#ready-actions').isVisible(), false);
      assert.doesNotMatch(await page.locator('#conversation').innerText(), /Retry the interrupted step|Unreviewed candidate/);
      // A stale/programmatic click must not bypass the exhausted-state guard.
      await page.locator('#retry-button').dispatchEvent('click');
      assert.equal(await page.evaluate(() => window.fixtureRequests.some(r => r.method !== 'GET')), false);
      if (!startedAt) {
        await capture(page, 'synthetic-budget-exhausted-preparation');
        await page.setViewportSize({ width: 390, height: 844 });
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true);
        await capture(page, 'synthetic-budget-exhausted-mobile');
      }
      await f.close();
    }
    checks.push('exhausted_saved_error_hides_retry_preserves_graph_and_existing_finish_scope');
  }
  {
    for (const [phase, calls] of [['review', 23], ['review_validate', 24], ['accept', 24], ['execute', 24]]) {
      const f = await fixture(session({ revision: 7, status: 'error', error: 'Synthetic interrupted saved step; retry remains possible.',
        recovery_stage: `investigate_${phase}`, investigation: { phase, budget: { calls }, limits: { calls: 24 }, events: [] } }));
      assert.equal(await f.page.locator('#retry-button').isVisible(), true);
      assert.equal(await f.page.locator('#retry-button').isEnabled(), true);
      assert.equal(await f.page.locator('#session-recovery-options').isVisible(), false);
      await f.page.locator('#retry-button').click();
      const retry = await nextRequest(f.page, 'POST', '/api/sessions/session-a/retry');
      assert.equal(retry.body.expected_revision, 7);
      await f.close();
    }
    const stillRunning = await fixture(session({ investigation: { phase: 'review', budget: { calls: 24 }, limits: { calls: 24 }, events: [] }, recovery_stage: 'investigate_review' }));
    await neutral(stillRunning.page, false);
    assert.equal(await stillRunning.page.locator('#session-recovery-options').isVisible(), false);
    await stillRunning.close();
    checks.push('other_errors_and_saved_pure_steps_keep_retry_pending_final_call_is_not_declared_exhausted');
  }

  // A late poll must not regress the accepted POST revision or its question.
  {
    const f = await fixture(); const { page } = f;
    const pending = await prepare(page);
    const stale = await poll(page);
    await respond(page, pending, session({ revision: 8, status: 'ready', recovery_stage: null }));
    await savedRevision(page, 8);
    await respond(page, stale, session({ revision: 2, recovery_stage: 'investigate_research' }));
    assert.equal(await page.locator('#save-status').textContent(), 'Saved · revision 8');
    assert.equal(await page.locator('#ready-actions').isVisible(), true);
    assert.equal(await page.locator('#session-error').isVisible(), false);
    await f.close(); checks.push('late_get_cannot_overwrite_newer_post');
  }

  // A pending old-session GET must not revive that session after a user reset.
  {
    const f = await fixture(session()); const { page } = f;
    const old = await poll(page);
    await page.locator('#new-session-button').click();
    await page.locator('#confirm-new-session').click();
    await prepare(page, session({ session_id: 'session-b', revision: 1 }));
    await respond(page, old, session({ revision: 99, status: 'ready' }));
    assert.equal(new URL(page.url()).searchParams.get('session'), 'session-b');
    assert.equal(await page.locator('#save-status').textContent(), 'Saved · revision 1');
    assert.equal(await page.evaluate(() => localStorage.getItem('aperture:current-session')), 'session-b');
    await neutral(page, true);
    await f.close(); checks.push('old_session_get_cannot_replace_new_session');
  }

  // Initial restoration is also asynchronous: a new explicit session wins.
  {
    const f = await fixture(session(), {}, true); const { page } = f;
    const old = await nextRequest(page, 'GET', '/api/sessions/session-a');
    await prepare(page, session({ session_id: 'session-b' }));
    await respond(page, old, session({ revision: 99, status: 'ready' }));
    assert.equal(new URL(page.url()).searchParams.get('session'), 'session-b');
    assert.equal(await page.locator('#save-status').textContent(), 'Saved · revision 1');
    assert.equal(await page.evaluate(() => localStorage.getItem('aperture:current-session')), 'session-b');
    await f.close(); checks.push('delayed_initial_restore_cannot_replace_new_session');
  }

  // Polling preserves an unsaved draft until its durable receipt is observed.
  {
    const question = { question_id: 'question-1', text: 'What have you actually measured?' };
    const base = session({ status: 'active', started_at: '2026-10-23T11:59:00Z', pending_question: question, recovery_stage: null });
    const f = await fixture(base); const { page } = f;
    const answer = 'Synthetic answer: effort has not been measured.';
    await page.locator('#answer').fill(answer);
    await page.locator('#send-button').click();
    const pending = await nextRequest(page, 'POST', '/api/sessions/session-a/answers');
    const reading = await poll(page);
    await respond(page, reading, { ...base, revision: 2, status: 'processing', recovery_stage: 'investigate_propose', investigation: { phase: 'propose', proposal_kind: 'update', events: [] } });
    await savedRevision(page, 2); await neutral(page, true);
    assert.equal(await page.locator('#answer').inputValue(), answer);
    const receipt = await poll(page, 'session-a', reading.id);
    const received = { ...base, revision: 3, status: 'processing', recovery_stage: 'investigate_review', transcript: [{ role: 'founder', text: answer, turn_id: 'answer-1', client_message_id: pending.body.client_message_id }] };
    await respond(page, receipt, received); await savedRevision(page, 3);
    assert.equal(await page.locator('#answer').inputValue(), '');
    assert.equal(await page.evaluate(() => localStorage.getItem('aperture:pending:session-a')), null);
    const stale = await poll(page, 'session-a', receipt.id);
    await respond(page, pending, { ...received, revision: 8, status: 'active', recovery_stage: null, pending_question: { question_id: 'question-2', text: 'What could you measure next?' } });
    await savedRevision(page, 8);
    await page.locator('#answer').fill('Unsent answer to the new question.');
    await respond(page, stale, received);
    assert.equal(await page.locator('#answer').inputValue(), 'Unsent answer to the new question.');
    assert.equal(await page.evaluate(() => localStorage.getItem('aperture:draft-question:session-a')), 'question-2');
    assert.equal(await page.evaluate(() => window.fixtureRequests.filter(r => r.method === 'POST' && r.path.endsWith('/answers')).length), 1);
    await f.close(); checks.push('answer_receipt_and_new_question_draft_survive_poll_races');
  }

  const summary = { passed: true, checks, real_api_calls: 0, provider_calls: 0, external_requests: 0 };
  if (output) fs.writeFileSync(path.join(output, 'summary.json'), JSON.stringify(summary, null, 2) + '\n', { flag: 'wx' });
  console.log(JSON.stringify(summary));
  await browser.close();
})().catch(async error => { console.error(error); if (browser) await browser.close(); process.exitCode = 1; });
