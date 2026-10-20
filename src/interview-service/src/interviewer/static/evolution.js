/* Presentation and replay controls for immutable, server-projected evolution.
 * This module never fetches, mutates an interview, or invents a decision. */
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const list = (value) => Array.isArray(value) ? value : [];
  const human = (value) => String(value ?? '').replaceAll('_', ' ');
  const printable = (value) => value === undefined ? 'Not recorded' : value === null ? 'null' : typeof value === 'object' ? JSON.stringify(value, null, 2) : String(value);
  const state = { data: null, actions: null, playing: false, timer: null, token: 0, busy: false };
  function el(tag, cls, value) { const node = document.createElement(tag); if (cls) node.className = cls; if (value !== undefined) node.textContent = printable(value); return node; }
  function field(parent, label, value) { if (value === undefined || value === null || value === '' || (Array.isArray(value) && !value.length)) return; parent.append(el('p', 'detail-label', label)); if (Array.isArray(value)) { const ul = el('ul', 'evolution-list'); value.forEach((item) => ul.append(el('li', '', item))); parent.append(ul); } else parent.append(el('p', 'detail-copy', value)); }
  function raw(label, record) { const d = el('details', 'evolution-raw'); d.append(el('summary', '', label), el('pre', '', JSON.stringify(record, null, 2))); return d; }
  function targetAxes(axes, target = {}, conditions = [], claims = null) {
    const root = el('dl', 'target-axes'); root.dataset.targetId = target.target_id || axes?.target_id || '';
    const superseded = new Set(list(claims).flatMap(claim => list(claim.supersedes))), current = new Set(list(claims).map(claim => claim.claim_id).filter(id => !superseded.has(id)));
    const currentLinks = ids => Array.isArray(claims) ? list(ids).length > 0 && list(ids).every(id => current.has(id)) : null;
    const evidence = axes?.evidence || { coverage: target.coverage, requirements: list(target.resolution_contract?.information_requirements).map(r => ({ ...r, evidence_current: currentLinks(r.linked_claim_ids) })) };
    const conditionIds = new Set([...list(target.condition_ids), ...list(evidence.requirements).flatMap(r => list(r.condition_ids))]);
    const findings = axes?.business_finding?.conditions || list(conditions).filter(c => conditionIds.has(c.condition_id)).map(c => ({ ...c, evidence_current: currentLinks(c.claim_ids) }));
    const attention = axes?.interview_attention || { disposition: target.disposition, reason: target.disposition_reason };
    const row = (axis, label, summary, note) => { const group = el('div', 'target-axis'); group.dataset.axis = axis; group.append(el('dt', '', label)); const value = el('dd'); value.append(el('p', 'axis-value', summary)); if (note) value.append(el('p', 'axis-note', note)); group.append(value); root.append(group); return value; };
    const coverageLabels = { captured: 'Information captured', partial: 'Partial information', unavailable: 'Information unavailable', unexplored: 'Not yet explored', not_applicable: 'Not applicable' };
    const coverages = [...new Set(list(evidence.requirements).map(r => r.coverage === 'captured' && r.evidence_current === false ? 'Recorded captured; evidence links need review' : coverageLabels[r.coverage || 'unexplored'] || human(r.coverage)))];
    row('evidence', 'Evidence coverage', coverages.length ? coverages.join(' · ') : 'No requirement evidence recorded', 'Recorded target coverage: ' + human(evidence.coverage || 'unexplored') + '. Missing information remains unresolved when attention moves on.');
    const directions = [...new Set(findings.map(c => c.status === 'unknown' ? 'Unknown proposition' : c.evidence_current === false ? `Recorded ${human(c.status)}; evidence links need review` : `${human(c.status)} proposition`))];
    row('finding', 'Business finding', directions.length ? directions.join(' · ') : 'No business finding recorded', 'These are proposition-level interpretations. Unknown is not negative evidence.');
    const label = { active: 'Continue investigating', closed_for_now: 'Move on for now', parked: 'Parked; attention moved on' }[attention.disposition] || human(attention.disposition || 'not recorded');
    row('attention', 'Interview attention / action', label, attention.reason || 'No attention decision reason recorded.');
    return root;
  }
  function reviewChecks(parent, checks, obligations, { pending = false, legacy = false } = {}) {
    checks = list(checks); obligations = list(obligations);
    if (!checks.length && !obligations.length) { if (legacy) parent.append(el('p', 'axis-note', 'Legacy review: individual obligation checks were not recorded.')); return; }
    const group = el('details', 'investigation-obligations'); group.append(el('summary', '', `${pending ? 'Pending review obligations' : 'Consequential review checks'} · ${Math.max(checks.length, obligations.length)}`));
    const rows = obligations.map(obligation => ({ obligation, check: checks.find(check => check.obligation_id === obligation.obligation_id) }));
    checks.filter(check => !obligations.some(obligation => obligation.obligation_id === check.obligation_id)).forEach(check => rows.push({ obligation: null, check }));
    rows.forEach(({ obligation, check }) => {
      const item = el('article', 'investigation-check'); item.dataset.obligationId = obligation?.obligation_id || check.obligation_id; item.dataset.verdict = check?.verdict || 'pending';
      item.append(el('h5', '', human(obligation?.kind || 'Saved review check')));
      field(item, 'Review assertion', obligation?.review_question);
      field(item, 'Record under review', obligation?.record_id); field(item, 'Recorded field', obligation?.field_path);
      if (obligation) { field(item, 'Before', obligation.before === null ? 'Not present' : obligation.before); field(item, 'After', obligation.after === null ? 'Not present' : obligation.after); }
      field(item, 'Review verdict', check ? human(check.verdict) : 'Pending; no review verdict recorded');
      field(item, 'Evidence sufficiency', check ? human(check.evidence_sufficiency || 'not_assessed') : 'Not assessed');
      field(item, 'Why this verdict', check?.explanation); field(item, 'Remaining evidence gap', check?.remaining_gap || (check ? 'No remaining-gap statement recorded.' : 'Awaiting review.'));
      field(item, 'Correction resolution', check?.correction_resolution);
      const evidence = list(obligation?.evidence), cited = list(check?.evidence_ids), displayed = pending ? evidence : evidence.filter(claim => cited.includes(claim.claim_id));
      if (cited.length) field(item, 'Cited evidence IDs', cited);
      displayed.forEach(claim => { const quote = el('div', 'investigation-check-evidence'); quote.append(el('p', 'claim-source', `${claim.claim_id} · ${claim.active === false ? 'Superseded; historical evidence' : 'Attributed evidence'}`), el('blockquote', 'claim-quote', claim.quote || claim.exact_quote || 'No exact quote recorded.')); field(quote, 'Source / provenance', [claim.source_id, claim.source_type, claim.provenance].filter(Boolean)); item.append(quote); });
      if (!displayed.length) item.append(el('p', 'axis-note', 'No exact applicant quote is linked in this check. Public context and a review pass do not supply missing applicant evidence.'));
      if (obligation?.trigger_claim_ids?.length) field(item, 'Correction / change triggers', obligation.trigger_claim_ids);
      field(item, 'Related records', obligation?.related_record_ids);
      item.append(raw('Exact obligation and check', { obligation, check: check || null })); group.append(item);
    }); parent.append(group);
  }
  function savedTargetDimensions(parent) {
    const axes = list(state.data.target_axes); if (!axes.length) return;
    const details = el('details', 'evolution-target-dimensions'); details.append(el('summary', '', 'Accepted target dimensions at this revision'));
    axes.forEach(axis => { const article = el('article'); article.append(el('h4', '', axis.question || axis.target_id), targetAxes(axis)); field(article, 'Remaining evidence gaps', axis.evidence?.remaining_gaps); details.append(article); });
    parent.append(details);
  }
  function sourceAssessmentRecord(review, events) {
    const assessment = review.data?.requirement_assessment;
    if (!assessment) return null;
    return [...list(events)].reverse().find(event => event.kind === 'requirement_assessment'
      && event.cycle === review.cycle && event.revision <= review.revision
      && JSON.stringify(event.data?.assessment) === JSON.stringify(assessment)) || null;
  }
  function requirementAssessment(parent, assessment, { request = null, status = null, validationIssues = [] } = {}) {
    if (!assessment) return;
    const rows = list(assessment.requirements), group = el('details', 'requirement-assessment');
    group.append(el('summary', '', `Source-only requirement assessment · model judgment · ${rows.length} requirements`));
    group.append(el('p', 'axis-note', 'This model judgment compares supplied source material with the information need. It is separate from the broader proposal review and the decision to move on. Validation checks completeness and citation scope, not whether the judgment is true.'));
    field(group, 'Saved validation status', status ? human(status) : 'No validation outcome attached to this record');
    list(validationIssues).forEach(issue => { const item = el('article', 'investigation-review-issue'); field(item, 'Validation issue', issue.issue); field(item, 'Required change', issue.required_change); group.append(item); });
    rows.forEach(row => {
      const item = el('article', 'requirement-assessment-row'); item.dataset.requirementId = row.requirement_id;
      const requirement = list(request?.requirements).find(value => value.requirement_id === row.requirement_id);
      item.append(el('h5', '', requirement?.information_need || row.requirement_id));
      field(item, 'Model evidence-sufficiency judgment', human(row.sufficiency));
      field(item, 'Required observation', row.required_observation); field(item, 'Observed source evidence', row.observed_evidence);
      field(item, 'Remaining gap', row.remaining_gap || 'No remaining gap stated by this model judgment.');
      const sources = el('details', 'requirement-assessment-sources'); sources.append(el('summary', '', 'Inspect exact cited evidence and source context'));
      const cited = list(row.evidence_ids), evidence = list(request?.evidence);
      cited.forEach(id => {
        const claim = evidence.find(claim => claim.claim_id === id);
        if (claim) { const quote = el('article', 'investigation-check-evidence'); quote.append(el('p', 'claim-source', `${id} · ${claim.active === false ? 'Superseded history' : 'Attributed source report'}`), el('blockquote', 'claim-quote', claim.quote || 'No exact quote saved.')); field(quote, 'Source / provenance', [claim.source_id, claim.source_type, claim.provenance].filter(Boolean)); sources.append(quote); }
        else sources.append(el('p', 'axis-note', `${id}: exact source record is not attached to this historical assessment.`));
      });
      if (!cited.length) sources.append(el('p', 'axis-note', 'No applicant evidence IDs were cited by this judgment.'));
      if (request?.source_materials) {
        const material = el('details', 'requirement-assessment-materials'); material.append(el('summary', '', 'Original material available to the assessor'));
        material.append(el('p', 'axis-note', 'Available context is not automatically evidence for this requirement.'));
        Object.entries(request.source_materials).forEach(([kind, record]) => { if (!record?.text) return; material.append(el('p', 'detail-label', `${human(kind)} · ${record.source_id || ''}`), el('blockquote', 'claim-quote', record.text)); }); sources.append(material);
      }
      item.append(sources); group.append(item);
    });
    if (!rows.length) group.append(el('p', 'axis-note', 'No individual requirement judgments were saved.'));
    group.append(raw('Exact saved source assessment and input', { assessment, request, status, validation_issues: validationIssues })); parent.append(group);
  }
  function recordButton(kind, id, label, fallback) { const button = el('button', 'graph-reference-button', label); button.type = 'button'; button.dataset.recordId = id; button.addEventListener('click', () => state.actions?.selectRecord(kind, id, fallback)); return button; }
  function safeResearchLink(value, label) {
    if (typeof value !== 'string') return null;
    try { const url = new URL(value); if (!['https:', 'http:'].includes(url.protocol)) return null; const link = el('a', 'investigation-source-link', label || url.hostname); link.href = url.href; link.target = '_blank'; link.rel = 'noopener noreferrer'; return link; } catch { return null; }
  }
  function investigationReferences(parent, label, ids) {
    if (!list(ids).length) return;
    parent.append(el('p', 'detail-label', label));
    list(ids).forEach(id => { const node = list(state.data.graph?.nodes).find(node => node.id === id); parent.append(node ? recordButton('node', id, node.label, node) : el('code', 'investigation-reference', id)); });
  }
  function searchEntryPoint(parent, html) {
    if (typeof html !== 'string' || !html.trim()) return;
    // Parse in an inert document, retain display markup only, and isolate even
    // that markup in an opaque-origin frame. Never place external HTML in the app.
    const template = document.createElement('template'); template.innerHTML = html;
    const allowed = new Set(['DIV', 'SPAN', 'P', 'A', 'STYLE', 'B', 'STRONG', 'I', 'EM', 'UL', 'OL', 'LI', 'BR', 'SMALL']);
    const links = new Map();
    [...template.content.querySelectorAll('*')].forEach(node => {
      if (!allowed.has(node.tagName)) { node.remove(); return; }
      const href = node.tagName === 'A' ? safeResearchLink(node.getAttribute('href'), node.textContent.trim()) : null;
      [...node.attributes].forEach(attribute => { if (!['class', 'style', 'aria-label', 'role', 'dir'].includes(attribute.name)) node.removeAttribute(attribute.name); });
      if (href) { links.set(href.href, href); node.setAttribute('href', href.href); node.setAttribute('target', '_blank'); node.setAttribute('rel', 'noopener noreferrer'); }
    });
    const details = el('details', 'investigation-search-entrypoint'); details.append(el('summary', '', 'Search suggestions returned with this research'));
    const frame = el('iframe', 'investigation-search-frame'); frame.title = 'Saved search suggestions, isolated from the interview'; frame.setAttribute('sandbox', ''); frame.referrerPolicy = 'no-referrer'; frame.loading = 'lazy';
    frame.srcdoc = '<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'none\'; style-src \'unsafe-inline\'; img-src \'none\'; font-src \'none\'; frame-src \'none\'; form-action \'none\'; base-uri \'none\'"><style>body{margin:8px;overflow-wrap:anywhere;font:13px/1.5 sans-serif}*{max-width:100%;box-sizing:border-box}</style></head><body>' + template.innerHTML + '</body></html>';
    details.append(frame);
    if (links.size) { details.append(el('p', 'detail-label', 'Open a saved search suggestion')); links.forEach(link => details.append(link)); }
    parent.append(details);
  }
  function renderResearch(parent, research) {
    const card = el('section', 'investigation-research'); card.dataset.researchId = research.research_id || '';
    card.append(el('p', 'investigation-provenance', 'PUBLIC RESEARCH · CONTEXT, NOT FOUNDER EVIDENCE'));
    field(card, 'Research query', research.query);
    card.append(el('p', 'investigation-grounding', `Recorded grounding: ${human(research.grounding_status || 'not recorded')}`));
    field(card, 'Research summary', research.summary); field(card, 'Retrieved at', research.retrieved_at);
    const sources = list(research.sources);
    list(research.findings).forEach(finding => {
      const row = el('article', 'investigation-finding'); row.append(el('p', 'detail-copy', finding.text));
      list(finding.source_ids).forEach(id => { const source = sources.find(source => source.source_id === id); const link = safeResearchLink(source?.url, source?.title || id); row.append(link || el('code', 'investigation-reference', id)); });
      card.append(row);
    });
    if (sources.length) {
      card.append(el('p', 'detail-label', 'Saved public sources'));
      sources.forEach(source => { const row = el('div', 'investigation-source'); row.append(safeResearchLink(source.url, source.title || source.source_id) || el('span', '', source.title || source.source_id || 'Source URL unavailable')); row.append(el('span', 'claim-source', source.source_id || '')); card.append(row); });
    } else card.append(el('p', 'investigation-warning', 'No source links were saved. Treat this research as ungrounded context.'));
    field(card, 'Search queries', research.search_queries); field(card, 'Research limits', research.limitations);
    searchEntryPoint(card, research.search_entry_point_html); card.append(raw('Exact saved research record', research)); parent.append(card);
  }
  function renderInvestigation(parent) {
    const investigation = state.data.investigation;
    if (!investigation) return;
    const panel = el('section', 'investigation-loop'); panel.id = 'graph-investigation-loop';
    panel.append(el('h4', '', 'Research and review trail'));
    const phase = el('p', 'investigation-phase', `Saved phase: ${human(investigation.phase || 'not recorded')} · cycle ${investigation.cycle ?? '—'} · revision ${investigation.as_of_revision ?? state.data.as_of_revision}`); phase.id = 'graph-investigation-phase'; panel.append(phase);
    panel.append(el('p', 'investigation-provenance', 'Public context can guide investigation. Proposals and reviews remain provisional until accepted; the graph shows saved accepted records.'));
    if (investigation.pending) { const pending = el('details', 'investigation-pending'); pending.append(el('summary', '', `Pending ${human(investigation.pending.action || investigation.pending.kind || investigation.pending.stage || 'saved step')}`)); requirementAssessment(pending, investigation.pending.requirement_assessment, { request: investigation.pending.requirement_evidence_request }); reviewChecks(pending, investigation.pending.review?.checks, investigation.pending.review_obligations, { pending: true }); pending.append(raw('Saved pending step', investigation.pending)); panel.append(pending); }
    const research = list(investigation.research), shown = new Set(), events = list(investigation.events);
    const labels = { strategy: 'Action selected', research: 'Public research', retrieval: 'Context retrieval', proposal: 'Proposal', review: 'Broader proposal review', requirement_assessment: 'Source-only requirement assessment', accepted: 'Accepted update', budget: 'Budget decision' };
    events.forEach((event, index) => {
      const data = event.data || {}; const details = el('details', `investigation-event investigation-${event.kind || 'record'}`); details.dataset.eventId = event.event_id || `${index}`; details.open = index === events.length - 1;
      details.append(el('summary', '', `r${event.revision ?? '—'} · ${labels[event.kind] || human(event.kind)}${data.action ? ` · ${human(data.action)}` : data.verdict ? ` · ${human(data.verdict)}` : ''}`));
      details.append(el('p', 'claim-source', `Cycle ${event.cycle ?? '—'}${event.timestamp ? ` · ${event.timestamp}` : ''}`));
      field(details, 'Recorded rationale', data.rationale); field(details, 'Summary', data.summary);
      field(details, 'Expected information', data.expected_information); field(details, 'Query', data.query);
      investigationReferences(details, 'Linked targets', data.target_ids); investigationReferences(details, 'Linked conditions', data.condition_ids);
      if (data.candidate) { field(details, 'Proposed question', data.candidate.text); field(details, 'Answer distinction', data.candidate.answer_distinction); }
      list(data.alternatives).forEach(alternative => { const row = el('div', 'investigation-alternative'); field(row, 'Recorded alternative', typeof alternative === 'string' ? alternative : alternative.action || alternative.text); if (typeof alternative === 'object') { field(row, 'Rationale', alternative.rationale); field(row, 'Why not chosen', alternative.reason || alternative.why_not_selected); } details.append(row); });
      list(data.issues).forEach(issue => { const row = el('article', 'investigation-review-issue'); investigationReferences(row, 'Record requiring revision', [issue.record_id].filter(Boolean)); field(row, 'Review issue', issue.issue); field(row, 'Required change', issue.required_change); details.append(row); });
      list(data.supports).forEach(support => { const row = el('article', 'investigation-review-support'); investigationReferences(row, 'Reviewed record', [support.record_id].filter(Boolean)); field(row, 'Recorded support explanation', support.explanation); investigationReferences(row, 'Cited evidence', support.evidence_ids); details.append(row); });
      if (event.kind === 'requirement_assessment') requirementAssessment(details, data.assessment, { request: data.request, status: data.status, validationIssues: data.validation_issues });
      if (event.kind === 'review') {
        const source = sourceAssessmentRecord(event, events);
        requirementAssessment(details, data.requirement_assessment, { request: source?.data?.request, status: source?.data?.status, validationIssues: source?.data?.validation_issues });
        reviewChecks(details, data.checks, data.obligations, { legacy: true });
      }
      const result = data.research || (data.research_id ? research.find(item => item.research_id === data.research_id) || (data.sources ? data : null) : event.kind === 'research' && data.sources ? data : null);
      if (result) { renderResearch(details, result); if (result.research_id) shown.add(result.research_id); }
      details.append(raw('Exact saved event', event)); panel.append(details);
    });
    research.filter(item => !shown.has(item.research_id)).forEach(item => { const details = el('details', 'investigation-event'); details.dataset.researchId = item.research_id || ''; details.append(el('summary', '', `Saved public research · ${item.query || item.research_id || 'Context query'}`)); renderResearch(details, item); panel.append(details); });
    if (!events.length && !research.length) panel.append(el('p', 'empty-copy', 'No investigation events have been saved at this revision.'));
    if (investigation.review_feedback) panel.append(raw('Pending review feedback', investigation.review_feedback));
    if (investigation.budget) panel.append(raw('Saved investigation budget', investigation.budget));
    parent.append(panel);
  }
  function milestones() { return list(state.data?.timeline).filter((step) => $('graph-detailed-toggle').checked || step.milestone); }
  function currentIndex(steps) { return steps.findIndex((step) => Number(step.revision) === Number(state.data?.as_of_revision)); }
  function neighbors() {
    const steps = milestones(), revision = Number(state.data?.as_of_revision ?? -1);
    return { previous: [...steps].reverse().find((step) => step.revision < revision), next: steps.find((step) => step.revision > revision), steps };
  }
  function updateControls() {
    const { previous, next, steps } = neighbors();
    $('graph-replay-prev').disabled = state.busy || !previous;
    $('graph-replay-next').disabled = state.busy || !next;
    $('graph-replay-play').disabled = !state.playing && (state.busy || steps.length < 2);
    $('graph-replay-play').textContent = state.playing ? 'Pause replay' : 'Play replay';
    $('graph-replay-play').setAttribute('aria-pressed', String(state.playing));
    const select = $('graph-milestone-select');
    select.replaceChildren();
    if (!steps.length) { const option = el('option', '', 'No saved milestones yet'); option.value = ''; select.append(option); }
    steps.forEach((step) => { const answer = step.answer_count === undefined ? '' : step.answer_count > 0 ? ` · after answer ${step.answer_count}` : ' · before the first answer'; const option = el('option', '', `r${step.revision} · ${step.label || human(step.stage || step.status)}${answer}`); option.value = String(step.revision); select.append(option); });
    const exact = state.data?.as_of_revision;
    if (exact !== undefined && currentIndex(steps) < 0) { const current = list(state.data?.timeline).find((step) => step.revision === exact); const option = el('option', '', `${current?.label || `Revision ${exact}`} · detailed stage`); option.value = String(exact); select.append(option); }
    if (exact !== undefined) select.value = String(exact);
    select.disabled = state.busy || !state.data;
    const step = list(state.data?.timeline).find((item) => item.revision === exact);
    const mode = state.playing ? 'Replaying saved milestones.' : $('graph-follow-toggle').checked ? 'Following latest accepted saves, refreshed every two seconds while visible.' : 'History is pinned. Select Follow latest saved state to return to the live view.';
    $('graph-evolution-status').textContent = `${mode}${step ? ` ${step.label || human(step.stage)}.` : ''} No answers or decisions are generated by playback.`;
  }
  function pause() { state.playing = false; state.token += 1; clearTimeout(state.timer); state.timer = null; updateControls(); }
  async function go(revision, replay = false) {
    if (!replay) pause();
    $('graph-follow-toggle').checked = false;
    state.actions?.follow(false);
    state.busy = true; updateControls();
    try { await state.actions?.navigate(String(revision), { replay }); }
    finally { state.busy = false; updateControls(); }
  }
  function schedule(token) {
    clearTimeout(state.timer);
    if (!state.playing || token !== state.token || document.hidden || !$('graph-dialog').open) return;
    if (!neighbors().next) { pause(); return; }
    state.timer = setTimeout(async () => {
      if (!state.playing || token !== state.token) return;
      const next = neighbors().next;
      if (!next) { pause(); return; }
      await go(next.revision, true);
      if (state.playing && token === state.token) schedule(token);
    }, 2800);
  }
  async function play() {
    if (state.playing) { pause(); return; }
    state.playing = true; const token = ++state.token;
    $('graph-follow-toggle').checked = false; state.actions?.follow(false);
    const { next, steps } = neighbors();
    if (!next && steps.length) await go(steps[0].revision, true);
    updateControls(); schedule(token);
  }
  function renderStrategy() {
    const root = $('graph-strategy-content'); root.replaceChildren();
    const strategy = state.data.strategy || {}, graph = state.data.graph || {}, selected = strategy.selected;
    const status = strategy.status || 'unavailable'; root.dataset.strategyStatus = status;
    $('graph-strategy-title').textContent = status === 'prepared' ? 'The opening inquiry' : status === 'finished' ? 'Why the investigation stopped' : ['pending', 'error'].includes(status) ? 'Next strategy is not yet accepted' : 'What the next question can resolve';
    const stateLine = el('p', `evolution-strategy-state state-${status}`, human(status)); root.append(stateLine);
    root.append(el('p', 'evolution-strategy-note', 'Strategy applies to the whole selected revision, including when the graph is focused on another target.'));
    if (['pending', 'error', 'unavailable'].includes(status)) {
      const message = status === 'pending' ? 'The next strategy has not been saved yet. Evidence shown here is accepted state; no next question is predicted.' : status === 'error' ? 'This step stopped before a new strategy was accepted. The saved evidence remains available.' : 'No question-selection record is available in this saved revision.';
      root.append(el('p', 'detail-copy', message)); field(root, 'Recorded error', strategy.error);
      if (strategy.pending_question?.text) field(root, 'Earlier question in this cycle', strategy.pending_question.text);
      savedTargetDimensions(root);
      renderInvestigation(root);
      return;
    }
    if (status === 'finished') {
      field(root, 'Recorded stop reason', human(strategy.stop_reason || 'Not recorded'));
      root.append(el('p', 'detail-copy', 'The interview has finished. Unresolved targets remain visible; finishing does not establish favorable evidence.'));
    }
    if (selected && selected.action !== 'finish') {
      if (strategy.selected_is_next_question === false) root.append(el('p', 'evolution-strategy-note', 'Selection recorded before stopping; this is not a next question to ask.'));
      root.append(el('p', 'evolution-selected-question', selected.text || strategy.pending_question?.text || strategy.prepared_question?.text || 'Question text is not recorded.'));
      field(root, 'Why this question', selected.rationale);
      field(root, 'Which answers could change the investigation', selected.answer_distinction);
      const target = list(graph.nodes).find((node) => node.id === selected.inquiry_target_id) || (strategy.target ? { id: strategy.target.target_id, kind: 'target', label: strategy.target.case_specific_question, record: strategy.target } : null);
      if (selected.inquiry_target_id) root.append(recordButton('node', selected.inquiry_target_id, `Linked inquiry: ${target?.label || selected.inquiry_target_id}`, target));
      if (target?.record) root.append(targetAxes(list(state.data.target_axes).find(axis => axis.target_id === selected.inquiry_target_id), target.record, list(graph.nodes).filter(node => node.kind === 'condition').map(node => node.record)));
      const gaps = target?.record?.remaining_gaps;
      if (gaps?.length) field(root, 'Recorded gaps', gaps);
      const requirements = list(strategy.requirements || target?.record?.resolution_contract?.information_requirements).filter((r) => list(selected.requirement_ids).includes(r.requirement_id));
      requirements.forEach((requirement) => field(root, `${human(requirement.coverage)} information need`, requirement.information_need));
    } else if (selected?.action === 'finish') field(root, 'Recorded finish rationale', selected.rationale);
    if (strategy.decision?.reason) field(root, 'Selection record', strategy.decision.reason);
    if (strategy.awaiting_answer) root.append(el('p', 'evolution-strategy-note', 'This released question is waiting for a founder answer.'));
    const candidates = list(strategy.candidates);
    if (candidates.length) {
      const alternatives = el('details', 'evolution-alternatives'); alternatives.append(el('summary', '', `Selection and alternatives · ${candidates.length} recorded candidates`));
      candidates.forEach((candidate) => {
        const selection = candidate.selection || {}, card = el('article', 'evolution-candidate'); card.dataset.candidateId = candidate.candidate_id;
        const chosen = selection.selected || candidate.candidate_id === selected?.candidate_id;
        card.append(el('p', 'detail-label', `${chosen ? 'Selected' : 'Alternative'}${selection.feasible_rank ? ` · feasible rank ${selection.feasible_rank}` : ''} · ${human(selection.status || candidate.action)}`), el('p', 'detail-copy', candidate.text || candidate.rationale || human(candidate.action)));
        field(card, 'Recorded rationale', candidate.rationale); field(card, 'Answer distinction', candidate.answer_distinction);
        field(card, 'Why not selected', selection.why_not_selected);
        const ranks = ['mandate_relevance', 'discrimination', 'answerability', 'burden'].filter((key) => candidate[key] !== undefined).map((key) => `${human(key)}: ${candidate[key]}`);
        if (ranks.length) card.append(el('p', 'evolution-rank-labels', `Recorded planning labels · ${ranks.join(' · ')}`));
        card.append(raw(strategy.selection_policy?.basis === 'recorded_model_selection' ? 'Exact recorded candidate' : 'Exact candidate and ranking', candidate)); alternatives.append(card);
      });
      if (strategy.selection_policy) { const policy = strategy.selection_policy; field(alternatives, 'Recorded selector ordering', policy.ordering); field(alternatives, 'Selection rules', policy.rules); field(alternatives, 'Limits', policy.limits); }
      root.append(alternatives);
    }
    if (list(strategy.limits).length) field(root, 'Strategy limits', strategy.limits);
    savedTargetDimensions(root);
    renderInvestigation(root);
  }
  function valueAt(record, path) { return String(path).split('.').reduce((value, key) => value === undefined || value === null ? undefined : value[key], record); }
  function renderChanges() {
    const changes = state.data.changes || {}, root = $('graph-change-list'); root.replaceChildren();
    const records = new Map();
    [...list(changes.removed_nodes), ...list(changes.changed_nodes).map((row) => row.before), ...list(state.data.graph?.nodes), ...list(changes.added_nodes)].filter(Boolean).forEach((node) => records.set(node.id, node));
    const endpoint = (id, limit = 220) => {
      const node = records.get(id); if (!node?.label) return id;
      const label = String(node.label); return `${human(node.kind)}: ${label.length > limit ? `${label.slice(0, limit - 1)}…` : label}`;
    };
    const nodes = list(changes.added_nodes).length + list(changes.removed_nodes).length + list(changes.changed_nodes).length;
    const edges = list(changes.added_edges).length + list(changes.removed_edges).length + list(changes.changed_edges).length;
    $('graph-changes-summary').textContent = `What changed · ${nodes} records · ${edges} relationships`;
    root.append(el('p', 'evolution-change-baseline', changes.baseline_revision === null || changes.baseline_revision === undefined ? 'No earlier saved comparison is available; no delta is inferred.' : `Compared with saved revision ${changes.baseline_revision}, before this answer cycle. Current snapshot: revision ${state.data.as_of_revision}.`));
    if (!nodes && !edges) { root.append(el('p', 'empty-copy', 'No recorded graph changes against this baseline. A processing stage may not contain a new accepted interpretation yet.')); return; }
    const sections = [
      ['added_nodes', 'New records', 'node', 'added'], ['changed_nodes', 'Changed records', 'node', 'changed'], ['removed_nodes', 'Removed records', 'node', 'removed'],
      ['added_edges', 'New relationships', 'edge', 'added'], ['changed_edges', 'Changed relationships', 'edge', 'changed'], ['removed_edges', 'Removed relationships', 'edge', 'removed'],
    ];
    sections.forEach(([key, title, kind, type]) => {
      const rows = list(changes[key]); if (!rows.length) return;
      const section = el('details', 'evolution-change-group'); section.open = kind === 'node'; section.append(el('summary', '', `${title} · ${rows.length}`));
      rows.forEach((row) => {
        const before = type === 'added' ? null : type === 'removed' ? row : row.before;
        const after = type === 'removed' ? null : type === 'added' ? row : row.after;
        const record = after || before || {}, id = row.id || record.id;
        const superseded = type === 'changed' && (after?.active === false || after?.status === 'superseded') && (before?.active !== false && before?.status !== 'superseded');
        const change = el('details', `evolution-change change-${superseded ? 'superseded' : type}`); change.dataset.changeId = id; change.dataset.changeKind = kind;
        const label = kind === 'edge' ? `${human(record.relation)} · ${endpoint(record.source, 65)} → ${endpoint(record.target, 65)}` : record.label || id;
        change.append(el('summary', '', `${superseded ? 'Superseded' : human(type)} · ${label}`));
        change.append(recordButton(kind, id, type === 'removed' ? 'Inspect earlier record' : 'Show this change in the graph', record));
        if (kind === 'edge') field(change, 'Relationship', `${endpoint(record.source)} → ${endpoint(record.target)}`);
        if (type === 'changed' && list(row.changed_fields).length) {
          const table = el('table', 'evolution-diff-table'); table.append(el('caption', 'sr-only', 'Exact changed fields before and after this answer cycle'));
          const head = el('tr'); ['Saved field', 'Before', 'After'].forEach((value) => { const th = el('th', '', value); th.scope = 'col'; head.append(th); }); const thead = el('thead'); thead.append(head); table.append(thead);
          const body = el('tbody'); row.changed_fields.forEach((path) => { const tr = el('tr'); const fieldName = el('th', '', path); fieldName.scope = 'row'; tr.append(fieldName, el('td', '', printable(valueAt(before, path))), el('td', '', printable(valueAt(after, path)))); body.append(tr); }); table.append(body); change.append(table);
        }
        change.append(raw('Exact before record', before), raw('Exact after record', after)); section.append(change);
      }); root.append(section);
    });
  }
  function preserveExpanded(root, render) {
    const detailKey = node => node.dataset.changeId || node.dataset.eventId || node.dataset.researchId || node.querySelector(':scope > summary')?.textContent;
    const expanded = new Map([...root.querySelectorAll('details')].map((node) => [detailKey(node), node.open]));
    const focusedRecord = root.contains(document.activeElement) ? document.activeElement?.dataset?.recordId : null;
    const focusedChange = root.contains(document.activeElement) && document.activeElement.tagName === 'SUMMARY' ? document.activeElement.parentElement.dataset.changeId : null;
    const scrollTop = root.scrollTop; render();
    root.querySelectorAll('details').forEach((node) => { const key = detailKey(node); if (expanded.has(key)) node.open = expanded.get(key); }); root.scrollTop = scrollTop;
    if (focusedRecord) [...root.querySelectorAll('[data-record-id]')].find((node) => node.dataset.recordId === focusedRecord)?.focus({ preventScroll: true });
    if (focusedChange) [...root.querySelectorAll('[data-change-id]')].find((node) => node.dataset.changeId === focusedChange)?.querySelector('summary')?.focus({ preventScroll: true });
  }
  function render(data) {
    state.data = data; updateControls();
    preserveExpanded($('graph-strategy-content'), renderStrategy);
    preserveExpanded($('graph-change-list'), renderChanges);
  }
  function init(actions) {
    state.actions = actions;
    $('graph-follow-toggle').addEventListener('change', (event) => { pause(); actions.follow(event.target.checked); updateControls(); });
    $('graph-replay-prev').addEventListener('click', () => { const step = neighbors().previous; if (step) go(step.revision); });
    $('graph-replay-next').addEventListener('click', () => { const step = neighbors().next; if (step) go(step.revision); });
    $('graph-replay-play').addEventListener('click', play);
    $('graph-milestone-select').addEventListener('change', (event) => { if (event.target.value !== '') go(event.target.value); });
    $('graph-detailed-toggle').addEventListener('change', () => { pause(); updateControls(); });
    document.addEventListener('visibilitychange', () => { if (document.hidden) pause(); });
    updateControls();
  }
  function setFollowing(value) { $('graph-follow-toggle').checked = value; updateControls(); }
  function reset() { pause(); state.data = null; state.busy = false; $('graph-follow-toggle').checked = true; updateControls(); }
  window.ApertureEvolution = Object.freeze({ init, render, pause, reset, setFollowing, targetAxes, reviewChecks, requirementAssessment, sourceAssessmentRecord, isPlaying: () => state.playing });
})();
