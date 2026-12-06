/* Aperture's browser client is deliberately dependency-free. The API owns all
 * interview decisions; this layer presents state and submits explicit actions.
 * Render external text with textContent, never HTML. */
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const sessionRules = window.ApertureSessionState;
  const reviewerSummary = window.ApertureReviewer.create({ container: $('reviewer-summary'), request: (path) => api(path) });
  const state = { profiles: [], session: null, sessionGeneration: 0, health: null, busy: false, view: sessionRules.requestedView(window.location.search), poll: null, pollRequest: null, pollError: '', transcriptSignature: '', pendingAnswer: null, draftQuestion: null, recoveredDrafts: [] };
  const explanation = { cache: new Map(), request: 0, trigger: null, pageScroll: null, conversationScroll: 0 };
  const evaluationUi = { phase: 'pre_interview', request: 0, loading: false, error: '', cache: new Map(), pendingKey: null };
  const storage = {
    get(key) { try { return localStorage.getItem(`aperture:${key}`); } catch { return null; } },
    set(key, value) { try { localStorage.setItem(`aperture:${key}`, value); } catch { /* Private browsing still works. */ } },
    remove(key) { try { localStorage.removeItem(`aperture:${key}`); } catch { /* Nonessential persistence. */ } },
  };
  const samples = {
    industrial: {
      application: 'SYNTHETIC DEMO CASE — We build industrial quotation software for machine shops. It helps estimators turn drawing requirements and shop-specific process data into a draft quote. Two shops are testing unpaid pilots. The first deployment took six calendar weeks with two staff; the second took two calendar weeks with six staff. We have not measured total engineering hours, so faster deployment does not yet demonstrate lower labor cost or reusable automation. Each shop still needs data cleanup and workflow configuration. We think reusable process mappings could eventually make deployment less labor-intensive, but that remains a hypothesis. Our next step is to measure engineering effort and reuse across comparable deployments.',
      team_context: 'Two fictional founders: a manufacturing engineer familiar with machine-shop estimating and a software engineer. Deployment staff include the founders and temporary implementation help.',
      sector: 'Industrial software', stage: 'Early pilot',
    },
    hardware: {
      application: 'SYNTHETIC DEMO CASE — We are developing a modular charging cabinet for apartment buildings where residents cannot install individual EV chargers. A working bench prototype can schedule power across four outlets. Six property managers have expressed interest; none has signed a purchase agreement. We have a preliminary component bill but no production quote, certification, or field reliability data. The first installation would require an electrician and building approval. We believe shared charging could make more parking spaces useful without an immediate electrical service upgrade. We need to test installation cost, resident usage, and who would pay.',
      team_context: 'Two fictional founders with electrical engineering and property management experience.',
      sector: 'Hardware / EV charging', stage: 'Working prototype',
    },
    science: {
      application: 'SYNTHETIC DEMO CASE — We are developing a research assay that screens candidate compounds for a specific inflammatory response. An initial experiment in one cell line produced a repeatable signal over three runs in our own lab. We have not tested independent labs, primary samples, or clinical outcomes. Two academic researchers offered to evaluate the assay, but there is no paid customer or licensing agreement. Our first market hypothesis is research teams that need an earlier screening step, not clinical diagnosis. A larger opportunity might depend on whether the assay transfers across experimental systems. The next milestone is an independently replicated comparison against the current research workflow.',
      team_context: 'A fictional cell biologist and an assay engineer. No clinical or regulatory claims are being made.',
      sector: 'Life sciences / research tools', stage: 'Early research / preclinical',
    },
  };

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }
  function clean(node) { node.replaceChildren(); return node; }
  function asArray(value) { return Array.isArray(value) ? value : []; }
  function human(value) { return String(value ?? '').replaceAll('_', ' '); }
  function valueText(value) {
    if (value === undefined || value === null || value === '') return 'Not recorded';
    if (typeof value === 'string') return value;
    if (typeof value === 'boolean') return value ? 'Yes' : 'No';
    if (Array.isArray(value)) return value.map(valueText).join(' · ');
    if (typeof value === 'object') return JSON.stringify(value, null, 2);
    return String(value);
  }
  function announce(message) { $('global-status').textContent = message; }
  function showError(message) { $('global-error').textContent = message; $('global-error').hidden = !message; }
  function empty(node, message) { node.append(el('p', 'empty-copy', message)); }
  function tag(text, tone = '') { return el('span', `tag ${tone}`, human(text)); }
  function tags(values) { const row = el('div', 'tag-row'); values.filter(Boolean).forEach((v) => row.append(tag(v))); return row; }
  function field(node, label, value) {
    if (value === undefined || value === null || (Array.isArray(value) && !value.length)) return;
    node.append(el('p', 'detail-label', label), el('p', 'detail-copy', valueText(value)));
  }
  function jsonDetails(label, value, open = false) {
    const details = el('details', 'json-detail'); details.open = open;
    details.append(el('summary', '', label), el('pre', '', JSON.stringify(value ?? {}, null, 2)));
    return details;
  }
  function keyValues(values) {
    const list = el('dl', 'key-values');
    Object.entries(values).forEach(([key, value]) => {
      if (value !== undefined && value !== null) list.append(el('dt', '', human(key)), el('dd', '', valueText(value)));
    }); return list;
  }
  function safeLink(url, label) {
    if (typeof url !== 'string') return null;
    try {
      const parsed = new URL(url);
      if (!['https:', 'http:'].includes(parsed.protocol)) return null;
      const a = el('a', '', label || parsed.hostname); a.href = parsed.href; a.target = '_blank'; a.rel = 'noopener noreferrer'; return a;
    } catch { return null; }
  }
  function sourceDescription(profile) {
    if (!profile) return '';
    if (profile.profile_id === 'yc_public_guidance') return 'Derived from YC public guidance. Team-authored interpretation; not an official YC rubric.';
    if (profile.profile_id === 'generic_accelerator_demo') return 'Entirely team-authored. Illustrative program resources and duration; no institutional affiliation.';
    return valueText(profile.source_basis);
  }
  function runtimeLabel(mode, provider) {
    if (mode !== 'live') return 'Demo simulator';
    if (provider === 'google_vertex') return 'Live · Vertex Gemini';
    if (provider === 'openai') return 'Live · OpenAI';
    return 'Live model';
  }
  function explanationButton(label, kind, recordId) {
    const button = el('button', 'explain-button', label); button.type = 'button';
    button.setAttribute('aria-haspopup', 'dialog'); button.dataset.explanationKind = kind;
    if (recordId) button.dataset.recordId = recordId;
    button.addEventListener('click', () => openExplanation(kind, recordId, button)); return button;
  }
  function explanationSection(node, title, description) {
    const section = el('section', 'explanation-section'); section.append(el('h3', '', title));
    if (description) section.append(el('p', 'small-copy', description)); node.append(section); return section;
  }
  function evidenceReferences(node, label, ids) {
    if (!asArray(ids).length) return;
    const group = el('div', 'evidence-references'); group.append(el('span', 'detail-label', label));
    ids.forEach((id) => group.append(el('code', 'evidence-reference', id))); node.append(group);
  }
  function targetAxesView(target, conditions, axes, claims = null) {
    return window.ApertureEvolution?.targetAxes(axes, target, conditions, claims) || keyValues({ evidence_coverage: human(target.coverage), interview_attention: human(target.disposition) });
  }
  function renderExplanation(data) {
    const node = clean($('explanation-content'));
    $('explanation-title').textContent = data.title || 'Recorded explanation';
    const historical = data.current_revision !== undefined && data.current_revision !== data.as_of_revision ? ` (current: ${data.current_revision})` : '';
    $('explanation-meta').textContent = `Saved evidence · revision ${data.as_of_revision ?? 'unknown'}${historical} · ${human(data.kind)}${data.record_id ? ` · ${data.record_id}` : ''}`;
    node.append(el('p', 'explanation-summary', valueText(data.summary)));
    if (data.kind === 'finish' && data.budget) {
      node.append(keyValues({ stop_reason: human(data.stop_reason), clock_mode: human(data.budget.clock_mode), questions_asked: `${data.budget.turn_count} / ${data.budget.max_turns}`, time_target_seconds: data.budget.time_target_seconds }));
      field(node, 'Answers retained without a completed assessment', data.unassessed_answer_ids);
    }
    if (data.question?.text) { const quote = el('blockquote', 'explanation-question', data.question.text); node.append(quote); }
    if (data.kind === 'answer' && data.answer) {
      const section = explanationSection(node, 'Recorded answer');
      section.append(el('blockquote', 'claim-quote', data.answer.text || ''), el('p', 'claim-source', [data.answer.turn_id, data.answer.created_at].filter(Boolean).join(' · ')));
    }
    if (data.kind === 'question' && data.preceding_answer) {
      const preceding = data.preceding_answer;
      const section = explanationSection(node, 'Previous answer before this follow-up', preceding.qualification || 'The previous answer and target status provide the context for moving to this question.');
      if (preceding.answer) section.append(el('blockquote', 'claim-quote', preceding.answer.text || ''), el('p', 'claim-source', preceding.answer.turn_id || ''));
      if (preceding.assessment) section.append(keyValues({ responsiveness: human(preceding.assessment.responsiveness), evidence_supplied: human(preceding.assessment.evidence_supplied), uncertainty: preceding.assessment.uncertainty }));
      asArray(preceding.targets).forEach((target) => {
        const item = el('article', 'explanation-item'); item.append(el('h4', '', target.case_specific_question || target.target_id), targetAxesView(target, [], asArray(preceding.target_axes).find(axis => axis.target_id === target.target_id)));
        field(item, 'Previous target decision', target.disposition_reason); field(item, 'Remaining gaps', target.remaining_gaps); section.append(item);
      });
    }
    if (data.assessment) {
      const section = explanationSection(node, 'How the answer was assessed', 'These dimensions describe the supplied answer and evidence; they do not score the founder.');
      const assessment = data.assessment;
      section.append(keyValues({ responsiveness: human(assessment.responsiveness), specificity: human(assessment.specificity), evidence_supplied: human(assessment.evidence_supplied), consistency: human(assessment.consistency) }));
      field(section, 'Missing details', assessment.missing_details); field(section, 'Uncertainty', assessment.uncertainty);
      asArray(assessment.condition_relevance).forEach((relevance) => {
        const item = el('article', 'explanation-item'); item.append(tags([relevance.relation]));
        field(item, 'Condition', relevance.condition_id); field(item, 'Interpretation', relevance.explanation); evidenceReferences(item, 'Evidence', relevance.claim_ids); section.append(item);
      });
    }
    const targets = asArray(data.targets);
    if (targets.length) {
      const section = explanationSection(node, 'Evidence, findings, and interview attention', 'Moving on or parking a target does not establish missing evidence or a negative business finding.');
      targets.forEach((target) => {
        const item = el('article', 'explanation-item'); const prior = asArray(data.previous_targets).find((previous) => previous.target_id === target.target_id);
        item.append(el('h4', '', target.case_specific_question || target.target_id));
        item.append(targetAxesView(target, data.conditions, asArray(data.target_axes).find(axis => axis.target_id === target.target_id)));
        if (prior) { const previous = el('details', 'evaluation-evidence-details'); previous.append(el('summary', '', 'Earlier target dimensions'), targetAxesView(prior, [], asArray(data.previous_target_axes).find(axis => axis.target_id === target.target_id))); item.append(previous); }
        field(item, 'Why this target matters', target.materiality_reason); field(item, 'Decision reason', target.disposition_reason); field(item, 'What changed', target.change_reason);
        field(item, 'Adequacy checks', target.resolution_contract?.adequacy_checks); field(item, 'Accepted uncertainty', target.resolution_contract?.accepted_uncertainty);
        field(item, 'Remaining gaps', target.remaining_gaps); field(item, 'External verification', target.resolution_contract?.external_verification_needs);
        field(item, 'Reopening triggers', target.reopening_triggers || target.resolution_contract?.reopening_triggers);
        evidenceReferences(item, 'Triggering evidence', target.trigger_claim_ids); section.append(item);
      });
    }
    if (asArray(data.requirement_assessments).length) {
      const section = explanationSection(node, 'Source-only requirement judgments', 'Saved model judgments about source evidence, separate from the broader proposal review.');
      data.requirement_assessments.forEach(event => { const item = el('article', 'source-assessment-event'); item.dataset.eventId = event.event_id; field(item, 'Saved revision', event.revision); window.ApertureEvolution?.requirementAssessment(item, event.data?.assessment, { request: event.data?.request, status: event.data?.status, validationIssues: event.data?.validation_issues }); section.append(item); });
    }
    if (asArray(data.reviews).length) {
      const section = explanationSection(node, 'Recorded review checks', 'These saved checks evaluate proposed changes. A review pass and a decision to move on do not by themselves establish evidence sufficiency.');
      data.reviews.forEach(event => { const details = el('details', 'investigation-event'); details.dataset.eventId = event.event_id; details.append(el('summary', '', `Revision ${event.revision} · broader review · ${human(event.data?.verdict || 'review')}`)); field(details, 'Review summary', event.data?.summary); const source = window.ApertureEvolution?.sourceAssessmentRecord(event, data.requirement_assessments); window.ApertureEvolution?.requirementAssessment(details, event.data?.requirement_assessment, { request: source?.data?.request, status: source?.data?.status, validationIssues: source?.data?.validation_issues }); window.ApertureEvolution?.reviewChecks(details, event.data?.checks, event.data?.obligations, { legacy: true }); details.append(jsonDetails('Exact saved review', event)); section.append(details); });
    }
    const requirements = asArray(data.requirements);
    if (requirements.length) {
      const section = explanationSection(node, 'What information was needed', 'Captured means the requested information was obtained. It does not mean the underlying condition is favorable or verified.');
      requirements.forEach((requirement) => {
        const item = el('article', 'explanation-item'); item.append(el('h4', '', requirement.information_need || requirement.requirement_id));
        const status = el('div', 'coverage-change');
        if (requirement.before_coverage) status.append(tag(requirement.before_coverage), el('span', 'change-arrow', '→'));
        status.append(tag(requirement.coverage || 'unexplored', requirement.coverage === 'captured' ? 'green' : requirement.coverage === 'unavailable' ? 'orange' : '')); item.append(status);
        field(item, 'Acceptable evidence', requirement.acceptable_evidence_forms); evidenceReferences(item, 'Linked evidence', requirement.linked_claim_ids);
        item.append(el('p', 'claim-source', [requirement.target_id, requirement.requirement_id].filter(Boolean).join(' · '))); section.append(item);
      });
    }
    const conditions = asArray(data.conditions);
    if (conditions.length) {
      const section = explanationSection(node, 'Conditions being investigated');
      conditions.forEach((condition) => {
        const item = el('article', 'explanation-item'); item.append(el('h4', '', condition.proposition || condition.condition_id), tags([condition.status]));
        field(item, 'Interpretation', condition.interpretation); field(item, 'Qualifications', condition.qualifications);
        evidenceReferences(item, 'Related evidence', condition.claim_ids); evidenceReferences(item, 'Supporting evidence', condition.supporting_claim_ids); evidenceReferences(item, 'Challenging evidence', condition.challenging_claim_ids);
        section.append(item);
      });
    }
    const hypotheses = asArray(data.hypotheses);
    if (hypotheses.length) {
      const section = explanationSection(node, 'Explanations and possibilities under consideration', 'Competing explanations remain conditional; an unknown is not a contradiction.');
      hypotheses.forEach((hypothesis) => {
        const item = el('article', 'explanation-item'); item.append(el('h4', '', hypothesis.mechanism || hypothesis.hypothesis_id), tags([hypothesis.kind, hypothesis.status]));
        evidenceReferences(item, 'Supporting claims', hypothesis.supporting_claim_ids); evidenceReferences(item, 'Challenging claims', hypothesis.challenging_claim_ids);
        field(item, 'Missing evidence', hypothesis.missing_evidence); evidenceReferences(item, 'Necessary conditions', hypothesis.condition_ids || hypothesis.necessary_condition_ids); section.append(item);
      });
    }
    const claims = asArray(data.claims);
    const evidence = explanationSection(node, 'Exact evidence behind this explanation', 'These are attributed statements from the application or interview, preserved as recorded at the time.');
    if (!claims.length) empty(evidence, 'No applicant claim was explicitly linked in this recorded basis.');
    claims.forEach((claim) => {
      const item = el('article', 'explanation-item');
      item.append(el('p', 'claim-source', [claim.claim_id, claim.source_type, claim.source_id || claim.turn_id].filter(Boolean).join(' · ')));
      item.append(el('blockquote', 'claim-quote', claim.quote || claim.exact_quote || claim.statement || 'No exact quote recorded.'));
      field(item, 'Attribution', human(claim.provenance)); evidenceReferences(item, 'Corrects / supersedes', claim.supersedes); evidence.append(item);
    });
    if (asArray(data.input_context).length) {
      const details = el('details', 'explanation-details'); details.append(el('summary', '', 'Original application context'));
      data.input_context.forEach((input) => {
        const item = el('article', 'explanation-item');
        item.append(el('p', 'small-copy', input.qualification || 'Original application context; its relevance remains to be investigated.'));
        item.append(el('blockquote', 'claim-quote', input.quote), el('p', 'claim-source', [input.source_type, input.source_id, input.claim_id].filter(Boolean).join(' · '))); details.append(item);
      }); node.append(details);
    }
    const context = asArray(data.context);
    const sourceSection = explanationSection(node, 'Source context used', 'Guidance informs the question; it is not proof that this company satisfies a condition.');
    if (!context.length) empty(sourceSection, 'No retrieved source passage was cited for this explanation.');
    context.forEach((chunk) => {
      const item = el('article', 'explanation-item'); item.append(el('h4', '', chunk.title || chunk.source_id || 'Source passage'));
      item.append(el('p', 'claim-source', [chunk.source_id, chunk.chunk_id].filter(Boolean).join(' · ')), el('blockquote', 'claim-quote context-quote', chunk.text || chunk.passage || 'No passage text recorded.'));
      const link = safeLink(chunk.url || chunk.source_url, 'Open original source ↗'); if (link) item.append(link);
      field(item, 'Interpretation limit', chunk.interpretation_limit); sourceSection.append(item);
    });
    if (asArray(data.context_nodes).length) {
      const details = el('details', 'explanation-details'); details.append(el('summary', '', 'How the source context was applied'));
      data.context_nodes.forEach((contextNode) => {
        const item = el('article', 'explanation-item'); item.append(el('h4', '', contextNode.text), tags([contextNode.kind, contextNode.basis]));
        field(item, 'Applicability', contextNode.applicability); field(item, 'Qualification', contextNode.qualification); evidenceReferences(item, 'Source passages', contextNode.source_chunk_ids); details.append(item);
      }); node.append(details);
    }
    if (asArray(data.context_edges).length) {
      const details = el('details', 'explanation-details'); details.append(el('summary', '', 'Source-linked context relationships'));
      data.context_edges.forEach((edge) => {
        const item = el('article', 'explanation-item');
        item.append(keyValues({ relation: human(edge.relation), from: edge.source_id, to: edge.target_id, basis: human(edge.basis), qualification: edge.qualification }));
        evidenceReferences(item, 'Source references', edge.source_refs); details.append(item);
      }); node.append(details);
    }
    const criteria = asArray(data.criteria);
    if (criteria.length) {
      const details = el('details', 'explanation-details'); details.append(el('summary', '', 'Program relevance'));
      criteria.forEach((criterion) => {
        const item = el('article', 'explanation-item'); item.append(el('h4', '', human(criterion.name || criterion.criterion_id)));
        field(item, 'Definition', criterion.definition); field(item, 'Mapping origin', human(criterion.mapping_origin));
        field(item, 'Recorded interpretation', criterion.assessment?.interpretation || criterion.interpretation); field(item, 'Source references', criterion.source_refs); details.append(item);
      }); node.append(details);
    }
    if (asArray(data.transitions).length) {
      const details = el('details', 'explanation-details'); details.append(el('summary', '', `Recorded status changes (${data.transitions.length})`));
      data.transitions.forEach((transition) => details.append(keyValues(transition))); node.append(details);
    }
    if (data.decision) {
      const details = el('details', 'explanation-details'); details.append(el('summary', '', 'Question alternatives and selection policy'));
      field(details, 'Selected rationale', data.decision.selected?.rationale || data.decision.reason);
      const policy = data.decision.selection_policy || {};
      field(details, 'Selection method', policy.selector || data.decision.selector); field(details, 'Ordering', policy.ordering); field(details, 'Rules', policy.rules); field(details, 'Policy limits', policy.limits);
      asArray(data.decision.candidates).forEach((candidate) => {
        const item = el('article', 'explanation-item'); item.append(el('h4', '', candidate.text || human(candidate.action)), tags([data.decision.selected?.candidate_id === candidate.candidate_id ? 'selected' : 'alternative', candidate.purpose]));
        const rank = asArray(policy.candidates).find((ranking) => ranking.candidate_id === candidate.candidate_id);
        if (rank) item.append(tags([rank.feasible_rank ? `feasible rank ${rank.feasible_rank}` : '', rank.status]));
        field(item, 'Rationale', candidate.rationale); field(item, 'What an answer could distinguish', candidate.answer_distinction); details.append(item);
      }); node.append(details);
    }
    if (asArray(data.limits).length) {
      const section = explanationSection(node, 'Limits of this explanation'); const list = el('ul', 'requirement-list'); data.limits.forEach((limit) => list.append(el('li', '', valueText(limit)))); section.append(list);
    }
    node.append(jsonDetails('Full recorded explanation', data));
  }
  async function openExplanation(kind, recordId, trigger) {
    if (!state.session) return;
    const dialog = $('explanation-dialog'); const sessionId = state.session.session_id; const revision = state.session.revision;
    const request = ++explanation.request; const key = JSON.stringify([sessionId, revision, kind, recordId || 'latest']);
    if (!dialog.open) {
      explanation.trigger = trigger || document.activeElement;
      explanation.pageScroll = { left: window.scrollX, top: window.scrollY };
      explanation.conversationScroll = $('conversation').scrollTop;
    }
    $('explanation-title').textContent = { question: 'Why this question?', answer: 'Why this assessment?', target: 'Why this target status?', finish: 'Why did the interview finish?' }[kind] || 'Recorded explanation';
    $('explanation-meta').textContent = 'Reading saved interview evidence.';
    clean($('explanation-content')); clean($('explanation-error')); $('explanation-error').hidden = true; $('explanation-loading').hidden = false;
    if (!dialog.open) dialog.showModal(); dialog.scrollTop = 0;
    try {
      const query = new URLSearchParams({ kind }); if (recordId) query.set('record_id', recordId);
      const result = explanation.cache.get(key) || await api(`/sessions/${encodeURIComponent(sessionId)}/explanations?${query}`);
      if (request !== explanation.request || state.session?.session_id !== sessionId || !dialog.open) return;
      if (state.session.revision !== revision) throw new Error('The saved interview changed while this explanation was loading. Open it again to read the updated record.');
      if (result.session_id !== sessionId) throw new Error('The explanation did not match the current session.');
      explanation.cache.set(key, result); renderExplanation(result);
      announce('Recorded explanation loaded.');
    } catch (error) {
      if (request !== explanation.request || state.session?.session_id !== sessionId || !dialog.open) return;
      const errorNode = $('explanation-error'); errorNode.hidden = false; errorNode.append(el('p', '', `Unable to load this explanation: ${error.message}`));
      const retry = el('button', 'button secondary', 'Retry explanation'); retry.type = 'button'; retry.addEventListener('click', () => openExplanation(kind, recordId, explanation.trigger)); errorNode.append(retry);
    } finally { if (request === explanation.request && dialog.open) $('explanation-loading').hidden = true; }
  }
  function invalidateExplanation() {
    explanation.request += 1; explanation.cache.clear();
    explanation.trigger = null; explanation.pageScroll = null; explanation.conversationScroll = 0;
    if ($('explanation-dialog').open) $('explanation-dialog').close();
  }
  function sessionUrl(action = '') { return `/sessions/${encodeURIComponent(state.session.session_id)}${action}`; }
  async function api(path, body) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 240000);
    try {
      const response = await fetch(`/api${path}`, {
        method: body === undefined ? 'GET' : 'POST',
        headers: body === undefined ? { Accept: 'application/json' } : { Accept: 'application/json', 'Content-Type': 'application/json' },
        body: body === undefined ? undefined : JSON.stringify(body), signal: controller.signal,
      });
      const text = await response.text();
      let result;
      try { result = text ? JSON.parse(text) : {}; } catch { result = { detail: text.slice(0, 500) || 'The server returned an unreadable response.' }; }
      if (!response.ok) {
        const detail = result.detail ?? result.error ?? `Request failed (${response.status}).`;
        const error = new Error(typeof detail === 'string' ? detail : JSON.stringify(detail)); error.status = response.status; throw error;
      }
      return result;
    } catch (error) {
      if (error.name === 'AbortError') throw new Error(body === undefined
        ? 'Reading saved information took longer than four minutes. This does not tell us whether the server is still working.'
        : 'This page stopped waiting after four minutes. The server may still be working. Check the saved progress before continuing the saved step; no automatic retry was made.');
      throw error;
    } finally { clearTimeout(timeout); }
  }
  function setBusy(value, label = '') {
    state.busy = value;
    ['prepare-button', 'start-button', 'send-button', 'skip-button', 'finish-button', 'retry-button', 'new-session-button'].forEach((id) => { $(id).disabled = value; });
    $('answer').disabled = value;
    if (label) { $('processing-label').textContent = label; announce(label); }
    $('processing-label').classList.toggle('pulse', value);
    $('prepare-button').textContent = value && !state.session ? 'Preparing your interview…' : 'Prepare interview ↗';
    $('send-button').textContent = value ? 'Working…' : 'Send answer ↑';
    if (state.session) renderSessionProgress(state.session);
    schedulePoll();
  }
  function savedProgress(session) {
    const investigation = session.investigation || {};
    const stage = session.recovery_stage || (investigation.phase ? `investigate_${investigation.phase.replace(/^investigate_/, '')}` : '');
    const phase = stage.replace(/^investigate_/, '');
    const proposals = {
      initialize: 'Reading your application', update: 'Considering your answer',
      refine: 'Updating the proposed assessment', strategy: 'Deciding what to investigate next',
    };
    // A repaired initialize/update is still dispatched under its original kind.
    // Only counters for this current proposal establish that it is a repair;
    // historical feedback alone must not relabel a new proposal.
    const repairingProposal = Number(investigation.repairs) > 0;
    const repairBasis = investigation.pending?.review ? 'after review' : 'after checks';
    const repairs = {
      initialize: `Revising the initial proposed graph ${repairBasis}`,
      update: `Revising the proposed answer assessment ${repairBasis}`,
      refine: `Revising the proposed graph ${repairBasis}`,
      strategy: `Revising the proposed next action ${repairBasis}`,
    };
    const actions = {
      research: 'Researching relevant public context', retrieve_program: 'Finding relevant program guidance',
      retrieve_domain: 'Finding relevant business context', retrieve_venture: 'Finding related venture evidence',
      refine: proposals.refine, ask: 'Preparing the next question',
      request_material: 'Preparing a request for more information', finish: 'Preparing the final evidence review',
    };
    const stages = {
      initialize: proposals.initialize, update: proposals.update, plan: 'Choosing the next useful question',
      validate: 'Checking the proposed evidence', assess_requirements: 'Assessing what the supplied evidence answers',
      assessment_validate: 'Checking the evidence assessment', review: 'Reviewing the proposed changes and open questions',
      review_validate: 'Checking the review', repair: 'Revising the proposal after review',
      accept: 'Saving the reviewed changes', research: actions.research, research_accept: 'Saving public source context',
    };
    let label = phase === 'propose' ? (repairingProposal ? repairs : proposals)[investigation.proposal_kind]
      : phase === 'execute' ? actions[investigation.action?.action] : stages[phase];
    if (phase === 'review' && Number(investigation.review_repairs) > 0) label = 'Completing the review after checks';
    else if (phase === 'review' && repairingProposal) label = 'Reviewing the revised proposal and open questions';
    const batches = investigation.pending?.review_batches;
    const batchCount = Array.isArray(batches?.obligation_groups) ? batches.obligation_groups.length : 0;
    const batchIndex = batches?.active_index;
    if (['review', 'review_validate'].includes(phase) && !batches?.complete && batchCount > 1
        && Number.isInteger(batchIndex) && batchIndex >= 0 && batchIndex < batchCount) {
      label += ` — batch ${batchIndex + 1} of ${batchCount}`;
    }
    if (phase === 'assess_requirements' && Number(investigation.pending?.assessment_repairs) > 0) label = 'Revising the source-evidence assessment after checks';
    return { stage, label: label || (session.status === 'preparing' ? 'Preparing your interview' : 'Reviewing the saved information') };
  }
  function investigationCallBudgetExhausted(session) {
    const used = session?.investigation?.budget?.calls;
    const limit = session?.investigation?.limits?.calls;
    if (session?.status !== 'error' || !Number.isFinite(used) || !Number.isFinite(limit)
        || limit <= 0 || used < limit) return false;
    const stage = savedProgress(session).stage;
    // A final paid result may already be checkpointed. Its validation,
    // acceptance or execution can still recover without another model call.
    if (['investigate_validate', 'investigate_assessment_validate', 'investigate_review_validate',
      'investigate_accept', 'investigate_execute', 'investigate_research_accept'].includes(stage)) return false;
    return /investigation model-call budget reached/i.test(session.error || '')
      || ['investigate_propose', 'investigate_review'].includes(stage);
  }
  function canFinishInterview(session) {
    return !!session?.started_at && ['active', 'error'].includes(session.status);
  }
  function renderSessionProgress(session) {
    const processing = ['preparing', 'processing'].includes(session.status);
    const failed = session.status === 'error' || !!session.error;
    const exhausted = investigationCallBudgetExhausted(session);
    const progress = savedProgress(session);
    const notice = $('session-error');
    notice.hidden = !processing && !failed;
    notice.classList.toggle('error', failed);
    notice.dataset.stage = progress.stage;
    notice.dataset.progressState = failed ? 'error' : state.busy ? 'running' : 'saved';
    notice.setAttribute('role', failed ? 'alert' : 'status');
    $('session-progress-stage').textContent = failed ? `Last saved stage: ${progress.label}`
      : state.busy ? progress.label : `Last saved stage: ${progress.label}`;
    $('session-error-text').textContent = failed ? valueText(session.error || 'This step could not complete. The latest state has been saved.')
      : state.busy ? 'Your request is in progress in this page. Saved progress updates automatically; no action is needed.'
        : 'No request is pending in this page. This page cannot tell whether the server is still working. Saved progress updates automatically. If the earlier request was interrupted, you can continue the saved step.';
    $('session-recovery-options').hidden = !exhausted;
    $('session-recovery-options').textContent = exhausted
      ? 'This investigation has used its model-call budget. Retrying cannot continue this saved step. Saved graph, research, and history remain available in Explore evidence graph and Reviewer. You can start a new interview'
        + (canFinishInterview(session) ? ', or use Finish interview to save a final review with the remaining gaps.' : '.')
      : '';
    $('retry-button').textContent = failed ? 'Retry this step' : 'Continue saved step';
    $('retry-button').hidden = exhausted || state.busy || (!processing && !failed);
    $('retry-button').disabled = exhausted || state.busy;
    $('session-progress-refresh').hidden = !state.pollError;
    $('session-progress-refresh').textContent = state.pollError ? `Saved progress could not refresh: ${state.pollError} This does not tell us whether the server is still working. Another read will be attempted automatically.` : '';
    if (processing || failed || !state.busy) {
      $('processing-label').textContent = failed ? 'The latest saved state is shown. Review the error above.'
        : processing ? `${state.busy ? '' : 'Last saved stage: '}${progress.label}.`
          : 'Your answers are attributed to you; they are not independently verified.';
      $('processing-label').classList.toggle('pulse', processing && state.busy && !failed);
    }
  }
  function switchView(view) {
    state.view = view = view === 'reviewer' ? 'reviewer' : 'interview';
    history.replaceState({}, '', sessionRules.withView(window.location.href, state.view));
    reviewerSummary.update(state.session, state.view === 'reviewer');
    $('interview-view').hidden = view !== 'interview'; $('reviewer-view').hidden = view !== 'reviewer';
    ['interview', 'reviewer'].forEach((name) => { const node = $(`${name}-tab`); node.classList.toggle('active', name === view); if (name === view) node.setAttribute('aria-current', 'page'); else node.removeAttribute('aria-current'); });
    if (view === 'reviewer') { renderReviewer(); loadEvaluations(); }
  }
  function storedJson(key, fallback = null) {
    try { return JSON.parse(storage.get(key) || 'null') ?? fallback; } catch { return fallback; }
  }
  function saveAnswerDraft() {
    if (!state.session) return;
    const sid = state.session.session_id;
    state.draftQuestion = $('answer').value ? state.session.pending_question?.question_id || null : null;
    storage.set(`draft:${sid}`, $('answer').value);
    if (state.draftQuestion) storage.set(`draft-question:${sid}`, state.draftQuestion);
    else storage.remove(`draft-question:${sid}`);
  }
  function clearAnswerDraft(sid) {
    // Another tab may already have saved a different question's draft while
    // this tab waited for its answer receipt. Clear only our matching record.
    if (storage.get(`draft:${sid}`) === $('answer').value && storage.get(`draft-question:${sid}`) === state.draftQuestion) {
      storage.remove(`draft:${sid}`); storage.remove(`draft-question:${sid}`);
    }
    $('answer').value = ''; state.draftQuestion = null;
  }
  function clearPendingAnswer(sid, pending) {
    if (storedJson(`pending:${sid}`)?.client_message_id === pending.client_message_id) storage.remove(`pending:${sid}`);
    state.pendingAnswer = null;
  }
  function recoverDraft(sid, question, reason) {
    const text = $('answer').value;
    if (text.trim() && !state.recoveredDrafts.some((draft) => draft.text === text && draft.question === question)) {
      state.recoveredDrafts.push({ text, question, reason });
      storage.set(`recovered-drafts:${sid}`, JSON.stringify(state.recoveredDrafts));
    }
    clearAnswerDraft(sid);
  }
  function reconcileAnswerDraft(session, restoring) {
    const sid = session.session_id;
    if (restoring) {
      $('answer').value = storage.get(`draft:${sid}`) || '';
      state.draftQuestion = storage.get(`draft-question:${sid}`);
      const saved = storedJson(`pending:${sid}`);
      state.pendingAnswer = saved && ['client_message_id', 'answer', 'question'].every((key) => typeof saved[key] === 'string') ? saved : null;
      state.recoveredDrafts = asArray(storedJson(`recovered-drafts:${sid}`, [])).filter((draft) => typeof draft?.text === 'string');
    }
    const pending = state.pendingAnswer;
    const currentQuestion = session.pending_question?.question_id;
    if (pending) {
      const acknowledged = sessionRules.hasReceipt(session, pending);
      if (acknowledged) {
        // Receipt is durable before model processing finishes. Never resubmit
        // this text under a new ID when the next question arrives.
        if ($('answer').value === pending.answer && (!state.draftQuestion || state.draftQuestion === pending.question)) clearAnswerDraft(sid);
        else if ($('answer').value && (!state.draftQuestion || state.draftQuestion === pending.question)) recoverDraft(sid, pending.question, 'This unsent draft belonged to a question whose answer was already saved.');
        clearPendingAnswer(sid, pending);
      } else if (currentQuestion !== pending.question || session.status === 'finished') {
        if ($('answer').value && (!state.draftQuestion || state.draftQuestion === pending.question)) recoverDraft(sid, pending.question, 'The question changed before this submission could be confirmed. Check the transcript before reusing this text.');
        clearPendingAnswer(sid, pending);
      }
    }
    if ($('answer').value && state.draftQuestion && (state.draftQuestion !== currentQuestion || session.status === 'finished')) recoverDraft(sid, state.draftQuestion, 'This unsent draft belongs to an earlier question. It has not been placed in the current answer box.');
  }
  function renderRecoveredDrafts() {
    let node = $('answer-recovery-notice');
    if (!node) { node = el('div', 'notice'); node.id = 'answer-recovery-notice'; $('answer-form').before(node); }
    node.hidden = !state.recoveredDrafts.length; clean(node);
    if (!state.recoveredDrafts.length) return;
    node.append(el('p', '', 'An earlier unsent draft is saved here for review. It will not be submitted automatically.'));
    state.recoveredDrafts.forEach((draft, index) => {
      const details = el('details', 'explanation-details'); details.append(el('summary', '', `Earlier draft ${index + 1}`), el('p', '', draft.reason), el('blockquote', 'claim-quote', draft.text));
      const remove = el('button', 'button secondary', 'Remove this saved draft'); remove.type = 'button';
      remove.addEventListener('click', () => { state.recoveredDrafts.splice(index, 1); storage.set(`recovered-drafts:${state.session.session_id}`, JSON.stringify(state.recoveredDrafts)); renderRecoveredDrafts(); });
      details.append(remove); node.append(details);
    });
  }
  function announceSession(prefix = '') {
    const progress = state.session ? savedProgress(state.session).label : '';
    const pending = state.busy ? `${progress}. Saved progress updates automatically.` : `Last saved stage: ${progress}. The server may still be working; you can continue the saved step if its request was interrupted.`;
    const error = investigationCallBudgetExhausted(state.session)
      ? 'The investigation call budget is exhausted. Saved graph and research remain available. Review the saved work or start a new interview.'
      : 'The latest state is saved, but a step reported an error. Review the error before retrying.';
    const messages = { preparing: pending, ready: 'Your interview is prepared. Start when you are ready.', active: 'The current question is ready for your answer.', processing: pending, error, finished: 'Interview complete. Your review is ready.' };
    announce(`${prefix}${messages[state.session?.status] || 'The latest saved state is shown.'}`);
  }
  function acceptSession(result) {
    const session = result.session || result;
    if (!session.session_id) throw new Error('The server did not return a session ID.');
    if (state.session?.session_id === session.session_id && session.revision < state.session.revision) return false;
    if (state.session?.session_id === session.session_id && session.revision === state.session.revision) {
      // Saved revisions are immutable. Repeated reads must not rebuild open
      // reviewer details or interfere with typing while a request is pending.
      if (state.pollError) { state.pollError = ''; renderSessionProgress(state.session); }
      return false;
    }
    state.pollError = '';
    reconcileAnswerDraft(session, state.session?.session_id !== session.session_id);
    if (state.session && state.session.session_id !== session.session_id) invalidateExplanation();
    if (state.session?.session_id !== session.session_id) {
      state.sessionGeneration += 1;
      evaluationUi.request += 1; evaluationUi.loading = false; evaluationUi.error = ''; evaluationUi.pendingKey = null;
      evaluationUi.phase = session.status === 'finished' ? 'post_interview' : 'pre_interview';
    } else if (session.status === 'finished' && state.session.status !== 'finished') evaluationUi.phase = 'post_interview';
    state.session = session;
    window.ApertureGraph?.setSession(session);
    storage.set('current-session', session.session_id);
    const url = new URL(window.location.href); url.searchParams.set('session', session.session_id); history.replaceState({}, '', url);
    renderSession(); renderReviewer(); schedulePoll();
    if (state.view === 'reviewer') loadEvaluations();
    window.dispatchEvent(new CustomEvent('aperture:session', { detail: {
      session_id: session.session_id, revision: session.revision, status: session.status, mode: session.mode,
    } }));
    return true;
  }
  function schedulePoll() {
    clearTimeout(state.poll);
    // A submitted answer starts from an active snapshot. Poll before its POST
    // returns so durable receipts and intermediate preparation stages are visible.
    if (!state.session || (!state.busy && !['preparing', 'processing'].includes(state.session.status))) return;
    const sid = state.session.session_id; const generation = state.sessionGeneration;
    const stillCurrent = () => state.sessionGeneration === generation && state.session?.session_id === sid;
    if (state.pollRequest?.sid === sid && state.pollRequest.generation === generation) return;
    state.poll = setTimeout(async () => {
      if (!stillCurrent()) return;
      const request = { sid, generation }; state.pollRequest = request;
      try {
        const result = await api(`/sessions/${encodeURIComponent(sid)}`);
        if (stillCurrent() && (result.session || result).session_id === sid) acceptSession(result);
      } catch (error) {
        // A refresh failure says nothing about the mutation's outcome. Keep its
        // error, if any, intact and report refresh health separately.
        if (stillCurrent() && (state.busy || ['preparing', 'processing'].includes(state.session.status))) {
          state.pollError = error.message; renderSessionProgress(state.session);
        }
      }
      finally {
        if (state.pollRequest === request) state.pollRequest = null;
        // Even an older GET rejected by acceptSession must leave polling alive.
        if (stillCurrent()) schedulePoll();
      }
    }, 2500);
  }
  async function mutate(action, payload, progress) {
    if (state.busy || !state.session) return false;
    const sid = state.session.session_id; const generation = state.sessionGeneration;
    const path = `/sessions/${encodeURIComponent(sid)}`;
    const stillCurrent = () => state.sessionGeneration === generation && state.session?.session_id === sid;
    showError(''); setBusy(true, progress);
    try {
      const result = await api(`${path}${action}`, { expected_revision: state.session.revision, ...payload });
      if (!stillCurrent() || (result.session || result).session_id !== sid) return false;
      acceptSession(result);
      announceSession();
      return true;
    } catch (error) {
      if (!stillCurrent()) return false;
      showError(error.message);
      // A failed response does not imply the server rejected the answer.
      // Read its durable receipt before deciding which draft can be retried.
      try {
        const result = await api(path);
        if (stillCurrent() && (result.session || result).session_id === sid) {
          acceptSession(result); announceSession();
          if (error.status === 409) {
            if (action === '/answers' && state.pendingAnswer?.client_message_id === payload.client_message_id) {
              state.pendingAnswer = sessionRules.rebaseAfterConflict(state.session, state.pendingAnswer);
              storage.set(`pending:${sid}`, JSON.stringify(state.pendingAnswer));
            }
            showError('The session changed in another request or browser tab. The latest saved state is shown; any unsent draft has been kept.');
          }
        }
      } catch { /* Keep the original request error visible. */ }
      return false;
    } finally { if (stillCurrent()) { setBusy(false); renderSession(); } }
  }
  function renderProfileChoice() {
    const profile = state.profiles.find((p) => p.profile_id === $('profile-select').value);
    const format = profile?.interview_format || {};
    const minutes = Math.round((format.time_target_seconds || 600) / 60);
    $('profile-source').textContent = `${sourceDescription(profile)} ${minutes}-minute target; ${format.max_turns || 'bounded'} question cap.`;
  }
  function updateApplicationCount() { $('application-count').textContent = `${$('application').value.length.toLocaleString()} characters`; }
  function saveSetup() {
    storage.set('setup-draft', JSON.stringify(Object.fromEntries(new FormData($('setup-form')))));
  }
  function loadSetup() {
    try {
      const draft = JSON.parse(storage.get('setup-draft') || 'null'); if (!draft) return;
      for (const [name, value] of Object.entries(draft)) { const control = $('setup-form').elements.namedItem(name); if (control && typeof value === 'string') control.value = value; }
      if (!$('profile-select').value && state.profiles.length) $('profile-select').value = state.profiles[0].profile_id;
    } catch { /* An invalid local draft must not block the app. */ }
    updateApplicationCount(); renderProfileChoice();
  }

  function renderTimer() {
    const s = state.session; if (!s) return;
    const timed = s.clock_mode !== 'untimed';
    const started = s.started_at ? new Date(s.started_at).getTime() : null;
    const end = s.finished_at ? new Date(s.finished_at).getTime() : Date.now();
    const elapsed = started && Number.isFinite(started) ? Math.max(0, Math.floor((end - started) / 1000)) : 0;
    const remaining = Math.max(0, (s.time_target_seconds || 600) - elapsed);
    $('timer').classList.toggle('expired', timed && remaining === 0);
    $('timer').classList.toggle('untimed', !timed);
    $('timer').textContent = !timed ? 'Untimed' : `${String(Math.floor(remaining / 60)).padStart(2, '0')}:${String(remaining % 60).padStart(2, '0')}`;
    let caption = !started ? 'Starts when you’re ready.' : !timed ? `${Math.floor(elapsed / 60)}m ${elapsed % 60}s elapsed · turn cap applies.` : remaining === 0 ? 'Time target reached. A pending answer can still be submitted.' : 'Preparation excluded. Model time is included.';
    if (s.status === 'finished') caption = `Complete · ${Math.floor(elapsed / 60)}m ${elapsed % 60}s elapsed.`;
    $('timer-caption').textContent = caption;
    $('clock-status-dot').className = `status-dot ${timed && remaining === 0 ? 'orange' : 'green'}`;
  }
  function renderConversation() {
    const s = state.session; const node = $('conversation');
    const transcript = asArray(s.transcript);
    const pending = s.pending_question;
    const messages = transcript.map((item) => ({ role: item.role, text: item.text || item.content || '', turn_id: item.turn_id, question_id: item.question_id }));
    const assessedTurns = new Set([...asArray(s.assessments), s.assessment || {}].map((assessment) => assessment.turn_id).filter(Boolean));
    if (pending?.text && !messages.some((item) => item.role === 'interviewer' && item.text === pending.text)) messages.push({ role: 'interviewer', text: pending.text, turn_id: pending.question_id, question_id: pending.question_id });
    const exhausted = investigationCallBudgetExhausted(s);
    const signature = JSON.stringify([s.status, exhausted, messages, [...assessedTurns]]);
    if (state.transcriptSignature === signature) return;
    state.transcriptSignature = signature;
    const wasNearBottom = node.scrollHeight - node.scrollTop - node.clientHeight < 90;
    clean(node);
    if (!messages.length) {
      const box = el('div', 'empty-conversation'); box.append(el('span', 'empty-glyph', '◎'));
      if (s.status === 'ready') box.append(el('h3', '', 'A little preparation goes a long way.'), el('p', '', 'Your application has been read and the first question is ready. Start whenever you are ready to talk.'));
      else if (exhausted) box.append(el('h3', '', 'Preparation reached its call limit.'), el('p', '', 'Your saved work is available to inspect. A new interview starts a separate investigation.'));
      else if (s.status === 'error') box.append(el('h3', '', 'Preparation needs another attempt.'), el('p', '', 'Your application has been saved. Retry the interrupted step below.'));
      else box.append(el('h3', '', 'Getting to know your venture.'), el('p', '', 'Reading your brief, gathering relevant context, and preparing a focused first question.'));
      node.append(box);
    } else messages.forEach((message) => {
      const founder = message.role === 'founder' || message.role === 'user';
      const article = el('article', `message ${founder ? 'founder' : 'interviewer'}`);
      const meta = el('div', 'message-meta');
      if (!founder) meta.append(el('span', 'avatar', 'a'));
      meta.append(document.createTextNode(founder ? 'YOU' : 'INTERVIEWER'));
      article.append(meta, el('p', 'message-body', message.text));
      if (!founder && (message.question_id || message.turn_id)) article.append(explanationButton('Why this question?', 'question', message.question_id || message.turn_id));
      if (founder && assessedTurns.has(message.turn_id)) article.append(explanationButton('Why this assessment?', 'answer', message.turn_id));
      node.append(article);
    });
    if (wasNearBottom || messages.length <= 2) requestAnimationFrame(() => { node.scrollTop = node.scrollHeight; });
  }
  function renderSession() {
    const s = state.session;
    $('setup-view').hidden = !!s; $('session-view').hidden = !s;
    if (!s) return;
    const profile = s.profile_snapshot || {};
    $('session-profile-name').textContent = profile.name || profile.profile_id || 'Interview profile';
    $('session-profile-source').textContent = sourceDescription(profile);
    const demo = s.mode !== 'live';
    $('mode-banner').hidden = !demo;
    const provider = s.runtime_snapshot?.provider || state.health?.reasoning_provider;
    $('session-mode').textContent = demo ? 'Scripted demo' : runtimeLabel(s.mode, provider); $('session-mode').classList.toggle('live', !demo);
    $('runtime-label').textContent = runtimeLabel(s.mode, provider);
    $('session-short-id').textContent = s.session_id.slice(0, 12);
    $('save-status').textContent = `Saved · revision ${s.revision}`;
    $('turn-count').textContent = `${s.turn_count || 0} / ${s.max_turns || '—'}`;
    $('turn-progress').style.width = `${Math.min(100, ((s.turn_count || 0) / (s.max_turns || 1)) * 100)}%`;
    $('session-status').textContent = human(s.status).toUpperCase();
    const titles = { preparing: 'Preparing your interview', ready: 'Ready when you are', active: 'A focused conversation', processing: 'Considering your answer', error: 'A step needs your attention', finished: 'Conversation complete' };
    $('conversation-title').textContent = titles[s.status] || 'Interview';
    $('ready-actions').hidden = s.status !== 'ready';
    $('answer-form').hidden = !s.pending_question || !['active', 'processing'].includes(s.status);
    $('completed-actions').hidden = s.status !== 'finished';
    $('finish-button').hidden = !canFinishInterview(s);
    const processing = ['processing', 'preparing'].includes(s.status);
    renderSessionProgress(s);
    $('completion-caption').textContent = s.stop_reason ? `Saved. Stop reason: ${human(s.stop_reason)}.` : 'Your conversation and evidence review have been saved.';
    if (!state.busy) {
      $('answer').disabled = processing;
      ['start-button', 'send-button', 'skip-button', 'finish-button'].forEach((id) => { $(id).disabled = processing; });
    }
    renderRecoveredDrafts(); renderConversation(); renderTimer();
  }

  function renderTargets() {
    const node = clean($('inquiry-plan')); const plan = state.session.plan || {}; const targets = asArray(plan.targets);
    if (!targets.length) { empty(node, 'No inquiry targets recorded yet.'); return; }
    targets.forEach((target, index) => {
      const details = el('details', 'target'); details.open = index === 0;
      const summary = el('summary'); const heading = el('div');
      heading.append(el('span', 'target-id', target.target_id), el('h3', 'target-title', target.case_specific_question || target.question || 'Inquiry target'));
      const badges = el('div', 'tag-row'); badges.append(tag(`Evidence: ${target.coverage || 'unexplored'}`), tag(`Attention: ${target.disposition || 'active'}`));
      asArray(target.criterion_ids).forEach((id) => badges.append(tag(id))); heading.append(badges); summary.append(heading); details.append(summary);
      const content = el('div', 'target-content');
      content.append(targetAxesView(target, state.session.venture?.conditions, null, state.session.venture?.claims));
      field(content, 'Why it matters', target.materiality_reason);
      field(content, 'Current disposition', target.disposition_reason);
      content.append(explanationButton('Explain this status', 'target', target.target_id));
      const contract = target.resolution_contract || {};
      const requirements = asArray(contract.information_requirements);
      if (requirements.length) {
        content.append(el('p', 'detail-label', `Resolution contract · version ${contract.contract_version || 1}`));
        const list = el('ul', 'requirement-list');
        requirements.forEach((r) => { const li = el('li'); li.append(el('span', '', r.information_need || r.requirement_id), document.createTextNode(' '), tag(r.coverage || 'unexplored')); if (asArray(r.linked_claim_ids).length) li.append(el('p', 'claim-source', `Claims: ${r.linked_claim_ids.join(', ')}`)); list.append(li); });
        content.append(list);
      }
      field(content, 'Adequacy checks', contract.adequacy_checks);
      field(content, 'Accepted uncertainty', contract.accepted_uncertainty);
      field(content, 'External verification needed', contract.external_verification_needs);
      field(content, 'Remaining gaps', target.remaining_gaps);
      field(content, 'Reopening triggers', target.reopening_triggers || contract.reopening_triggers);
      field(content, 'Condition links', target.condition_ids);
      content.append(jsonDetails('Full target and evidence contract', target)); details.append(content); node.append(details);
    });
    if (plan.change_reason) field(node, 'Plan revision reason', plan.change_reason);
  }
  function renderClaims() {
    const node = clean($('claims')); const claims = asArray(state.session.venture?.claims);
    if (!claims.length) { empty(node, 'Reported claims will be recorded as the application and answers are processed.'); return; }
    claims.forEach((claim) => {
      const item = el('article', 'review-item'); item.append(el('h3', '', claim.statement || claim.text || 'Reported claim'));
      if (claim.exact_quote || claim.quote || claim.span) item.append(el('blockquote', 'claim-quote', valueText(claim.exact_quote || claim.quote || claim.span)));
      item.append(el('p', 'claim-source', [claim.claim_id, claim.source_type, claim.source_id || claim.turn_id].filter(Boolean).join(' · ')));
      const corrections = claim.supersedes || claim.corrects_claim_ids || claim.supersedes_claim_ids || claim.correction_links;
      if (corrections && (!Array.isArray(corrections) || corrections.length)) field(item, 'Correction / supersession', corrections);
      if (claim.corrected_by_claim_ids?.length) field(item, 'Corrected by', claim.corrected_by_claim_ids);
      item.append(jsonDetails('Attribution and condition links', claim)); node.append(item);
    });
  }
  function renderCriteria() {
    const node = clean($('criteria')); let map = state.session.criterion_map || [];
    if (!Array.isArray(map)) map = map.criteria || map.mappings || Object.entries(map).map(([criterion_id, value]) => ({ criterion_id, ...typeof value === 'object' ? value : { interpretation: value } }));
    if (!map.length) { empty(node, 'Criterion mapping will appear once the application is processed. Unexplored criteria are not negative findings.'); return; }
    const criteria = asArray(state.session.profile_snapshot?.criteria);
    map.forEach((item) => {
      const definition = criteria.find((c) => c.criterion_id === item.criterion_id) || {};
      const card = el('article', 'review-item');
      card.append(el('h3', '', definition.name || definition.label || human(item.criterion_id)), tags([item.status || item.coverage, item.mapping_origin || definition.mapping_origin]));
      field(card, 'Interpretation', item.interpretation || item.summary || item.assessment);
      field(card, 'Evidence links', item.claim_ids || item.evidence_ids || item.evidence_claim_ids);
      field(card, 'Favorable indications', item.favorable_indications);
      field(card, 'Concerns', item.concerns);
      field(card, 'Open questions', item.unknowns || item.gaps || item.remaining_gaps);
      card.append(jsonDetails('Mapping, definition & provenance', { ...definition, ...item })); node.append(card);
    });
  }
  function renderAssessment() {
    const node = clean($('assessment')); const assessment = state.session.assessment;
    if (['preparing', 'processing', 'error'].includes(state.session.status)) node.append(el('p', 'notice', 'Processing is incomplete. Any assessment below is an earlier saved result; it does not imply that the pending step succeeded.'));
    if (!assessment) { empty(node, 'Answer assessment starts after the first response. Candid uncertainty is not a founder penalty.'); return; }
    const preferred = ['summary', 'interpretation', 'response_type', 'responsiveness', 'specificity', 'evidence_supplied', 'consistency', 'evidence_quality', 'adequacy', 'adequacy_status', 'disposition', 'disposition_reason', 'missing_details', 'remaining_gaps', 'contradictions', 'corrections', 'uncertainty', 'next_action'];
    node.append(explanationButton('Why this assessment?', 'answer', assessment.turn_id));
    preferred.forEach((key) => field(node, human(key), assessment[key]));
    node.append(jsonDetails('Full answer assessment', assessment));
  }
  function renderDecisions() {
    const node = clean($('decisions')); const decisions = asArray(state.session.decisions); const latest = decisions.at(-1);
    const incomplete = ['preparing', 'processing', 'error'].includes(state.session.status);
    if (incomplete) node.append(el('p', 'notice', 'No next question has been accepted for the pending step. Any selection below belongs to an earlier saved decision.'));
    if (!latest) { empty(node, 'Question candidates and the selected rationale will appear here.'); return; }
    if (incomplete || state.session.status === 'finished') node.append(el('h3', '', 'Earlier saved selection'));
    field(node, incomplete ? 'Previously selected action' : 'Selected action', latest.selected?.action || latest.action || latest.selected_action);
    field(node, 'Selection rationale', latest.rationale || latest.selection_rationale || latest.reason);
    field(node, 'Selected candidate', latest.selected?.candidate_id || latest.selected_candidate_id || latest.selected_question_id);
    if (latest.decision_id) node.append(explanationButton('Why this question?', 'question', latest.decision_id));
    const candidates = asArray(latest.candidates || latest.question_candidates);
    candidates.forEach((candidate) => {
      const row = el('article', 'review-item'); row.append(el('h3', '', candidate.text || candidate.question || candidate.candidate_id));
      row.append(tags([candidate.candidate_id, candidate.inquiry_target_id || candidate.target_id, candidate.action, latest.selected?.candidate_id === candidate.candidate_id ? 'selected' : '']));
      field(row, 'Rationale', candidate.rationale || candidate.reason); node.append(row);
    });
    if (decisions.length > 1) {
      const history = el('details', 'explanation-details'); history.append(el('summary', '', `Earlier question decisions (${decisions.length - 1})`));
      decisions.slice(0, -1).forEach((decision) => {
        const row = el('article', 'review-item'); row.append(el('h3', '', decision.selected?.text || human(decision.selected?.action || 'No feasible question')));
        row.append(el('p', 'claim-source', `Saved at revision ${decision.revision ?? 'unknown'}`));
        if (decision.decision_id) row.append(explanationButton('Why was this selected?', 'question', decision.decision_id)); history.append(row);
      }); node.append(history);
    }
    node.append(jsonDetails(`Full decision records (${decisions.length})`, decisions));
  }
  function renderLookups() {
    const node = clean($('lookups')); const lookups = asArray(state.session.lookups);
    if (!lookups.length) { empty(node, 'No retrieval results recorded. Missing source context must remain visible.'); return; }
    lookups.forEach((lookup, index) => {
      const group = el('div', 'lookup-group'); group.append(el('h3', 'lookup-heading', `Lookup ${index + 1} · ${lookup.query || lookup.query_text || lookup.purpose || 'Context query'}`));
      const passages = asArray(lookup.passages || lookup.results || lookup.hits || lookup.chunks || lookup.documents);
      if (!passages.length && (lookup.text || lookup.passage || lookup.content)) passages.push(lookup);
      if (!passages.length) empty(group, lookup.route === 'no_lookup' ? `No lookup needed: ${lookup.reason || 'The existing state was sufficient for this step.'}` : 'This lookup returned no passages. No source-backed expertise is implied.');
      const grid = el('div', 'source-grid');
      passages.forEach((passage) => {
        const metadata = passage.metadata || {}; const card = el('article', 'source-card');
        card.append(el('p', 'eyebrow', human(passage.category || metadata.category || passage.scope || 'Retrieved source')));
        card.append(el('h3', '', passage.title || metadata.title || passage.source_id || 'Source passage'));
        card.append(el('p', 'passage', passage.text || passage.passage || passage.content || passage.chunk_text || 'Passage text is not included in this response.'));
        const link = safeLink(passage.url || passage.source_url || metadata.url || metadata.source_url, 'Open original source ↗'); if (link) card.append(link);
        card.append(el('p', 'claim-source', [passage.source_id || metadata.source_id, passage.chunk_id || passage.passage_id, passage.as_of || metadata.as_of || passage.published_at].filter(Boolean).join(' · ')));
        if (passage.original_or_derived || passage.source_role) card.append(tags([passage.original_or_derived, passage.source_role]));
        if (passage.interpretation_limit) card.append(el('p', 'small-copy', passage.interpretation_limit));
        card.append(jsonDetails('Retrieval record', passage)); grid.append(card);
      }); group.append(grid, jsonDetails('Query, scope & retrieval metadata', lookup)); node.append(group);
    });
  }
  function renderVenture() {
    const node = clean($('venture-model')); const venture = state.session.venture || {};
    if (Array.isArray(venture.business)) {
      venture.business.forEach((item) => { const row = el('article', 'review-item'); row.append(el('h3', '', human(item.name)), el('p', '', item.value), tags([item.basis])); if (asArray(item.claim_ids).length) row.append(el('p', 'claim-source', `Claims: ${item.claim_ids.join(', ')}`)); node.append(row); });
    } else if (venture.business) node.append(keyValues(venture.business));
    const groups = [['conditions', 'Conditions'], ['hypotheses', 'Competing explanations'], ['opportunity_paths', 'Conditional opportunities']];
    groups.forEach(([key, title]) => {
      const values = asArray(venture[key]);
      if (values.length) { node.append(el('p', 'detail-label', title)); values.forEach((value) => { const item = el('article', 'review-item'); item.append(el('p', '', value.proposition || value.mechanism || value.description || value.enabling_change || value.statement || valueText(value))); if (value.status) item.append(tags([value.status])); item.append(jsonDetails('Evidence links & qualifications', value)); node.append(item); }); }
    });
    node.append(jsonDetails('Full canonical venture state', venture));
  }
  function renderGraphs() {
    const node = clean($('graphs'));
    [['context_graph', 'Case context graph'], ['investigation_graph', 'Investigation graph']].forEach(([key, title]) => {
      const graph = state.session[key] || {}; const item = el('article', 'review-item'); item.append(el('h3', '', title), el('p', 'small-copy', `${asArray(graph.nodes).length} nodes · ${asArray(graph.edges).length} typed edges`), jsonDetails('Inspect typed nodes and edges', graph)); node.append(item);
    });
    empty(node, 'Graph links reference evidence and inquiry objects. They do not constitute a learned causal model.');
  }
  function renderReport() {
    const node = clean($('report')); const report = state.session.report;
    $('report-card').hidden = !report; $('download-report-button').hidden = !report;
    if (!report) return;
    node.append(el('p', 'report-note', 'This review summarizes supplied information and conditional interpretations. It is not an admissions decision, probability, or independently verified diligence.'));
    node.append(explanationButton('Why did the interview finish?', 'finish'));
    if (typeof report === 'string') { node.append(el('p', 'detail-copy', report)); return; }
    function section(title) { const child = el('section', 'report-section'); child.append(el('h3', '', title)); node.append(child); return child; }
    if (report.summary) {
      const summary = section('The venture as described');
      if (typeof report.summary === 'string') summary.append(el('p', 'detail-copy', report.summary));
      else {
        field(summary, 'Application', report.summary.application);
        asArray(report.summary.business).forEach((item) => field(summary, human(item.name), item.value));
        field(summary, 'Source claim IDs', report.summary.claim_ids);
      }
    }
    const criteria = asArray(report.criteria);
    if (criteria.length) {
      const group = section('Review through the program criteria');
      criteria.forEach((criterion) => {
        const item = el('article', 'review-item');
        item.append(el('h3', '', human(criterion.criterion_id)), tags([criterion.coverage, criterion.mapping_origin]));
        field(item, 'Definition', criterion.definition); field(item, 'Interpretation', criterion.interpretation);
        field(item, 'Favorable indications', criterion.favorable_indications); field(item, 'Concerns', criterion.concerns); field(item, 'Unknowns', criterion.unknowns);
        field(item, 'Evidence claims', criterion.claim_ids); field(item, 'Inquiry targets', criterion.target_ids);
        group.append(item);
      });
    }
    const opportunities = asArray(report.opportunity_synthesis);
    if (opportunities.length) {
      const group = section('Conditional opportunities');
      opportunities.forEach((opportunity) => {
        const item = el('article', 'review-item');
        for (const key of ['enabling_change', 'initial_use_case', 'newly_possible_demand', 'accumulated_capabilities', 'possible_expansion', 'value_capture', 'qualification', 'condition_ids', 'claim_ids']) field(item, human(key), opportunity[key]);
        group.append(item);
      });
    }
    const outcomes = asArray(report.target_outcomes);
    if (outcomes.length) {
      const group = section('What was characterized — and what remains open');
      outcomes.forEach((target) => {
        const item = el('article', 'review-item'); item.append(el('h3', '', target.case_specific_question || target.target_id), targetAxesView(target, state.session.venture?.conditions, null, state.session.venture?.claims));
        field(item, 'Reason', target.disposition_reason); field(item, 'Remaining gaps', target.remaining_gaps); field(item, 'Evidence claims', target.relevant_claim_ids); group.append(item);
      });
    }
    if (asArray(report.next_evidence_requests).length) {
      const group = section('Next evidence requests'); const list = el('ul', 'requirement-list');
      report.next_evidence_requests.forEach((request) => list.append(el('li', '', valueText(request)))); group.append(list);
    }
    if (report.timing) {
      const group = section('Interview timing'); const timing = report.timing;
      group.append(keyValues({ clock_mode: human(timing.clock_mode), elapsed_seconds: typeof timing.elapsed_seconds === 'number' ? timing.elapsed_seconds.toFixed(1) : timing.elapsed_seconds, overrun_seconds: typeof timing.overrun_seconds === 'number' ? timing.overrun_seconds.toFixed(1) : timing.overrun_seconds, model_latency_seconds: timing.model_latency_seconds, stop_reason: human(report.stop_reason) }));
    }
    if (asArray(report.limits).length) {
      const group = section('Interpretation limits'); const list = el('ul', 'requirement-list'); report.limits.forEach((limit) => list.append(el('li', '', valueText(limit)))); group.append(list);
    }
    node.append(jsonDetails('Complete report, provenance & execution metadata', report));
  }
  function renderSnapshots() {
    const node = clean($('snapshots')); const s = state.session; const grid = el('div', 'snapshot-grid');
    grid.append(jsonDetails('Program profile snapshot', s.profile_snapshot), jsonDetails('Model runtime snapshot', s.runtime_snapshot));
    for (const [key, value] of Object.entries(s)) if (key.endsWith('_snapshot') && !['profile_snapshot', 'runtime_snapshot'].includes(key)) grid.append(jsonDetails(human(key), value));
    node.append(keyValues({ session_id: s.session_id, revision: s.revision, mode: s.mode, clock_mode: s.clock_mode, started_at: s.started_at, finished_at: s.finished_at, stop_reason: s.stop_reason }), grid);
    const versions = {};
    for (const [key, value] of Object.entries(s)) if (key.includes('hash') || key.includes('version')) versions[key] = value;
    if (Object.keys(versions).length) node.append(jsonDetails('Version identifiers', versions));
  }
  const evaluationPhases = { pre_interview: 'Before interview', post_interview: 'After interview', comparison: 'What changed' };
  const findingLabels = { supports: 'Supports the proposition', challenges: 'Challenges the proposition', mixed: 'Mixed evidence', insufficient_evidence: 'Insufficient evidence' };
  function evaluationList(parent, values, emptyText) {
    if (!asArray(values).length) { parent.append(el('p', 'evaluation-empty-copy', emptyText)); return; }
    const list = el('ul', 'evaluation-list');
    values.forEach((value) => list.append(el('li', '', typeof value === 'object' && value !== null ? value.text || value.explanation || value.summary || valueText(value) : valueText(value)))); parent.append(list);
  }
  function evaluationSummaryList(parent, values, emptyText, moreLabel) {
    const items = asArray(values); evaluationList(parent, items.slice(0, 3), emptyText);
    if (items.length > 3) {
      const details = el('details', 'evaluation-summary-more'); details.append(el('summary', '', moreLabel));
      evaluationList(details, items.slice(3), ''); parent.append(details);
    }
  }
  function evaluationStatus(resolution, finding, attention) {
    const row = el('dl', 'evaluation-status target-axes');
    [['Evidence sufficiency', human(resolution || 'still_open')], ['Business finding', findingLabels[finding] || human(finding || 'insufficient_evidence')], ['Interview attention / action', attention ? human(attention) : 'Not separately recorded in this evaluation']].forEach(([label, value]) => { const axis = el('div', 'target-axis'); axis.append(el('dt', '', label), el('dd', 'axis-value', value)); row.append(axis); }); return row;
  }
  function renderEvaluationQuestion(question) {
    const card = el('article', 'evaluation-question');
    card.append(el('h4', '', question.question || question.target_id), evaluationStatus(question.resolution, question.finding, question.interview_attention?.disposition));
    if (question.interview_attention) { field(card, 'Attention decision reason', question.interview_attention.reason); field(card, 'Gaps retained after moving on', question.interview_attention.remaining_gaps); }
    if (question.explanation) card.append(el('p', 'evaluation-finding', question.explanation));
    if (question.evidence_note) card.append(el('p', 'evaluation-evidence-note', question.evidence_note));
    if (asArray(question.next_steps).length) { card.append(el('p', 'detail-label', 'Next steps')); evaluationList(card, question.next_steps, ''); }
    const details = el('details', 'evaluation-evidence-details'); details.append(el('summary', '', 'Inspect evidence, conditions & hypotheses'));
    if (question.resolution_contract) {
      field(details, 'Adequacy checks', question.resolution_contract.adequacy_checks);
      field(details, 'Accepted uncertainty', question.resolution_contract.accepted_uncertainty);
      field(details, 'External verification needed', question.resolution_contract.external_verification_needs);
      field(details, 'Reopening triggers', question.resolution_contract.reopening_triggers);
    }
    const requirements = asArray(question.requirements);
    if (requirements.length) {
      details.append(el('p', 'detail-label', 'Information requirements'));
      requirements.forEach((requirement) => {
        const item = el('div', 'evaluation-detail-item'); item.append(el('p', 'detail-copy', requirement.information_need || requirement.requirement_id), tags([requirement.coverage]));
        field(item, 'Acceptable evidence', requirement.acceptable_evidence_forms); evidenceReferences(item, 'Linked claims', requirement.linked_claim_ids); details.append(item);
      });
    }
    const conditions = asArray(question.conditions);
    if (conditions.length) {
      details.append(el('p', 'detail-label', 'Recorded conditions'));
      conditions.forEach((condition) => {
        const item = el('div', 'evaluation-detail-item'); item.append(el('p', 'detail-copy', condition.proposition || condition.condition_id), tags([condition.status]));
        field(item, 'Interpretation', condition.interpretation); field(item, 'Qualifications', condition.qualifications); evidenceReferences(item, 'Claims', condition.claim_ids); details.append(item);
      });
    }
    const hypotheses = asArray(question.hypotheses);
    if (hypotheses.length) {
      details.append(el('p', 'detail-label', 'Conditional explanations'));
      hypotheses.forEach((hypothesis) => {
        const item = el('div', 'evaluation-detail-item'); item.append(el('p', 'detail-copy', hypothesis.mechanism || hypothesis.hypothesis_id), tags([hypothesis.kind, hypothesis.status]));
        evidenceReferences(item, 'Supporting claims', hypothesis.supporting_claim_ids); evidenceReferences(item, 'Challenging claims', hypothesis.challenging_claim_ids); field(item, 'Missing evidence', hypothesis.missing_evidence); details.append(item);
      });
    }
    details.append(el('p', 'detail-label', 'Attributed evidence'));
    const evidence = asArray(question.evidence);
    if (!evidence.length) empty(details, 'No applicant claim was explicitly linked to this question in this snapshot.');
    evidence.forEach((claim) => {
      const item = el('article', 'evaluation-detail-item'); const superseded = claim.active === false || asArray(claim.superseded_by).length > 0;
      item.classList.toggle('superseded-evidence', superseded);
      item.append(tags([superseded ? 'superseded evidence' : 'active evidence', human(claim.source_type)]));
      item.append(el('blockquote', 'claim-quote', claim.quote || claim.exact_quote || claim.statement || ''), el('p', 'claim-source', [claim.claim_id, claim.source_id || claim.turn_id, claim.provenance].filter(Boolean).join(' · ')));
      evidenceReferences(item, 'Superseded by', claim.superseded_by); evidenceReferences(item, 'Corrects', claim.supersedes); details.append(item);
    });
    evidenceReferences(details, 'Program criteria', question.criterion_ids);
    details.append(jsonDetails('Question evaluation record', question)); card.append(details); return card;
  }
  function renderEvaluationComparison(node, comparison) {
    if (!comparison) { empty(node, 'A comparison will be available when both evaluation snapshots exist.'); return; }
    node.append(el('p', 'evaluation-comparison-summary', valueText(comparison.summary)));
    const changes = asArray(comparison.changes); const changed = changes.filter((change) => change.change !== 'unchanged'); const unchanged = changes.filter((change) => change.change === 'unchanged');
    function changeCard(change) {
      const card = el('article', 'evaluation-change'); card.append(el('h4', '', change.question || change.target_id), tags([change.change]));
      const row = el('div', 'evaluation-change-pair');
      [['Before interview', change.before_resolution, change.before_finding, change.before_attention], ['After interview', change.after_resolution, change.after_finding, change.after_attention]].forEach(([label, resolution, finding, attention]) => {
        const point = el('div'); point.append(el('p', 'detail-label', label));
        if (resolution || finding) point.append(evaluationStatus(resolution, finding, attention)); else point.append(el('p', 'small-copy', 'This question was not present in this snapshot.')); row.append(point);
      }); card.append(row); evaluationList(card, change.details, 'No additional change detail was recorded.'); return card;
    }
    changed.forEach((change) => node.append(changeCard(change)));
    if (!changed.length) empty(node, 'No changes to question coverage or findings were recorded between these snapshots.');
    if (unchanged.length) { const details = el('details', 'evaluation-evidence-details'); details.append(el('summary', '', 'Questions with unchanged findings')); unchanged.forEach((change) => details.append(changeCard(change))); node.append(details); }
  }
  function renderEvaluations() {
    const session = state.session; if (!session) return;
    const evaluations = session.evaluations; const panel = clean($('evaluation-panel'));
    $('evaluation-loading').hidden = !evaluationUi.loading; panel.setAttribute('aria-busy', String(evaluationUi.loading));
    const hasSnapshot = !!(evaluations?.pre_interview || evaluations?.post_interview);
    $('download-evaluations-button').disabled = !hasSnapshot || evaluationUi.loading;
    const phase = evaluationUi.phase;
    document.querySelectorAll('[data-evaluation-phase]').forEach((button) => {
      const selected = button.dataset.evaluationPhase === phase;
      button.setAttribute('aria-selected', String(selected)); button.tabIndex = selected ? 0 : -1;
      button.disabled = button.dataset.evaluationPhase === 'comparison' ? !evaluations?.comparison : button.dataset.evaluationPhase === 'post_interview' ? !evaluations?.post_interview && session.status !== 'finished' : false;
      if (selected) panel.setAttribute('aria-labelledby', button.id);
    });
    if (evaluationUi.loading) return;
    if (evaluationUi.error) {
      const error = el('div', 'notice error', `Unable to load evaluations: ${evaluationUi.error}`); error.setAttribute('role', 'alert');
      const retry = el('button', 'button secondary', 'Retry loading evaluations'); retry.type = 'button'; retry.addEventListener('click', () => loadEvaluations(true)); panel.append(error, retry); return;
    }
    if (!evaluations) {
      empty(panel, 'Saved evaluation snapshots have not been loaded for this session.');
      const load = el('button', 'button secondary', 'Load saved evaluations'); load.type = 'button'; load.addEventListener('click', () => loadEvaluations(true)); panel.append(load); return;
    }
    if (phase === 'comparison') { renderEvaluationComparison(panel, evaluations.comparison); return; }
    const evaluation = evaluations[phase];
    if (!evaluation) {
      const unavailable = phase === 'pre_interview' ? 'A pre-interview evaluation is not available for this session.' : session.status === 'finished' ? 'A post-interview evaluation is not available for this session.' : 'The post-interview evaluation will be available after the interview is finished.';
      panel.append(el('div', 'evaluation-unavailable', unavailable)); return;
    }
    const intro = el('div', 'evaluation-snapshot-intro');
    intro.append(el('h3', '', phase === 'pre_interview' ? 'The starting point' : 'The picture after the conversation'));
    intro.append(el('p', 'small-copy', phase === 'pre_interview' ? 'Based on the supplied application and team context, preserved before the interview began.' : 'Based on the supplied materials and assessed interview answers. Unanswered or unassessed information remains a gap.'));
    intro.append(el('p', 'claim-source', `Saved revision ${evaluation.source_revision ?? 'unknown'} · ${evaluation.profile_id || session.profile_id} · profile ${evaluation.profile_version || 'version not recorded'} · ${(evaluation.mode || session.mode) === 'demo' ? 'scripted demo' : 'live interview'}`)); panel.append(intro);
    if (asArray(evaluation.proposal).length || asArray(evaluation.input_materials).length) {
      const details = el('details', 'evaluation-evidence-details evaluation-proposal-context'); details.append(el('summary', '', 'Proposal context and original materials'));
      empty(details, 'Supplied background is kept separate from evidence linked to a specific question. These statements remain unverified.');
      asArray(evaluation.proposal).forEach((item) => {
        const row = el('div', 'evaluation-detail-item'); field(row, human(item.name), item.value); row.append(tags([item.basis])); evidenceReferences(row, 'Attribution', item.claim_ids); details.append(row);
      });
      asArray(evaluation.input_materials).forEach((material) => {
        const row = el('article', 'evaluation-detail-item'); row.append(el('p', 'detail-label', `Original ${human(material.source_type)}`), el('blockquote', 'claim-quote', material.quote), el('p', 'claim-source', [material.source_id, material.provenance].filter(Boolean).join(' · '))); details.append(row);
      }); panel.append(details);
    }
    if (asArray(evaluation.unassessed_answer_ids).length) {
      const note = el('div', 'evaluation-unassessed'); note.append(el('p', '', 'Some submitted answers were not assessed before completion. They are retained in the transcript and are not treated as evaluated evidence.'), el('p', 'claim-source', evaluation.unassessed_answer_ids.join(' · '))); panel.append(note);
    }
    const summary = el('div', 'evaluation-summary-grid');
    [['established', 'Reported and characterized', 'No established findings are recorded yet.', 'More reported and characterized findings'], ['favorable_findings', 'Favorable findings', 'No favorable finding is established in this snapshot.', 'More favorable findings'], ['concerns', 'Concerns', 'No specific concern is recorded in this snapshot.', 'More concerns'], ['unresolved_questions', 'Unresolved questions', 'No unresolved question is listed in this snapshot.', 'More unresolved questions'], ['next_steps', 'Next evidence to seek', 'No additional evidence request is listed in this snapshot.', 'More next steps']].forEach(([key, title, emptyText, moreLabel]) => {
      const section = el('section', `evaluation-summary-section evaluation-summary-${key}`); section.append(el('h4', '', title)); evaluationSummaryList(section, evaluation.summary?.[key], emptyText, moreLabel); summary.append(section);
    }); panel.append(summary);
    panel.append(el('h3', 'evaluation-questions-heading', 'Key questions'));
    const questions = el('div', 'evaluation-questions'); asArray(evaluation.questions).forEach((question) => questions.append(renderEvaluationQuestion(question)));
    if (!asArray(evaluation.questions).length) empty(questions, 'No question-level evaluation was recorded in this snapshot.'); panel.append(questions);
    if (phase === 'post_interview' && evaluations.comparison) {
      const changeSection = el('section', 'evaluation-change-preview'); changeSection.append(el('h3', '', 'What changed during the interview'), el('p', 'detail-copy', valueText(evaluations.comparison.summary)));
      const compare = el('button', 'button secondary', 'Compare before and after →'); compare.type = 'button'; compare.addEventListener('click', () => selectEvaluationPhase('comparison')); changeSection.append(compare); panel.append(changeSection);
    }
    if (asArray(evaluation.limits).length) {
      const details = el('details', 'evaluation-evidence-details'); details.append(el('summary', '', 'How to interpret this evaluation')); evaluationList(details, evaluation.limits, ''); field(details, 'Evaluation basis', evaluation.basis); field(details, 'Method', evaluation.method); panel.append(details);
    }
  }
  async function loadEvaluations(force = false) {
    const session = state.session; if (!session || (session.evaluations && !force)) return;
    const key = `${session.session_id}:${session.revision}`;
    if (!force && evaluationUi.pendingKey === key && (evaluationUi.loading || evaluationUi.error)) return;
    const request = ++evaluationUi.request; evaluationUi.pendingKey = key; evaluationUi.loading = true; evaluationUi.error = ''; renderEvaluations();
    try {
      const result = evaluationUi.cache.get(key) || await api(`/sessions/${encodeURIComponent(session.session_id)}/evaluations`);
      if (request !== evaluationUi.request || state.session?.session_id !== session.session_id || state.session.revision !== session.revision) return;
      evaluationUi.cache.set(key, result); state.session.evaluations = result;
    } catch (error) {
      if (request === evaluationUi.request && state.session?.session_id === session.session_id) evaluationUi.error = error.message;
    } finally { if (request === evaluationUi.request) { evaluationUi.loading = false; renderEvaluations(); } }
  }
  function selectEvaluationPhase(phase, focusPanel = true) {
    evaluationUi.phase = phase; renderEvaluations();
    if (focusPanel) $('evaluation-panel').focus({ preventScroll: true });
  }
  function showEvaluation(phase) {
    evaluationUi.phase = phase; switchView('reviewer');
    $('evaluation-workspace').scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
  function renderReviewer() {
    const s = state.session; reviewerSummary.update(s, state.view === 'reviewer'); $('reviewer-empty').hidden = !!s; $('reviewer-content').hidden = !s; $('download-trace-button').disabled = !s;
    if (!s) return;
    const stats = clean($('reviewer-stats'));
    [[asArray(s.venture?.claims).length, 'Attributed claims'], [asArray(s.plan?.targets).length, 'Inquiry targets'], [asArray(s.lookups).length, 'Context lookups'], [s.revision ?? 0, 'State revision']].forEach(([number, label]) => { const item = el('div', 'stat-card'); item.append(el('strong', '', number), el('span', '', label)); stats.append(item); });
    renderEvaluations(); renderTargets(); renderClaims(); renderCriteria(); renderAssessment(); renderDecisions(); renderLookups(); renderVenture(); renderGraphs(); renderReport(); renderSnapshots();
  }

  async function submitAnswer(skip = false) {
    if (state.busy || !state.session) return;
    const prepared = sessionRules.answerRequest({
      session: state.session, draft: $('answer').value, draftQuestion: state.draftQuestion,
      pending: state.pendingAnswer, skip,
      newId: () => crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2)}`,
    });
    if (prepared.error) {
      if (prepared.error === 'different_question') {
        recoverDraft(state.session.session_id, state.draftQuestion, 'This draft belongs to an earlier question and was not submitted.');
        renderRecoveredDrafts(); showError('The question changed. Your earlier draft is saved separately; answer the current question when ready.');
      } else if (prepared.error === 'already_saved') {
        reconcileAnswerDraft(state.session, false); renderSession(); announce('That answer is already saved. Check the current question before continuing.');
      } else if (prepared.error === 'blank') $('answer').focus();
      return;
    }
    saveAnswerDraft();
    state.pendingAnswer = prepared.submission;
    storage.set(`pending:${state.session.session_id}`, JSON.stringify(prepared.submission));
    const ok = await mutate('/answers', prepared.payload, 'Reading your answer and choosing the next useful question…');
    if (ok) {
      announceSession();
      if (state.session.status === 'active') $('answer').focus();
    }
  }
  function download(content, name, type) {
    const url = URL.createObjectURL(new Blob([content], { type })); const a = document.createElement('a'); a.href = url; a.download = name; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  function resetSession() {
    invalidateExplanation();
    evaluationUi.request += 1; evaluationUi.loading = false; evaluationUi.error = ''; evaluationUi.pendingKey = null; evaluationUi.phase = 'pre_interview'; evaluationUi.cache.clear();
    clearTimeout(state.poll); state.sessionGeneration += 1; state.session = null; state.pollError = ''; state.pendingAnswer = null; state.draftQuestion = null; state.recoveredDrafts = []; state.transcriptSignature = ''; storage.remove('current-session');
    setBusy(false);
    window.ApertureGraph?.setSession(null);
    const url = new URL(window.location.href); url.searchParams.delete('session'); history.replaceState({}, '', url);
    $('answer').value = ''; $('new-session-dialog').close(); showError(''); renderSession(); renderReviewer(); switchView('interview');
    $('mode-banner').hidden = state.health?.mode === 'live'; window.scrollTo({ top: 0, behavior: 'smooth' });
  }
  $('interview-tab').addEventListener('click', () => switchView('interview'));
  $('reviewer-tab').addEventListener('click', () => switchView('reviewer'));
  $('open-review-button').addEventListener('click', () => showEvaluation('post_interview'));
  $('view-pre-evaluation-button').addEventListener('click', () => showEvaluation('pre_interview'));
  $('evaluation-return-button').addEventListener('click', () => switchView('interview'));
  document.querySelectorAll('[data-evaluation-phase]').forEach((button) => {
    button.addEventListener('click', () => selectEvaluationPhase(button.dataset.evaluationPhase, false));
    button.addEventListener('keydown', (event) => {
      if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
      event.preventDefault(); const tabs = [...document.querySelectorAll('[data-evaluation-phase]')].filter((tab) => !tab.disabled);
      const current = tabs.indexOf(button); let next = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : (current + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
      tabs[next].focus(); selectEvaluationPhase(tabs[next].dataset.evaluationPhase, false);
    });
  });
  $('explain-finish-button').addEventListener('click', (event) => openExplanation('finish', undefined, event.currentTarget));
  $('close-explanation-button').addEventListener('click', () => $('explanation-dialog').close());
  $('explanation-dialog').addEventListener('close', () => {
    explanation.request += 1;
    const trigger = explanation.trigger; const pageScroll = explanation.pageScroll;
    if (trigger?.isConnected) trigger.focus({ preventScroll: true });
    if (pageScroll) window.scrollTo({ ...pageScroll, behavior: 'instant' });
    $('conversation').scrollTop = explanation.conversationScroll;
  });
  $('back-to-setup-button').addEventListener('click', () => switchView('interview'));
  $('profile-select').addEventListener('change', renderProfileChoice);
  $('application').addEventListener('input', updateApplicationCount);
  $('setup-form').addEventListener('input', saveSetup);
  $('setup-form').addEventListener('change', saveSetup);
  document.querySelectorAll('[data-sample]').forEach((button) => button.addEventListener('click', () => {
    const sample = samples[button.dataset.sample];
    for (const [name, value] of Object.entries(sample)) $('setup-form').elements.namedItem(name).value = value;
    updateApplicationCount(); saveSetup(); $('application').focus(); announce(`${button.dataset.sample} synthetic example loaded.`);
  }));
  $('setup-form').addEventListener('submit', async (event) => {
    event.preventDefault(); if (state.busy) return;
    if (!$('setup-form').reportValidity()) return;
    const data = Object.fromEntries(new FormData($('setup-form')));
    if (data.application.trim().length < 30) { showError('Please share at least 30 characters about your venture.'); return; }
    // Starting a new setup also invalidates a slow initial restore request.
    state.sessionGeneration += 1;
    let generation = state.sessionGeneration; let sid = state.session?.session_id || null;
    const stillCurrent = () => state.sessionGeneration === generation && (state.session?.session_id || null) === sid;
    showError(''); saveSetup(); setBusy(true, 'Preparing the interview…');
    try {
      // Reserve and remember the server-generated ID before any model work.
      // Reloading during preparation can now recover this durable session.
      const created = await api('/sessions?defer_prepare=true', data);
      if (!stillCurrent()) return;
      acceptSession(created); generation = state.sessionGeneration; sid = state.session.session_id;
      const result = await api(`/sessions/${encodeURIComponent(sid)}/retry`, { expected_revision: state.session.revision });
      if (!stillCurrent() || (result.session || result).session_id !== sid) return;
      acceptSession(result);
      announceSession();
    }
    catch (error) { if (stillCurrent()) showError(`${state.session ? 'Your session is saved. Check the saved progress below before continuing.' : 'Unable to save the interview.'} ${error.message}`); }
    finally { if (stillCurrent()) { setBusy(false); renderSession(); } }
  });
  $('start-button').addEventListener('click', async () => { if (await mutate('/start', {}, 'Starting your interview…')) $('answer').focus(); });
  $('answer-form').addEventListener('submit', (event) => { event.preventDefault(); submitAnswer(); });
  $('answer').addEventListener('input', saveAnswerDraft);
  $('answer').addEventListener('keydown', (event) => { if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') { event.preventDefault(); submitAnswer(); } });
  $('skip-button').addEventListener('click', () => submitAnswer(true));
  $('finish-button').addEventListener('click', () => mutate('/finish', {}, 'Preparing the final evidence review…'));
  $('retry-button').addEventListener('click', () => {
    if (!investigationCallBudgetExhausted(state.session)) mutate('/retry', {}, 'Continuing from the saved step…');
  });
  $('new-session-button').addEventListener('click', () => $('new-session-dialog').showModal());
  $('cancel-new-session').addEventListener('click', () => $('new-session-dialog').close());
  $('confirm-new-session').addEventListener('click', resetSession);
  $('download-trace-button').addEventListener('click', async () => {
    if (!state.session) return; const button = $('download-trace-button'); button.disabled = true; showError('');
    try { const trace = await api(sessionUrl('/trace')); download(JSON.stringify(trace, null, 2), `aperture-trace-${state.session.session_id}.json`, 'application/json'); announce('Trace downloaded.'); }
    catch (error) { showError(`Could not export trace: ${error.message}`); }
    finally { button.disabled = false; }
  });
  $('download-evaluations-button').addEventListener('click', () => {
    const session = state.session;
    if (!session?.evaluations || !(session.evaluations.pre_interview || session.evaluations.post_interview)) return;
    download(JSON.stringify({ session_id: session.session_id, ...session.evaluations }, null, 2), `aperture-evaluations-${session.session_id}.json`, 'application/json'); announce('Evaluation snapshots and comparison downloaded.');
  });
  $('download-report-button').addEventListener('click', () => {
    const session = state.session;
    if (session?.report) download(JSON.stringify({ ...session.report, evaluations: session.evaluations || session.report.evaluations || null }, null, 2), `aperture-report-${session.session_id}.json`, 'application/json');
  });
  window.addEventListener('storage', (event) => {
    if (event.key === 'aperture:current-session' && event.newValue && state.session && event.newValue !== state.session.session_id) announce('Another tab opened a different session. This tab will keep its current session.');
  });
  setInterval(renderTimer, 1000);

  async function initialize() {
    switchView(state.view);
    const results = await Promise.allSettled([api('/health'), api('/profiles')]);
    if (results[0].status === 'fulfilled') {
      const health = results[0].value; state.health = health;
      $('connection-dot').className = `status-dot ${health.mode === 'live' ? 'green' : 'orange'}`;
      $('runtime-label').textContent = runtimeLabel(health.mode, health.reasoning_provider);
      $('mode-banner').hidden = health.mode === 'live';
      const retrievalLabel = typeof health.retrieval === 'object' ? [health.retrieval.engine, health.retrieval.mode].filter(Boolean).join(' / ') : health.retrieval;
      $('health-detail').textContent = [health.storage && `Storage: ${valueText(health.storage)}`, retrievalLabel && `Retrieval: ${retrievalLabel}`].filter(Boolean).join(' · ') || 'Connected to local API';
    } else { $('connection-dot').className = 'status-dot red'; $('runtime-label').textContent = 'API unavailable'; showError('The API is unavailable. Start the local app, then refresh this page.'); }
    if (results[1].status === 'fulfilled') {
      state.profiles = asArray(results[1].value.profiles || results[1].value).sort((a, b) => Number(b.profile_id === 'yc_public_guidance') - Number(a.profile_id === 'yc_public_guidance')); const select = clean($('profile-select'));
      state.profiles.forEach((profile) => { const option = el('option', '', profile.name || profile.profile_id); option.value = profile.profile_id; select.append(option); });
      select.disabled = !state.profiles.length; $('prepare-button').disabled = !state.profiles.length; renderProfileChoice(); loadSetup();
      if (!state.profiles.length) showError('No validated program profiles are available. Check the server configuration.');
    } else showError(`Unable to load program profiles: ${results[1].reason.message}`);
    const params = new URL(window.location.href).searchParams;
    const urlId = params.get('session'); const saved = urlId || (params.has('new') ? null : storage.get('current-session'));
    if (saved) {
      const generation = state.sessionGeneration;
      const stillRestoring = () => generation === state.sessionGeneration && !state.session && !state.busy;
      try {
        const result = await api(`/sessions/${encodeURIComponent(saved)}`);
        if (!stillRestoring() || (result.session || result).session_id !== saved) return;
        acceptSession(result);
        announceSession('Your saved interview has been restored. ');
      } catch (error) {
        if (!stillRestoring()) return;
        if (error.status === 404) { storage.remove('current-session'); showError('The previous session was not found in this server’s storage. You can prepare a new interview below.'); }
        else showError(`Unable to restore the saved session: ${error.message}. Refresh to try again.`);
      }
    }
  }
  initialize();
})();
