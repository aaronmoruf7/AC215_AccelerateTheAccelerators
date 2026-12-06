// Recovery regression tests against an isolated local scripted-demo server.
// Run with DEMO_URL=http://127.0.0.1:8002. Never makes paid model calls.
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
let browser;

(async () => {
  const base = new URL(process.env.DEMO_URL || 'http://127.0.0.1:8002/');
  assert(['127.0.0.1', 'localhost', '[::1]'].includes(base.hostname), 'Recovery checks require a local server');
  const health = await fetch(new URL('/api/health', base)).then(response => response.json());
  assert.equal(health.mode, 'demo', 'Refusing to mutate a live provider session');
  assert.equal(health.reasoning_provider, 'scripted_demo');
  const checks = [];
  const out = path.resolve(process.env.RECOVERY_EVIDENCE_DIR || 'evidence/recovery-browser');
  fs.mkdirSync(out, { recursive: true });
  browser = await chromium.launch({ headless: true, ...(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {}) });
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, reducedMotion: 'reduce' });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await context.route('**/*', async route => {
    const url = new URL(route.request().url());
    if (url.origin !== base.origin) return route.abort();
    return route.continue();
  });
  const getState = sid => page.request.get(new URL(`/api/sessions/${sid}`, base).href).then(response => response.json());
  const stateVisible = status => page.waitForFunction(status => document.querySelector('#session-status').textContent === status.toUpperCase(), status);
  const readStorage = key => page.evaluate(key => localStorage.getItem(`aperture:${key}`), key);
  const answer = 'We cannot yet separate reusable work from shop-specific setup. We have no reliable engineering-hour comparison and need to measure equivalent deployments.';
  const secondAnswer = 'I do not know the reusable fraction yet. There are no time logs or comparable measurements to support a stronger claim.';

  // Interrupt before the first model-bearing request. Reservation itself must
  // already provide a durable server-generated ID that reload can recover.
  let interruptedPreparation = false;
  const interruptPreparation = async route => {
    if (!interruptedPreparation) { interruptedPreparation = true; return route.abort('failed'); }
    return route.continue();
  };
  await page.route('**/api/sessions/*/retry', interruptPreparation);
  await page.goto(new URL('/?new=1', base).href);
  await page.waitForFunction(() => !document.querySelector('#profile-select').disabled);
  await page.locator('[data-sample="industrial"]').click();
  await page.locator('#clock-mode').count().then(async count => { if (count) await page.locator('#clock-mode').selectOption('untimed'); });
  await page.locator('#prepare-button').click();
  await page.waitForFunction(() => !document.querySelector('#global-error').hidden && location.search.includes('session='));
  const sid = new URL(page.url()).searchParams.get('session');
  const reserved = await getState(sid);
  assert.equal(reserved.status, 'preparing');
  assert.equal(reserved.revision, 0);
  assert.equal(reserved.model_calls.length, 0);
  assert.equal(await readStorage('current-session'), sid);
  await page.unroute('**/api/sessions/*/retry', interruptPreparation);
  await page.reload();
  await stateVisible('preparing');
  assert.equal(await page.locator('#retry-button').isEnabled(), true);
  assert.equal(await page.locator('#retry-button').innerText(), 'Continue saved step');
  await page.locator('#retry-button').click();
  await stateVisible('ready');
  await page.locator('#start-button').click();
  await stateVisible('active');
  const initial = await getState(sid);
  checks.push({ check: 'reserved_preparation_survives_interruption', passed: true });

  // The server accepts an answer, but its response never reaches the browser.
  // Reload must acknowledge its durable ID and clear the old answer draft.
  let releaseResponse;
  let answerSaved;
  const savedPromise = new Promise(resolve => { answerSaved = resolve; });
  const holdResponse = new Promise(resolve => { releaseResponse = resolve; });
  let submitted;
  const delayAnswerResponse = async route => {
    submitted = route.request().postDataJSON();
    const response = await route.fetch();
    const saved = await response.json();
    answerSaved(saved);
    await holdResponse;
    try { await route.fulfill({ response }); } catch { /* The reload canceled the old browser request. */ }
  };
  await page.route('**/api/sessions/*/answers', delayAnswerResponse);
  await page.locator('#answer').fill(answer);
  await page.locator('#send-button').click();
  const afterFirst = await savedPromise;
  assert.equal(afterFirst.status, 'active');
  assert.notEqual(afterFirst.pending_question.question_id, initial.pending_question.question_id);
  const firstPending = JSON.parse(await readStorage(`pending:${sid}`));
  assert.equal(firstPending.client_message_id, submitted.client_message_id);
  await page.reload();
  releaseResponse();
  await page.unroute('**/api/sessions/*/answers', delayAnswerResponse);
  await stateVisible('active');
  assert.equal(await page.locator('#answer').inputValue(), '');
  assert.equal(await readStorage(`pending:${sid}`), null);
  assert.equal((await getState(sid)).transcript.filter(turn => turn.client_message_id === submitted.client_message_id).length, 1);
  checks.push({ check: 'saved_answer_response_lost_draft_reconciled', passed: true });

  // A genuinely new draft must survive cleanup of a stale receipt from an
  // older browser tab; the question binding distinguishes the two drafts.
  const newDraft = 'A separate draft for the current question, not the submitted answer.';
  await page.evaluate(({ sid, firstPending, newDraft, question }) => {
    localStorage.setItem(`aperture:pending:${sid}`, JSON.stringify(firstPending));
    localStorage.setItem(`aperture:draft:${sid}`, newDraft);
    localStorage.setItem(`aperture:draft-question:${sid}`, question);
  }, { sid, firstPending, newDraft, question: afterFirst.pending_question.question_id });
  await page.reload(); await stateVisible('active');
  assert.equal(await page.locator('#answer').inputValue(), newDraft);
  assert.equal(await readStorage(`pending:${sid}`), null);
  checks.push({ check: 'distinct_current_question_draft_preserved', passed: true });

  // A request that never reached the server is retried with the same message
  // ID, not discarded or silently assigned a fresh deduplication identity.
  const abortAnswer = route => route.abort('failed');
  await page.route('**/api/sessions/*/answers', abortAnswer);
  await page.locator('#answer').fill(secondAnswer);
  await page.locator('#send-button').click();
  await page.waitForFunction(() => !document.querySelector('#global-error').hidden && !document.querySelector('#send-button').disabled);
  const secondPending = JSON.parse(await readStorage(`pending:${sid}`));
  assert(secondPending.client_message_id);
  await page.unroute('**/api/sessions/*/answers', abortAnswer);
  await page.reload(); await stateVisible('active');
  assert.equal(await page.locator('#answer').inputValue(), secondAnswer);
  const responsePromise = page.waitForResponse(response => response.url().endsWith(`/sessions/${sid}/answers`) && response.request().method() === 'POST');
  await page.locator('#send-button').click();
  const response = await responsePromise;
  assert.equal(response.request().postDataJSON().client_message_id, secondPending.client_message_id);
  const afterSecond = await response.json();
  await page.waitForFunction(sid => !localStorage.getItem(`aperture:pending:${sid}`) && !document.querySelector('#send-button').disabled, sid);
  assert.equal(afterSecond.transcript.filter(turn => turn.client_message_id === secondPending.client_message_id).length, 1);
  checks.push({ check: 'unreceived_answer_retries_same_id_exactly_once', passed: true });

  // Restore an actual stored receipt-stage snapshot, then let ordinary GET
  // polling discover the completed state. No model result is fabricated here.
  const trace = await page.request.get(new URL(`/api/sessions/${sid}/trace`, base).href).then(response => response.json());
  const receipt = trace.revisions.find(revision => revision.status === 'processing' && revision.processing_answer?.client_message_id === secondPending.client_message_id);
  assert(receipt, 'Expected a real stored processing receipt');
  await page.evaluate(({ sid, pending }) => {
    localStorage.setItem(`aperture:pending:${sid}`, JSON.stringify(pending));
    localStorage.setItem(`aperture:draft:${sid}`, pending.answer);
    localStorage.setItem(`aperture:draft-question:${sid}`, pending.question);
  }, { sid, pending: secondPending });
  let receiptServed = false;
  const showReceipt = async route => {
    if (!receiptServed && route.request().method() === 'GET') { receiptServed = true; return route.fulfill({ json: receipt }); }
    return route.continue();
  };
  await page.route(`**/api/sessions/${sid}`, showReceipt);
  await page.reload(); await stateVisible('processing');
  assert.equal(await page.locator('#answer').inputValue(), '');
  assert.equal(await readStorage(`pending:${sid}`), null);
  assert.equal(await page.locator('#retry-button').isEnabled(), true);
  await page.locator('#reviewer-tab').click();
  assert.match(await page.locator('#decisions').innerText(), /No next question has been accepted/);
  assert.match(await page.locator('#decisions').innerText(), /Earlier saved selection/);
  await stateVisible(afterSecond.status);
  await page.unroute(`**/api/sessions/${sid}`, showReceipt);
  await page.locator('#interview-tab').click();
  assert.equal(await page.locator('#answer').inputValue(), '');
  checks.push({ check: 'receipt_before_assessment_clears_draft_and_labels_prior_decision', passed: true });

  // Preserve an unsent earlier-question draft separately, with no automatic
  // submission into the next question's composer.
  await page.evaluate(({ sid, oldQuestion }) => {
    localStorage.setItem(`aperture:draft:${sid}`, 'An unsent note from the earlier question.');
    localStorage.setItem(`aperture:draft-question:${sid}`, oldQuestion);
  }, { sid, oldQuestion: initial.pending_question.question_id });
  await page.reload(); await stateVisible(afterSecond.status);
  assert.equal(await page.locator('#answer').inputValue(), '');
  assert.equal(await page.locator('#answer-recovery-notice').isVisible(), true);
  await page.locator('#answer-recovery-notice summary').click();
  assert.match(await page.locator('#answer-recovery-notice').innerText(), /An unsent note from the earlier question/);
  checks.push({ check: 'earlier_unsent_draft_kept_out_of_next_answer', passed: true });

  // A selected target may not exist at an earlier revision in a live plan.
  // Model that API boundary while replaying real saved graph data: retaining
  // any target filter across the jump must fail this test.
  await page.locator('#open-graph-button').click();
  await page.waitForFunction(() => document.querySelector('#graph-loading').hidden && document.querySelector('#graph-dialog').dataset.asOfRevision);
  const currentRevision = Number(await page.locator('#graph-dialog').getAttribute('data-as-of-revision'));
  const target = await page.locator('#graph-target-select option').evaluateAll(options => options.find(option => option.value)?.value);
  assert(target);
  await page.locator('#graph-target-select').selectOption(target);
  await page.waitForFunction(() => document.querySelector('#graph-loading').hidden && !document.querySelector('#download-graph-button').disabled);
  let invalidHistoricalFocus = 0;
  const enforceDynamicTarget = async route => {
    const url = new URL(route.request().url());
    if (url.searchParams.has('revision') && Number(url.searchParams.get('revision')) < currentRevision && url.searchParams.has('target_id')) {
      invalidHistoricalFocus += 1;
      return route.fulfill({ status: 422, json: { detail: 'Synthetic boundary: target did not exist at this earlier revision' } });
    }
    return route.continue();
  };
  await page.route('**/api/sessions/*/evolution?*', enforceDynamicTarget);
  await page.locator('#graph-replay-prev').click();
  await page.waitForFunction(current => Number(document.querySelector('#graph-dialog').dataset.asOfRevision) < current && document.querySelector('#graph-loading').hidden, currentRevision);
  assert.equal(invalidHistoricalFocus, 0);
  assert.equal(await page.locator('#graph-target-select').inputValue(), '');
  assert.match(await page.locator('#graph-snapshot-status').innerText(), /Target focus was cleared/);
  assert.equal(await page.locator('#graph-error').isVisible(), false);
  await page.locator('#close-graph-button').click();
  checks.push({ check: 'replay_drops_target_that_may_not_exist_historically', passed: true, mocked_boundary: true });

  // Tab A's delayed acknowledgement must not delete a newer draft or pending
  // submission written by tab B for the next question in shared localStorage.
  let releaseTabA;
  let tabAAnswerSaved;
  const tabASaved = new Promise(resolve => { tabAAnswerSaved = resolve; });
  const tabAHeld = new Promise(resolve => { releaseTabA = resolve; });
  const delayTabA = async route => {
    const response = await route.fetch();
    tabAAnswerSaved(await response.json());
    await tabAHeld;
    await route.fulfill({ response });
  };
  await page.route('**/api/sessions/*/answers', delayTabA);
  await page.locator('#answer').fill('We still cannot quantify that. We need comparable effort logs before making a claim about reuse.');
  await page.locator('#send-button').click();
  const afterThird = await tabASaved;
  assert.equal(afterThird.status, 'active');
  const tabB = await context.newPage();
  tabB.on('pageerror', error => errors.push(error.message));
  await tabB.goto(new URL(`/?session=${sid}`, base).href);
  await tabB.waitForFunction(() => document.querySelector('#session-status').textContent === 'ACTIVE');
  const newerDraft = 'Tab B has a distinct draft for the newly released question. Keep this after tab A receives its older acknowledgement.';
  await tabB.locator('#answer').fill(newerDraft);
  await tabB.route('**/api/sessions/*/answers', route => route.abort('failed'));
  await tabB.locator('#send-button').click();
  await tabB.waitForFunction(() => !document.querySelector('#global-error').hidden && !document.querySelector('#send-button').disabled);
  const newerPending = JSON.parse(await readStorage(`pending:${sid}`));
  assert.equal(newerPending.question, afterThird.pending_question.question_id);
  assert.equal(await readStorage(`draft:${sid}`), newerDraft);
  releaseTabA();
  await page.waitForFunction(revision => document.querySelector('#save-status').textContent.includes(`revision ${revision}`) && !document.querySelector('#send-button').disabled, afterThird.revision);
  await page.unroute('**/api/sessions/*/answers', delayTabA);
  assert.equal(await page.locator('#answer').inputValue(), '');
  assert.equal(await readStorage(`draft:${sid}`), newerDraft);
  assert.equal(await readStorage(`draft-question:${sid}`), afterThird.pending_question.question_id);
  assert.equal(JSON.parse(await readStorage(`pending:${sid}`)).client_message_id, newerPending.client_message_id);
  await tabB.reload();
  await tabB.waitForFunction(() => document.querySelector('#session-status').textContent === 'ACTIVE');
  assert.equal(await tabB.locator('#answer').inputValue(), newerDraft);
  assert.equal(JSON.parse(await readStorage(`pending:${sid}`)).client_message_id, newerPending.client_message_id);
  assert.equal((await getState(sid)).transcript.filter(turn => turn.client_message_id === newerPending.client_message_id).length, 0);
  await tabB.close();
  checks.push({ check: 'older_tab_ack_preserves_newer_tab_draft_and_pending_id', passed: true });

  // Providers return persisted error states with HTTP 200. This UI-only
  // failure injection checks honest announcements, not provider semantics.
  const savedError = { ...afterThird, status: 'error', error: 'Synthetic provider interruption; no external call was made.' };
  const errorRetry = route => route.fulfill({ json: savedError });
  const errorGet = route => route.fulfill({ json: savedError });
  await page.route(`**/api/sessions/${sid}`, errorGet);
  await page.route(`**/api/sessions/${sid}/retry`, errorRetry);
  await page.reload(); await stateVisible('error');
  await page.locator('#retry-button').click();
  await page.waitForFunction(() => !document.querySelector('#retry-button').disabled);
  assert.match(await page.locator('#global-status').innerText(), /needs another attempt/);
  assert.doesNotMatch(await page.locator('#global-status').innerText(), /question is ready|interview is prepared/);
  await page.locator('#reviewer-tab').click();
  assert.match(await page.locator('#decisions').innerText(), /Earlier saved selection/);
  checks.push({ check: 'http_200_saved_error_is_not_announced_ready', passed: true, mocked_saved_error: true });

  // A real saved processing stage schedules a poll. Hold that poll's completed
  // response until after New interview; it must not reopen the discarded view
  // or replace the user's new application draft and current-session pointer.
  await page.unroute(`**/api/sessions/${sid}`, errorGet);
  await page.unroute(`**/api/sessions/${sid}/retry`, errorRetry);
  let firstRecoveryRead = true;
  let releaseOldPoll;
  let oldPollStarted;
  const oldPollHeld = new Promise(resolve => { releaseOldPoll = resolve; });
  const oldPollRequested = new Promise(resolve => { oldPollStarted = resolve; });
  const delayOldPoll = async route => {
    if (firstRecoveryRead) { firstRecoveryRead = false; return route.fulfill({ json: receipt }); }
    const response = await route.fetch();
    oldPollStarted();
    await oldPollHeld;
    return route.fulfill({ response });
  };
  await page.route(`**/api/sessions/${sid}`, delayOldPoll);
  await page.reload(); await stateVisible('processing');
  await oldPollRequested;
  await page.locator('#new-session-button').click();
  await page.locator('#confirm-new-session').click();
  await page.locator('#setup-view').waitFor({ state: 'visible' });
  const newApplication = 'A fresh synthetic application draft after leaving the earlier interview.';
  await page.locator('#application').fill(newApplication);
  const lateResponse = page.waitForResponse(response => new URL(response.url()).pathname === `/api/sessions/${sid}` && response.request().method() === 'GET');
  releaseOldPoll();
  await (await lateResponse).finished();
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  assert.equal(await page.locator('#setup-view').isVisible(), true);
  assert.equal(new URL(page.url()).searchParams.get('session'), null);
  assert.equal(await readStorage('current-session'), null);
  assert.equal(await page.locator('#application').inputValue(), newApplication);
  await page.unroute(`**/api/sessions/${sid}`, delayOldPoll);
  checks.push({ check: 'delayed_poll_cannot_restore_session_after_new_interview', passed: true });
  assert.deepEqual(errors, []);
  const result = { passed: true, mode: health.mode, paid_llm_calls: 0, session_id: sid, checks, browser_errors: errors };
  fs.writeFileSync(path.join(out, 'verification.json'), JSON.stringify(result, null, 2));
  console.log(JSON.stringify(result, null, 2));
  await browser.close();
})().catch(async error => { console.error(error); if (browser) await browser.close(); process.exitCode = 1; });
