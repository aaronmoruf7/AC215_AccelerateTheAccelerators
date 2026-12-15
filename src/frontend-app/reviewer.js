/* Render the saved reviewer projection. No model calls, inference from the
 * transcript, or fallback to historical labels when the service withholds one.
 * The page supplies the same HTML escaping helper used for the application.
 */
window.renderReviewerSummary = function (view, esc) {
  const { summary, activity, evaluation_status: evaluation } = view;
  if (!summary || !activity || !Object.keys(summary).length) return "";

  const list = (value) => Array.isArray(value) ? value : [];
  const label = (value) => esc(value ? String(value).replaceAll("_", " ") : "Unknown");
  const disclosure = (title, html) => html
    ? `<details><summary>${esc(title)}</summary>${html}</details>` : "";
  const final = view.status === "finished" && evaluation?.display_basis === "frozen_post_interview";
  const skipped = new Set(list(activity.skipped_answer_ids));
  const pending = new Set(list(activity.unassessed_answer_ids));
  const counts = [
    ["Questions asked", activity.asked_count],
    ["Answers recorded", activity.answered_count],
    ["Answers assessed", activity.assessed_count],
  ];

  // Admission is explicit. Missing flags, inactive quotes and unassessed answers
  // cannot be reintroduced by a stale summary item or a partial response.
  const eligible = new Map();
  const excluded = [];
  for (const e of list(view.evidence)) {
    const unanswered = e.source_type === "interview" &&
      (!e.source_id || pending.has(e.source_id) || skipped.has(e.source_id));
    if (e.eligible_for_summary === true && e.active === true && e.quote_matches_source === true &&
        e.claim_id && e.quote && !unanswered) {
      eligible.set(e.claim_id, e);
    } else {
      excluded.push(e);
    }
  }

  function quote(e) {
    const source = e.source_type === "interview" ? "Founder answer" :
      e.source_type === "application" ? "Application" : label(e.source_type);
    return `<blockquote><strong>${source}</strong>${esc(e.quote)}</blockquote>`;
  }

  function findings(rows) {
    const seen = new Set();
    return list(rows).map((row) => {
      const ids = list(row.evidence_ids);
      if (!row.text || !ids.length || !ids.every(id => eligible.has(id))) return "";
      const key = JSON.stringify([row.text, ids]);
      if (seen.has(key)) return "";
      seen.add(key);
      const conditions = list(row.qualifications).map(q => `<p class="hint">${esc(q)}</p>`).join("");
      const finding = row.proposition && row.direction
        ? `<strong>${label(row.direction)}</strong> · ${esc(row.proposition)}
          ${row.interpretation && row.interpretation !== "Unexplored" ? `<p>${esc(row.interpretation)}</p>` : ""}`
        : esc(row.text);
      return `<li>${finding}
        ${disclosure("Supporting quotes", ids.map(id => quote(eligible.get(id))).join("") + conditions)}</li>`;
    }).filter(Boolean);
  }

  function section(title, rows) {
    if (!rows.length) return "";
    const items = (part) => `<ul>${part.join("")}</ul>`;
    return `<section><h4>${title}</h4>${items(rows.slice(0, 3))}
      ${rows.length > 3 ? disclosure(`Show ${rows.length - 3} more`, items(rows.slice(3))) : ""}</section>`;
  }

  function gaps(rows) {
    const unique = new Set(list(rows).map(item => item.text).filter(Boolean));
    return Array.from(unique, text => `<li>${esc(text)}</li>`);
  }

  function topic(target) {
    const a = target.activity || {};
    const flag = (key) => a[key] === true ? "Yes" :
      a[key] === false && a.linkage_complete !== false ? "No" : "Unknown";
    return `<div class="review-topic">
      <strong>${esc(target.question)}</strong>
      <p>Asked: ${flag("asked")} · Answered: ${flag("answered")} · Assessed: ${flag("assessed")}</p>
      <p>Evidence: ${target.resolution ? label(target.resolution) : "Needs review"} ·
        Finding: ${target.finding ? label(target.finding) : "Needs review"} ·
        Interview focus: ${label(target.interview_attention?.disposition)}</p>
      ${target.support_status === "needs_review"
        ? '<p class="review-warning">Some evidence needs review. Check the source before relying on this topic.</p>' : ""}
    </div>`;
  }

  const established = list(summary.established);
  const fromApplication = item => item.kind === "reported_business_interpretation";
  const interpretations = findings(established.filter(item => !fromApplication(item)));
  const positives = findings(summary.favorable_findings);
  const concerns = findings(summary.concerns);
  const proposal = findings(established.filter(fromApplication));
  const excludedReasons = excluded.map(e => {
    if (e.active === false) return "Superseded claim";
    if (e.quote_matches_source === false) return "Quote could not be matched to the saved source";
    if (skipped.has(e.source_id)) return "Skipped response";
    if (pending.has(e.source_id)) return "Answer awaiting assessment";
    return "Evidence ineligible for this summary";
  });
  const group = (values) => values.length ? `<ul>${values.join("")}</ul>` : "";

  return `<div class="review-summary">
    <p class="review-status">${final ? "Final assessment" : "Provisional assessment"}
      · ${view.mode === "demo" ? "Scripted demo" : label(view.mode)}</p>
    <dl>${counts.map(([name, count]) =>
      `<div><dt>${name}</dt><dd>${Number.isInteger(count) ? count : "—"}</dd></div>`).join("")}</dl>
    ${skipped.size ? `<p>Skipped responses included in the count: ${skipped.size}. A skip supplies no evidence.</p>` : ""}
    ${pending.size ? `<p class="review-warning">Recorded but unassessed: ${pending.size}. These answers are excluded from findings.</p>` : ""}
    ${activity.linkage_complete === false ? "<p>Some question links are missing. Activity for those topics is uncertain.</p>" : ""}
    ${section("What we learned", interpretations)}
    ${section("Favorable findings", positives)}
    ${section("Concerns", concerns)}
    ${interpretations.length || positives.length || concerns.length ? "" :
      '<p class="banner banner-note">No evidence-backed interpretation is available yet.</p>'}
    ${section("Still open", gaps(summary.unresolved))}
    ${disclosure("Suggested follow-up", group(gaps(summary.next_steps)))}
    ${disclosure("Activity and evidence by topic", list(view.targets).map(topic).join(""))}
    ${disclosure("Application context", group(proposal))}
    ${disclosure(`Eligible source quotes (${eligible.size})`, Array.from(eligible.values(), quote).join(""))}
    ${disclosure(`Excluded evidence (${excluded.length})`, group(excludedReasons.map(reason => `<li>${reason}</li>`)))}
    <p class="hint">These findings reflect the founder’s account. They have not been independently verified. The reviewer makes the decision.</p>
  </div>`;
};
