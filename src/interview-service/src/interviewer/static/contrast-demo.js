/* Optional synthetic comparison launcher. It never submits the user's proposal
 * and does not participate in interview planning or graph construction. */
(() => {
  'use strict';
  const panel = document.getElementById('contrast-demo-panel');
  if (!panel) return;
  const button = document.getElementById('run-contrast-demo-button');
  const status = document.getElementById('contrast-demo-status');
  const results = document.getElementById('contrast-demo-results');
  const params = new URL(location.href).searchParams;
  let opened = false;
  let run = null;
  const list = value => Array.isArray(value) ? value : [];
  const human = value => String(value || 'Not recorded').replaceAll('_', ' ');
  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = String(text);
    return node;
  }
  function field(container, label, value) {
    if (value === undefined || value === null || value === '') return;
    container.append(el('p', 'detail-label', label), el('p', 'contrast-copy', value));
  }
  function sessionLink(sessionId, label) {
    const link = el('a', 'button secondary contrast-session-link', label);
    const url = new URL(location.pathname, location.origin);
    url.searchParams.set('session', sessionId); url.searchParams.set('evolution', '1');
    link.href = url.href; link.target = '_blank'; link.rel = 'noopener';
    link.setAttribute('aria-label', `${label} (opens in a new tab)`);
    return link;
  }
  function render(data) {
    results.replaceChildren(); results.hidden = false;
    const heading = el('div', 'contrast-result-heading');
    heading.append(el('p', 'eyebrow', 'ONE STARTING POINT · DIFFERENT ANSWERS'),
      el('h3', '', 'Watch the investigation branch'));
    field(heading, 'Same opening question', data.baseline?.opening_question?.text);
    heading.append(el('p', 'small-copy', 'These are scripted synthetic cases. A clear adverse answer can resolve a question; an ambiguous answer can require another question. The correction sequence adds a second answer.'));
    if (data.baseline?.session_id) heading.append(sessionLink(data.baseline.session_id, 'Inspect the shared starting point'));
    results.append(heading);
    const grid = el('div', 'contrast-branches');
    list(data.branches).forEach(branch => {
      const card = el('article', 'contrast-branch'); card.dataset.branchId = branch.id;
      card.append(el('h4', '', branch.label || human(branch.id)));
      list(branch.preceding_answers).forEach(answer => field(card, 'Earlier answer in this sequence', typeof answer === 'string' ? answer : answer.text || answer.answer));
      card.append(el('p', 'detail-label', 'Answer'), el('blockquote', 'contrast-answer', branch.answer || ''));
      const badges = el('div', 'tag-row');
      badges.append(el('span', 'tag', human(branch.target_disposition)), el('span', 'tag', human(branch.coverage)));
      card.append(badges);
      field(card, 'Remaining information gaps', list(branch.remaining_gaps).join(' · ') || 'No remaining gap recorded for this question.');
      const findings = list(branch.condition_findings).map(finding => {
        if (typeof finding === 'string') return finding;
        return [finding.proposition || finding.condition_id, human(finding.status)].filter(Boolean).join(' — ');
      });
      if (findings.length) field(card, 'Recorded condition findings', findings.join('\n'));
      field(card, 'Actual next question', branch.next_question?.text || 'No next question was released.');
      field(card, 'Question focus', branch.next_question?.inquiry_target_id === branch.compared_target_id ? 'Continue investigating the same question.' : branch.next_question ? 'Move to a different investigation question.' : 'No next focus recorded.');
      card.append(sessionLink(branch.session_id, `Replay ${human(branch.id)} sequence`));
      grid.append(card);
    });
    results.append(grid);
    const checks = el('details', 'contrast-checks');
    checks.append(el('summary', '', data.passed ? 'Comparison checks passed' : 'Comparison needs review'));
    const checksList = el('ul');
    Object.entries(data.checks || {}).forEach(([name, passed]) => checksList.append(el('li', '', `${passed ? 'Passed' : 'Needs review'}: ${human(name)}`)));
    checks.append(checksList); results.append(checks);
    results.append(el('p', 'small-copy contrast-limit', 'This comparison illustrates saved-state behavior with scripted answers. Live Gemini interview quality still needs testing.'));
    const fixtureDetails = el('details', 'contrast-checks');
    fixtureDetails.append(el('summary', '', 'Fixture setup and limits'));
    const limitsList = el('ul');
    list(data.limitations).forEach(limit => limitsList.append(el('li', '', limit)));
    fixtureDetails.append(limitsList); results.append(fixtureDetails);
    const download = el('button', 'button secondary', 'Download comparison'); download.type = 'button';
    download.addEventListener('click', () => {
      const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }));
      const link = el('a'); link.href = url; link.download = `aperture-contrast-${data.demo_id}.json`;
      document.body.append(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
    results.append(download);
  }
  button.addEventListener('click', async () => {
    if (run) return;
    button.disabled = true; status.textContent = 'Preparing a shared synthetic starting point and alternative answer sequences…';
    const abort = new AbortController(); const timeout = setTimeout(() => abort.abort(), 90000);
    run = abort;
    try {
      const response = await fetch('/api/demos/contrasting-answers', { method: 'POST', headers: { Accept: 'application/json' }, signal: abort.signal });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || `Request failed (${response.status}).`);
      render(data);
      status.textContent = data.passed ? 'Comparison ready. Open a branch to inspect its recorded changes and strategy.' : 'The comparison ran, but some checks need review. Inspect the results below.';
    } catch (error) {
      status.textContent = error.name === 'AbortError' ? 'The comparison did not finish in time. Created synthetic sessions may still be saved; retrying starts a new comparison.' : `Could not run the comparison: ${error.message}`;
    } finally { clearTimeout(timeout); run = null; button.disabled = false; }
  });
  // Keep the optional launcher absent from live deployments. The API independently
  // rejects live mode before creating any fixture or invoking a provider.
  fetch('/api/health', { headers: { Accept: 'application/json' } }).then(response => {
    if (!response.ok) throw new Error('Health unavailable'); return response.json();
  }).then(health => { panel.hidden = health.mode !== 'demo' || health.contrast_demo_available !== true; }).catch(() => { panel.hidden = true; });
  window.addEventListener('aperture:session', event => {
    if (!opened && params.get('evolution') === '1' && params.get('session') === event.detail?.session_id) {
      opened = true; window.ApertureGraph?.open(document.getElementById('open-graph-button'));
    }
  });
})();
