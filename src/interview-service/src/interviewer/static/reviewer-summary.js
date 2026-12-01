/* Concise read-only projection. The API owns evidence interpretation; this view
 * never invents findings, calls a model, or changes an interview. */
(() => {
  'use strict';
  const list = value => Array.isArray(value) ? value : [];
  const human = value => String(value ?? 'not recorded').replaceAll('_', ' ');
  function node(tag, className, text) {
    const result = document.createElement(tag);
    if (className) result.className = className;
    if (text !== undefined) result.textContent = String(text);
    return result;
  }
  function detail(label, value) {
    const row = node('p', 'reviewer-fact'); row.append(node('strong', '', `${label}: `), document.createTextNode(human(value))); return row;
  }
  function disclosure(title) { const result = node('details', 'reviewer-disclosure'); result.append(node('summary', '', title)); return result; }
  function create({ container, request }) {
    let session = null, visible = false, generation = 0, loadedKey = '', loadingKey = '', data = null;
    const cache = new Map();
    const key = value => value ? `${value.session_id}:${value.revision}` : '';
    function evidenceDetail(ids, heading = 'Exact linked evidence', includeHistorical = false) {
      const evidence = list(data?.evidence).filter(item => ids.includes(item.claim_id) && (includeHistorical || item.active !== false));
      const block = disclosure(`${heading} · ${evidence.length}`);
      if (!evidence.length) block.append(node('p', 'small-copy', 'No exact applicant quote is linked to this item in the saved projection.'));
      evidence.forEach(item => {
        const entry = node('article', 'reviewer-evidence'); entry.dataset.claimId = item.claim_id;
        entry.append(node('p', 'detail-label', `${item.claim_id} · ${human(item.source_type)} · ${item.active === false ? 'Superseded / historical' : 'Current record'}`));
        entry.append(node('blockquote', 'claim-quote', item.quote || 'No exact quote recorded.'));
        entry.append(node('p', 'small-copy', `${human(item.provenance || 'founder_reported_unverified')} · source ${item.source_id || 'not recorded'}`));
        if (item.quote_matches_source === false) entry.append(node('p', 'small-copy', 'This stored quote could not be matched to its original source and is excluded from summary findings.'));
        if (list(item.superseded_by).length) entry.append(detail('Superseded by', item.superseded_by.join(', ')));
        block.append(entry);
      });
      return block;
    }
    function summarySection(title, items, id) {
      const section = node('section', 'reviewer-summary-section'); section.id = id;
      section.append(node('h3', '', title));
      if (!items.length) { section.append(node('p', 'small-copy', id === 'reviewer-summary-established' ? 'No evidence-supported interpretation is available in this saved review. Open questions remain below.' : 'None recorded in this saved review.')); return section; }
      const makeItem = item => {
        const entry = node('li', 'reviewer-summary-item');
        const text = typeof item === 'string' ? item : item.text || 'No narrative recorded.';
        if (text.length > 360) {
          const end = text.lastIndexOf(' ', 340);
          entry.append(node('p', '', `${text.slice(0, end > 220 ? end : 340)}…`));
          const full = disclosure('Full recorded text'); full.append(node('p', '', text)); entry.append(full);
        } else entry.append(node('p', '', text));
        if (item.kind) entry.append(node('span', 'detail-label', human(item.kind)));
        const qualifications = list(item.qualifications);
        if (qualifications.length) entry.append(node('p', 'small-copy', `Qualification: ${qualifications[0]}`));
        if (qualifications.length > 1) { const more = disclosure('Further qualifications'); qualifications.slice(1).forEach(text => more.append(node('p', '', text))); entry.append(more); }
        if (list(item.evidence_ids).length) entry.append(evidenceDetail(item.evidence_ids));
        if (list(item.target_ids).length) {
          const links = node('div', 'reviewer-target-links');
          item.target_ids.forEach(id => {
            const target = list(data.targets).find(target => target.target_id === id);
            if (!target) return;
            const button = node('button', 'text-button', `Related question: ${target.question}`); button.type = 'button';
            button.addEventListener('click', () => {
              const card = [...container.querySelectorAll('[data-target-id]')].find(card => card.dataset.targetId === id);
              if (card) { card.scrollIntoView({block:'center'}); card.focus({preventScroll:true}); }
            }); links.append(button);
          }); entry.append(links);
        }
        return entry;
      };
      const first = node('ul', 'reviewer-summary-list'); items.slice(0, 3).forEach(item => first.append(makeItem(item))); section.append(first);
      if (items.length > 3) {
        const more = disclosure(`More ${title.toLowerCase()} · ${items.length - 3}`), rest = node('ul', 'reviewer-summary-list');
        items.slice(3).forEach(item => rest.append(makeItem(item))); more.append(rest); section.append(more);
      }
      return section;
    }
    function render(value) {
      data = value; container.replaceChildren(); container.dataset.sessionId = value.session_id; container.dataset.revision = String(value.revision);
      const head = node('div', 'section-heading'); head.append(node('div', '', undefined));
      head.firstChild.append(node('p', 'eyebrow', 'A CONCISE REVIEW OF SAVED EVIDENCE'), node('h2', '', 'What this interview adds'));
      const refresh = node('button', 'button secondary', 'Refresh review'); refresh.type = 'button'; refresh.id = 'refresh-reviewer-summary';
      refresh.addEventListener('click', () => load(true)); head.append(refresh); container.append(head);
      container.append(node('p', 'small-copy', `Saved revision ${value.revision} · ${human(value.status)} · ${value.mode === 'demo' ? 'Scripted demo' : 'Live model records'} · Read-only projection`));
      if (value.status !== 'finished') container.append(node('p', 'notice', 'This interview is not finished. This provisional review describes accepted saved evidence; pending work may change the findings.'));
      const counts = node('div', 'reviewer-activity-counts'); counts.id = 'reviewer-activity-counts';
      [['asked_count','Questions asked'],['answered_count','Answers recorded'],['assessed_count','Answers assessed']].forEach(([key,label]) => counts.append(detail(label, value.activity?.[key] ?? 'not recorded')));
      container.append(counts);
      if (list(value.activity?.skipped_answer_ids).length) container.append(node('p', 'small-copy', `Recorded responses include ${value.activity.skipped_answer_ids.length} explicit skip(s), which do not supply the missing information.`));
      if (list(value.activity?.unassessed_answer_ids).length) container.append(node('p', 'notice', `${value.activity.unassessed_answer_ids.length} recorded answer(s) have not been assessed and are excluded from findings.`));
      const grid = node('div', 'reviewer-summary-grid');
      [['established','What the saved evidence characterizes'],['concerns','Concerns'],['unresolved','Unresolved questions'],['next_steps','Next evidence to obtain']].forEach(([key,title]) => grid.append(summarySection(title, list(value.summary?.[key]), `reviewer-summary-${key}`)));
      container.append(grid);
      if (list(value.summary?.favorable_findings).length) {
        const favorable = disclosure('Recorded favorable findings'); favorable.append(summarySection('Favorable findings', value.summary.favorable_findings, 'reviewer-summary-favorable_findings')); container.append(favorable);
      }
      const reports = disclosure('Reported evidence · exact applicant words'); reports.id = 'reviewer-summary-reported';
      reports.append(summarySection('Reported information', list(value.summary?.learned), 'reviewer-summary-learned')); container.append(reports);
      const targets = node('section', 'reviewer-target-section'); targets.id = 'reviewer-summary-targets'; targets.append(node('h3', '', 'What was asked, and what the evidence answers'));
      targets.append(node('p', 'small-copy', 'Question activity, evidence sufficiency, business finding and interview attention are separate. Parking a topic or moving on does not supply missing evidence. Support or challenge refers to a recorded proposition, not an admission recommendation.'));
      if (!list(value.targets).length) targets.append(node('p', 'small-copy', 'No accepted inquiry targets recorded yet.'));
      list(value.targets).forEach(target => {
        const card = node('article', 'reviewer-target-card'); card.dataset.targetId = target.target_id; card.tabIndex = -1;
        card.append(node('h4', '', target.question || target.target_id));
        const activity = node('div', 'reviewer-target-activity');
        [['asked','Asked'],['answered','Answered'],['assessed','Assessed']].forEach(([key,label]) => {
          const recorded = target.activity?.[key];
          const text = recorded === true ? 'Yes' : recorded === false && target.activity?.linkage_complete !== false ? 'No' : 'Not established';
          const badge = node('span', 'tag', `${label}: ${text}`); badge.dataset.activity = key; activity.append(badge);
        }); card.append(activity);
        if (target.activity?.linkage_complete === false) card.append(node('p', 'small-copy', 'Some historical question links are incomplete; absence of a link does not establish that this topic was never asked.'));
        if (list(target.activity?.skipped_answer_ids).length) card.append(node('p', 'small-copy', 'The founder explicitly skipped at least one question linked to this topic. Missing information remains a gap.'));
        const axes = node('div', 'reviewer-target-axes');
        axes.append(detail('Evidence sufficiency', target.resolution ?? 'Needs evidence review'), detail('Business finding', target.finding ?? 'Needs evidence review'), detail('Interview attention', target.interview_attention?.disposition)); card.append(axes);
        if (target.support_status === 'needs_review') {
          const warning = node('p', 'notice reviewer-support-warning', target.support_qualification || 'Some recorded support is ineligible for this review. The affected conclusions are withheld pending evidence review.');
          card.append(warning);
          const recorded = disclosure('Original recorded labels · pending evidence review'); recorded.classList.add('reviewer-recorded-labels');
          recorded.append(node('p', 'small-copy', 'These historical labels are retained for inspection; they are not endorsed by the current reviewer projection.'), detail('Recorded resolution', target.recorded_resolution), detail('Recorded finding', target.recorded_finding));
          if (target.recorded_explanation) recorded.append(node('p', '', target.recorded_explanation));
          if (list(target.excluded_evidence_ids).length) recorded.append(detail('Excluded evidence records', target.excluded_evidence_ids.join(', ')));
          card.append(recorded);
        }
        if (target.interview_attention?.reason) card.append(detail('Attention reason', target.interview_attention.reason));
        const gaps = [...new Set([...list(target.interview_attention?.remaining_gaps), ...list(target.next_steps)])];
        if (gaps.length) { const more = disclosure('Remaining gaps and next evidence'); gaps.forEach(gap => more.append(node('p', '', gap))); card.append(more); }
        if (list(target.interpretations).length) card.append(summarySection('Recorded interpretations', target.interpretations, `reviewer-target-interpretations-${target.target_id}`));
        if (target.explanation) { const explanation = disclosure('Recorded interpretation and qualifications'); explanation.append(node('p', '', target.explanation)); card.append(explanation); }
        if (target.evidence_note) card.append(node('p', 'small-copy', target.evidence_note));
        if (list(target.requirements).length) {
          const requirements = disclosure('Information needed and recorded coverage');
          list(target.requirements).forEach(requirement => {
            const row = node('div', 'reviewer-evidence'); row.append(node('p', '', requirement.information_need || requirement.requirement_id), detail('Recorded coverage', requirement.recorded_coverage ?? requirement.coverage));
            if (requirement.evidence_eligible === false && ['captured','partial'].includes(requirement.recorded_coverage ?? requirement.coverage)) row.append(node('p', 'small-copy', 'The linked evidence is not eligible for this reviewer summary. Recorded coverage alone does not establish sufficiency.'));
            requirements.append(row);
          }); card.append(requirements);
        }
        card.append(evidenceDetail(list(target.evidence_ids)));
        if (list(target.history_evidence_ids).length) card.append(evidenceDetail(target.history_evidence_ids, 'Correction history · not current support', true));
        targets.append(card);
      }); container.append(targets);
      if (list(value.input_materials).length) {
        const materials = disclosure('Original application materials · context, not evidence for every finding');
        materials.id = 'reviewer-original-materials';
        list(value.input_materials).forEach(material => materials.append(node('p', 'detail-label', human(material.source_type)), node('blockquote', 'claim-quote', material.quote || 'No text recorded.')));
        container.append(materials);
      }
      const limits = disclosure('Basis and limitations'); limits.id = 'reviewer-summary-limits';
      list(value.limits).forEach(text => limits.append(node('p', '', text)));
      limits.append(detail('Method', value.method), detail('Evaluation basis', value.evaluation_status?.display_basis));
      container.append(limits);
    }
    async function load(force = false) {
      if (!session || !visible) return;
      const requested = key(session);
      if (!force && (loadedKey === requested || loadingKey === requested)) return;
      if (!force && cache.has(requested)) { loadedKey = requested; render(cache.get(requested)); return; }
      const ticket = ++generation, sid = session.session_id; loadingKey = requested;
      container.setAttribute('aria-busy','true');
      if (!data || data.session_id !== sid) container.replaceChildren(node('p','small-copy','Loading the saved reviewer summary…'));
      try {
        const value = await request(`/sessions/${encodeURIComponent(sid)}/reviewer`);
        if (ticket !== generation || key(session) !== requested || !visible) return;
        if (value.session_id !== sid || !Number.isInteger(value.revision) || value.revision < session.revision) throw new Error('The server returned a mismatched saved review.');
        cache.set(key(value), value); loadedKey = requested; render(value);
        if (cache.size > 12) cache.delete(cache.keys().next().value);
      } catch (error) {
        if (ticket !== generation || key(session) !== requested || !visible) return;
        // Fail only this panel; complete evaluations/graph remain available below.
        const message = node('p', 'notice', `The concise review could not be loaded: ${error.message}. The saved evaluation and evidence tools remain available below.`); message.setAttribute('role','status');
        const retry = node('button','button secondary','Reload saved review'); retry.type='button'; retry.addEventListener('click',()=>load(true));
        container.replaceChildren(message,retry); loadedKey = requested;
      } finally { if (ticket === generation) { loadingKey = ''; container.removeAttribute('aria-busy'); } }
    }
    return { update(next, show) {
      const changed = key(session) !== key(next), left = visible && !show;
      if (changed || left) { generation += 1; loadingKey = ''; container.removeAttribute('aria-busy'); }
      if (session?.session_id !== next?.session_id) { data=null; loadedKey=''; container.replaceChildren(); }
      session=next; visible=show; if (visible) load();
    } };
  }
  window.ApertureReviewer = Object.freeze({create});
})();
