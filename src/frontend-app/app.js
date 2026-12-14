/* Accelerate the Accelerators — front end.
 *
 * Two separate experiences, one bundle:
 *
 *   founder    /apply            the application form
 *              /apply/done       confirmation. Never shows the score.
 *              /interview/:link  their interview
 *
 *   reviewer   /review           the ranked queue
 *              /review/:id       one venture in full
 *
 * A founder is never given a link to /review and the page renders no navigation
 * towards it. The proxy requires a reviewer session for the queue, application
 * details and the interview summary.
 *
 * No framework and no build step: the container serves these files as they are.
 */

/* Both backends are reached through this server, so the browser only ever
   talks to one origin and neither API needs CORS. See nginx.conf. */
const CFG = window.APP_CONFIG || {};
const API = (CFG.apiBase || "/api").replace(/\/$/, "");

const app = () => document.getElementById("app");
const roleBadge = () => document.getElementById("role");
const foot = () => document.getElementById("foot");

/* ------------------------------------------------------------------ *
 * The field vocabulary. Mirrors src/api-service/schema.py; if a list
 * changes there it has to change here, and the API rejects mismatches
 * with a 422 rather than guessing.
 * ------------------------------------------------------------------ */

const LEGAL_STATUS = ["For-profit company", "Nonprofit", "Other", "Undecided"];

const FINANCIAL_GOALS = ["Cover costs and earn some profit", "Cover costs"];

const MARGIN_BANDS = ["0% - 5%", "6% - 10%", "11% - 15%", "16% - 20%", "More than 20%"];

const PROFIT_BANDS = [
  "Negative ROI (venture lost money in year prior)",
  "0% - 5%", "6% - 10%", "11% - 15%", "16% - 20%", "More than 20%",
  "Not applicable (we are a nonprofit)",
  "Unsure",
];

const SECTORS = [
  "Agriculture", "Education", "Health", "Financial services",
  "Information and communication technologies", "Energy", "Environment",
  "Artisanal", "Tourism", "Water", "Supply chain services",
  "Housing development", "Infrastructure/facilities development", "Culture",
  "Technical assistance services", "Other",
];

const EDUCATION = [
  "Less than 9th grade", "Primary school", "Middle school", "High school",
  "Technical/Vocational degree", "Associate Degree", "Bachelors degree",
  "Bachelors degree / Honours degree", "Honours Degree", "Some graduate degree",
  "Masters Degree", "PhD",
];

const QUESTIONS = [
  ["what_you_make", "What is your company going to make?",
   "Describe your product and what it does, or will do."],
  ["why_this_idea", "Why did you pick this idea to work on?",
   "Do you have domain expertise in this area? How do you know people need what you're making?"],
  ["how_you_make_money", "How do or will you make money?",
   "How much could you make?"],
  ["competitors", "Who are your competitors?",
   "What do you understand about your business that they don't?"],
  ["how_far_along", "How far along are you?",
   "Are people using your product?"],
  ["why_this_accelerator", "What convinced you to apply to this accelerator?", ""],
];

const BENEFITS = [
  ["network", "Network development"],
  ["business_skills", "Business skills development"],
  ["mentorship", "Mentorship from business experts"],
  ["access_investors", "Connections to investors or funders"],
  ["direct_funding", "Securing direct venture funding"],
  ["access_entrepreneurs", "Access to like-minded entrepreneurs"],
  ["awareness_credibility", "Awareness and credibility"],
];

/* ------------------------------------------------------------------ *
 * Small helpers
 * ------------------------------------------------------------------ */

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
  ));
}

async function api(path, options = {}) {
  const res = await fetch(API + path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      const d = body.detail;
      if (typeof d === "string") {
        detail = d;
      } else if (Array.isArray(d)) {
        // Pydantic validation errors: one entry per bad field.
        detail = d.map((e) => `${(e.loc || []).slice(1).join(".")}: ${e.msg}`).join("; ");
      } else if (d && typeof d === "object") {
        // The interview routes raise a dict, e.g. {code, message, interview_id}.
        detail = d.message || JSON.stringify(d);
      }
    } catch (_) { /* response had no JSON body */ }
    const error = new Error(detail);
    error.status = res.status;
    throw error;
  }
  return res.status === 204 ? null : res.json();
}

function showLoading(message = "Loading…") {
  app().innerHTML = `<div class="state"><div class="spinner"></div>${esc(message)}</div>`;
}

/* Both Cloud Run services scale to zero, and the interview service loads a
 * retrieval corpus on boot. The application API gives it 30 seconds and then
 * answers 504 interview_timeout -- so the first call after an idle spell can
 * fail while the container is still starting. The second almost always works.
 *
 * A timeout can also occur after a write. Retry once with the same request,
 * preserving the original idempotency key or expected revision on mutations.
 */
async function apiWakingUp(path, options, onWaking) {
  try {
    return await api(path, options);
  } catch (err) {
    if (err.status !== 504) throw err;
    if (onWaking) onWaking();
    return api(path, options);
  }
}

function showError(title, message, retryHref) {
  app().innerHTML = `
    <div class="state">
      <h3>${esc(title)}</h3>
      <p>${esc(message)}</p>
      ${retryHref ? `<p><a href="${esc(retryHref)}" data-link>Try again</a></p>` : ""}
    </div>`;
}

function fmtDate(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

function selectField(name, label, options, { required = true, blank = "" } = {}) {
  const opts = [
    blank ? `<option value="">${esc(blank)}</option>` : (required ? `<option value="" disabled selected>Choose…</option>` : `<option value="">—</option>`),
    ...options.map((o) => `<option value="${esc(o)}">${esc(o)}</option>`),
  ].join("");
  return `
    <div class="field">
      <label for="${name}">${esc(label)}${required ? ' <span class="req">*</span>' : ""}</label>
      <select id="${name}" name="${name}" ${required ? "required" : ""}>${opts}</select>
    </div>`;
}

function numberField(name, label, { required = true, min = 0, step = "any", hint = "" } = {}) {
  return `
    <div class="field">
      <label for="${name}">${esc(label)}${required ? ' <span class="req">*</span>' : ""}</label>
      <input type="number" id="${name}" name="${name}" min="${min}" step="${step}" ${required ? "required" : ""}>
      ${hint ? `<p class="hint">${esc(hint)}</p>` : ""}
    </div>`;
}

/* ------------------------------------------------------------------ *
 * Founder — the application form
 * ------------------------------------------------------------------ */

/* The video fixture.
 *
 * Only ever consulted when the address carries `?demo=1`, and the file that
 * holds it is a separate script that does nothing on its own. Without the
 * parameter no button appears and the product behaves exactly as it does for
 * any visitor. See src/frontend-app/demo-fixture.js for what it contains and
 * why it exists.
 */
function demoFixture() {
  const asked = new URLSearchParams(window.location.search).get("demo") === "1";
  return asked && window.DEMO_FIXTURE ? window.DEMO_FIXTURE : null;
}

/* ------------------------------------------------------------------ *
 * The scripted interview, for recording.
 *
 * The real interview is a live model loop: minutes before the first question,
 * seconds per answer, and a free tier that refuses requests under load. A
 * camera needs the same thing to happen the same way every take, so when the
 * address carries `?demo=1` the interview screens are driven from the fixture
 * instead of from the interview service.
 *
 * It stands in at exactly two points -- opening the interview, and sending an
 * answer -- and produces the same shape the API returns, so renderInterview()
 * is the real one and the screens are the real screens. Without `?demo=1`
 * neither branch is reachable.
 * ------------------------------------------------------------------ */

const DEMO_INTERVIEW_ID = "demo";
const DEMO_DONE_KEY = "demo-interview-finished";

/* Whether the scripted interview has been completed.
 *
 * Held in localStorage because the founder's page and the reviewer's page are
 * different addresses: the reviewer must not see a report for an interview
 * that has not happened yet, which is the whole point of walking the demo in
 * order. Wrapped because storage throws in a private window.
 */
function demoFinished() {
  try { return window.localStorage.getItem(DEMO_DONE_KEY) === "1"; }
  catch { return false; }
}

function setDemoFinished(done) {
  try {
    if (done) window.localStorage.setItem(DEMO_DONE_KEY, "1");
    else window.localStorage.removeItem(DEMO_DONE_KEY);
  } catch { /* nothing to do; the walk still works in one sitting */ }
}

/* How far through the script we are. Held in the address, not in a variable,
 * so a reload during recording resumes where it was rather than starting over. */
function demoTurn() {
  const n = Number(new URLSearchParams(window.location.search).get("turn") || "0");
  return Number.isInteger(n) && n >= 0 ? n : 0;
}

function setDemoTurn(n) {
  const url = new URL(window.location.href);
  url.searchParams.set("turn", String(n));
  window.history.replaceState({}, "", url);
}

/* Build what the API would have returned at this point in the script. */
function demoLink(fixture, turn) {
  const script = fixture.interview;
  const transcript = [];
  for (let i = 0; i < turn && i < script.length; i += 1) {
    transcript.push({ role: "interviewer", text: script[i].question });
    transcript.push({ role: "founder", text: script[i].answer });
  }

  // Past the last question the interview is over.
  if (turn >= script.length) {
    setDemoFinished(true);
    return { id: DEMO_INTERVIEW_ID,
             session: { status: "finished", transcript, max_turns: script.length,
                        time_target_seconds: 1200 } };
  }

  transcript.push({ role: "interviewer", text: script[turn].question });
  return {
    id: DEMO_INTERVIEW_ID,
    session: {
      status: "active",
      transcript,
      pending_question: { text: script[turn].question },
      max_turns: script.length,
      time_target_seconds: 1200,
    },
  };
}

/* The pause that stands in for the model thinking.
 *
 * Deliberately short and fixed. The real thing takes between fifty seconds and
 * several minutes, which is unwatchable; this is long enough that the answer
 * does not snap into place as though nothing happened. */
const DEMO_THINKING_MS = 1600;

function demoWait() {
  return new Promise((resolve) => setTimeout(resolve, DEMO_THINKING_MS));
}

/* Put the scripted application into the form. Values are assigned through the
 * form's own elements, so the fields fill exactly as if they had been typed:
 * the same names, the same validation, the same submit path. */
function fillFromFixture(form, application) {
  // Start of a run: forget that a previous run finished its interview, so the
  // reviewer's side goes back to "waiting on the founder". Without this the
  // second take skips straight to the report, because the flag outlives the
  // page. This button is the first click of every walk-through, which makes it
  // the right place to reset.
  setDemoFinished(false);

  const missing = [];
  for (const [name, value] of Object.entries(application)) {
    const el = form.elements[name];
    if (!el) { missing.push(name); continue; }
    el.value = value;
  }
  if (missing.length) {
    // Loudly, because a half-filled form on camera is worse than none.
    console.warn("demo fixture: no such field ->", missing.join(", "));
  }
  return missing;
}

function viewApply() {
  roleBadge().textContent = "Apply";
  foot().innerHTML = "Your answers go to a human reviewer. Nothing here accepts or rejects anyone automatically.";

  app().className = "narrow";
  app().innerHTML = `
    <p class="eyebrow">Application</p>
    <h2>Tell us about your venture</h2>
    <p class="lede">
      Six written questions and some figures about the past year. It takes about twenty minutes.
      Everything is read by a person — the questions marked with
      <span class="req">*</span> are required.
    </p>

    <div id="formError"></div>

    <form id="applyForm" novalidate>

      <div class="card">
        <fieldset>
          <legend>The venture</legend>
          <div class="field">
            <label for="venture_name">Venture name <span class="req">*</span></label>
            <input id="venture_name" name="venture_name" required>
          </div>
          <div class="grid-2">
            ${selectField("info_legal_status", "Legal status", LEGAL_STATUS)}
            ${selectField("info_sector", "Sector", SECTORS)}
          </div>
          <div class="grid-2">
            <div class="field">
              <label for="info_venture_country_hq">Headquarter country <span class="req">*</span></label>
              <input id="info_venture_country_hq" name="info_venture_country_hq" required
                     placeholder="e.g. United States of America">
              <p class="hint">Full country name, spelled out.</p>
            </div>
            ${selectField("info_has_website", "Do you have a website?", [])}
          </div>
        </fieldset>
      </div>

      <div class="card">
        <fieldset>
          <legend>Six questions</legend>
          ${QUESTIONS.map(([name, q, sub]) => `
            <div class="field">
              <label for="${name}">${esc(q)} <span class="req">*</span></label>
              ${sub ? `<p class="hint" style="margin:0 0 8px">${esc(sub)}</p>` : ""}
              <textarea id="${name}" name="${name}" required></textarea>
            </div>`).join("")}
        </fieldset>
      </div>

      <div class="card">
        <fieldset>
          <legend>Money — the prior calendar year, in US dollars</legend>
          <div class="grid-2">
            ${numberField("fins_revenues_m1", "Revenue last year")}
            ${numberField("fins_revenues_sincefound", "Revenue since founding")}
            ${numberField("inv_outequity_sincefound", "Outside equity raised since founding")}
            ${numberField("inv_ownmoney_sincefound", "Your own money invested")}
            ${numberField("inv_totaldebt_m1", "Total debt last year")}
          </div>
          ${selectField("info_financial_goals", "Financial goal", FINANCIAL_GOALS)}
          ${selectField("info_target_margin", "Target profit margin", MARGIN_BANDS, { required: false, blank: "Prefer not to say" })}
          ${selectField("fins_profit_m1", "Profit margin last year", PROFIT_BANDS, { required: false, blank: "Prefer not to say" })}
        </fieldset>
      </div>

      <div class="card">
        <fieldset>
          <legend>People</legend>
          <div class="grid-2">
            ${numberField("fins_ft_employees_m1", "Full-time employees last year", { step: "1" })}
            ${numberField("fins_pt_employees_m1", "Part-time employees last year")}
            ${numberField("found_additional_cnt", "Founders besides yourself", { step: "1" })}
            ${numberField("found_name2_prior_np", "Nonprofits a co-founder previously founded", { required: false, step: "1" })}
          </div>
          <div class="grid-2">
            ${selectField("found_name2_education", "Second founder's highest education", EDUCATION, { required: false, blank: "Not applicable" })}
            ${selectField("found_name3_education", "Third founder's highest education", EDUCATION, { required: false, blank: "Not applicable" })}
          </div>
        </fieldset>
      </div>

      <div class="card">
        <fieldset>
          <legend>What you want from the accelerator</legend>
          <p class="hint" style="margin:-8px 0 16px">
            Rank all seven from 1 (most important) to 7 (least). Use each number once.
          </p>
          ${BENEFITS.map(([name, label]) => `
            <div class="rank-row">
              <label for="ben_${name}">${esc(label)}</label>
              <input type="number" id="ben_${name}" name="ben_${name}" min="1" max="7" step="1" required>
            </div>`).join("")}
        </fieldset>
      </div>

      <div class="actions">
        <button type="submit" class="btn-primary" id="submitBtn">Submit application</button>
        <span class="hint" id="submitHint"></span>
      </div>
    </form>`;

  // "Do you have a website" is a yes/no that the model wants as 1/0.
  const site = document.getElementById("info_has_website");
  site.innerHTML = `<option value="" disabled selected>Choose…</option>
                    <option value="1">Yes</option>
                    <option value="0">No</option>`;

  document.getElementById("applyForm").addEventListener("submit", submitApplication);

  // The fill button, for recording the video. Absent unless ?demo=1.
  //
  // Just the button: no label, no frame, no explanatory line. This screen is
  // filmed, and a box saying "demo fixture" would be in the recording. The
  // button is only ever rendered when the address carries ?demo=1, so an
  // ordinary applicant never sees it and there is nothing to explain away.
  const fixture = demoFixture();
  if (fixture) {
    const form = document.getElementById("applyForm");
    const bar = document.createElement("div");
    bar.className = "demo-fill";
    bar.innerHTML =
      `<button type="button" class="btn-ghost" id="demoFill">Fill with example</button>`;
    form.parentNode.insertBefore(bar, form);
    document.getElementById("demoFill").addEventListener("click", () => {
      fillFromFixture(form, fixture.application);
      document.getElementById("demoFill").textContent = "Filled";
    });
  }
}

function collectApplication(form) {
  const v = (name) => {
    const el = form.elements[name];
    return el ? el.value.trim() : "";
  };
  const num = (name) => {
    const raw = v(name);
    return raw === "" ? null : Number(raw);
  };
  const orNull = (name) => (v(name) === "" ? null : v(name));

  const answers = {};
  for (const [name] of QUESTIONS) answers[name] = v(name);

  const accel_benefits = {};
  for (const [name] of BENEFITS) accel_benefits[name] = Number(v(`ben_${name}`));

  return {
    venture_name: v("venture_name"),
    answers,
    info_legal_status: v("info_legal_status"),
    info_venture_country_hq: v("info_venture_country_hq"),
    info_sector: v("info_sector"),
    info_has_website: Number(v("info_has_website")),
    fins_revenues_m1: num("fins_revenues_m1"),
    fins_revenues_sincefound: num("fins_revenues_sincefound"),
    inv_outequity_sincefound: num("inv_outequity_sincefound"),
    inv_ownmoney_sincefound: num("inv_ownmoney_sincefound"),
    inv_totaldebt_m1: num("inv_totaldebt_m1"),
    info_financial_goals: v("info_financial_goals"),
    info_target_margin: orNull("info_target_margin"),
    fins_ft_employees_m1: num("fins_ft_employees_m1"),
    fins_pt_employees_m1: num("fins_pt_employees_m1"),
    found_additional_cnt: num("found_additional_cnt"),
    found_name2_education: orNull("found_name2_education"),
    found_name3_education: orNull("found_name3_education"),
    found_name2_prior_np: num("found_name2_prior_np"),
    fins_profit_m1: orNull("fins_profit_m1"),
    accel_benefits,
  };
}

/** The one rule the API cannot check for us: a ranking must use each number once. */
function rankingProblem(benefits) {
  const given = Object.values(benefits);
  if (given.some((n) => !Number.isInteger(n) || n < 1 || n > 7)) {
    return "Rank every benefit with a whole number from 1 to 7.";
  }
  if (new Set(given).size !== 7) {
    return "Each number from 1 to 7 must be used exactly once in the ranking.";
  }
  return null;
}

async function submitApplication(event) {
  event.preventDefault();
  const form = event.target;
  const button = document.getElementById("submitBtn");
  const hint = document.getElementById("submitHint");
  const errorBox = document.getElementById("formError");
  errorBox.innerHTML = "";

  if (!form.checkValidity()) {
    form.reportValidity();
    return;
  }

  const payload = collectApplication(form);

  const rankIssue = rankingProblem(payload.accel_benefits);
  if (rankIssue) {
    errorBox.innerHTML = `<div class="banner banner-error">${esc(rankIssue)}</div>`;
    errorBox.scrollIntoView({ behavior: "smooth", block: "center" });
    return;
  }

  button.disabled = true;
  hint.textContent = "Submitting…";

  try {
    const created = await api("/applications", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    // The response carries a score. The founder is never shown it.
    sessionStorage.setItem("lastVenture", created.venture_name || "");
    navigate("/apply/done");
  } catch (err) {
    button.disabled = false;
    hint.textContent = "";
    errorBox.innerHTML = `
      <div class="banner banner-error">
        <strong>We couldn't submit that.</strong> ${esc(err.message)}
      </div>`;
    errorBox.scrollIntoView({ behavior: "smooth", block: "center" });
  }
}

function viewApplyDone() {
  roleBadge().textContent = "Apply";
  foot().innerHTML = "";
  app().className = "narrow";

  let name = "";
  try { name = sessionStorage.getItem("lastVenture") || ""; } catch (_) { /* private mode */ }

  app().innerHTML = `
    <div class="state">
      <div class="success-tick">✓</div>
      <h3>Your application is in${name ? `, ${esc(name)}` : ""}</h3>
      <p>
        A reviewer will read it. If they would like to know more, you will be sent
        a link to a short written interview.
      </p>
      <p class="hint">Nothing has been decided. No application is accepted or rejected automatically.</p>
    </div>`;
}

/* ------------------------------------------------------------------ *
 * Founder — the interview
 * ------------------------------------------------------------------ */

/* The interview is driven entirely through the application API, which owns the
 * link and forwards each action to the interview service. The founder's browser
 * never talks to that service directly.
 *
 *   status  preparing → ready → active → finished
 *
 * Every write carries `expected_revision`. If the server has moved on, it answers
 * 409 and we reload rather than overwrite — that is what stops a double-tap or a
 * retried request from being recorded twice.
 */

function newMessageId() {
  if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
  return "msg-" + Date.now() + "-" + Math.random().toString(16).slice(2, 10);
}

/* Start preparation without waiting for it.
 *
 * Deliberately fire-and-forget. The request will usually be cut off by a proxy
 * long before the model finishes, and that is fine -- the work continues
 * server-side. Anything thrown here is swallowed on purpose: whether
 * preparation is really progressing is answered by reading the interview, not
 * by whether this particular socket survived.
 */
function beginPreparation(id) {
  interviewAction(id, "prepare").catch(() => {});
}

/* Wait for preparation by polling, not by holding a request open.
 *
 * Re-reads the interview each time, which is also what keeps `expected_revision`
 * honest: a failed attempt advances the session, so replaying a revision we read
 * before it would be rejected as a conflict. That is the "interview state
 * conflicts with this request" message, and polling fresh state avoids it.
 */
const PREPARE_POLL_MS = 3000;
const PREPARE_GIVE_UP_MS = 12 * 60 * 1000;

async function awaitPreparation(id) {
  const started = Date.now();
  let kicked = false;
  for (;;) {
    const elapsed = Math.round((Date.now() - started) / 1000);
    const note = elapsed < 20
      ? "Reading your application\u2026"
      : `Reading your application\u2026 this usually takes a minute or two. (${elapsed}s)`;
    app().innerHTML = `<div class="state"><div class="spinner"></div>${esc(note)}</div>`;

    const link = await api(`/interviews/${encodeURIComponent(id)}`);
    const status = (link.session || {}).status;
    if (status !== "preparing") return link;

    // Only start the work if nobody else has. The reviewer's screen kicks this
    // off when it opens the interview, so by the time a founder arrives it is
    // usually already under way or done.
    if (!kicked && !(link.session || {}).model_calls?.length) {
      beginPreparation(id);
      kicked = true;
    }
    if (Date.now() - started > PREPARE_GIVE_UP_MS) {
      throw new Error("Preparation is taking longer than expected. It may still finish — reload this page in a few minutes.");
    }
    await new Promise((r) => setTimeout(r, PREPARE_POLL_MS));
  }
}

async function interviewAction(id, action, extra = {}) {
  // The scripted interview. `start` and `retry` just re-render; `answers`
  // moves one turn on, after a pause that stands in for the model thinking.
  const fixture = demoFixture();
  if (fixture && id === DEMO_INTERVIEW_ID) {
    const turn = demoTurn();
    if (action !== "answers") return demoLink(fixture, turn);
    await demoWait();
    const next = turn + 1;
    setDemoTurn(next);
    return demoLink(fixture, next);
  }

  const link = await api(`/interviews/${encodeURIComponent(id)}`);
  return api(`/interviews/${encodeURIComponent(id)}/${action}`, {
    method: "POST",
    body: JSON.stringify({ expected_revision: link.session.revision, ...extra }),
  });
}

async function viewInterview(id) {
  roleBadge().textContent = "Interview";
  foot().innerHTML = "";
  app().className = "narrow";

  // The scripted interview, for recording. Never reached without ?demo=1.
  const fixture = demoFixture();
  if (fixture && id === DEMO_INTERVIEW_ID) {
    renderInterview(id, demoLink(fixture, demoTurn()));
    return;
  }

  showLoading("Opening your interview…");

  let link;
  try {
    link = await apiWakingUp(`/interviews/${encodeURIComponent(id)}`, {}, () =>
      showLoading("Waking the interview up\u2026 this takes a few seconds the first time."));
  } catch (err) {
    showError("We couldn't open that interview", err.message);
    return;
  }

  if (link.reservation_status === "pending") {
    app().innerHTML = `
      <div class="state">
        <h3>Your interview isn't ready yet</h3>
        <p>The link exists but the interview hasn't been set up. Try again in a moment.</p>
      </div>`;
    return;
  }

  // "preparing" is work the service does before any question exists.
  //
  // This used to hold the POST open until the model finished, which was wrong
  // in two ways. Preparation has measured at 43s to 386s, while nginx gives up
  // on a proxied request well before the longest of those -- so the founder saw
  // "504 Gateway Time-out", and then "Something went wrong on our side", while
  // the work was still running and went on to succeed. We told a founder their
  // interview had failed when it had not.
  //
  // The service checkpoints every stage and keeps going after the client
  // disconnects, which is the property that makes the fix simple: start the
  // work, stop waiting on that one request, and ask how it is getting on.
  if (link.session && link.session.status === "preparing") {
    try {
      link = await awaitPreparation(id);
    } catch (err) {
      showError("We couldn't prepare your interview", err.message);
      return;
    }
  }

  renderInterview(id, link);
}

function renderInterview(id, link) {
  const s = link.session || {};
  const transcript = s.transcript || [];
  const asked = transcript.filter((e) => e.role === "interviewer").length;
  const maxTurns = s.max_turns || 12;
  const minutes = Math.round((s.time_target_seconds || 1200) / 60);

  const header = `
    <p class="eyebrow">Interview</p>
    <h2>A few follow-up questions</h2>
    <p class="lede">
      One question at a time, each chosen from what your application left open.
      It ends after ${maxTurns} questions or ${minutes} minutes, whichever comes first.
    </p>`;

  if (s.status === "ready") {
    app().innerHTML = `
      ${header}
      <div class="card">
        <h3>Ready when you are</h3>
        <p>Answer in your own words. There are no trick questions and nothing is timed per answer.</p>
        <div class="actions">
          <button class="btn-primary" id="startBtn">Start the interview</button>
        </div>
      </div>`;
    document.getElementById("startBtn").addEventListener("click", async (e) => {
      e.target.disabled = true;
      e.target.textContent = "Starting…";
      try {
        renderInterview(id, await interviewAction(id, "start"));
      } catch (err) {
        showError("We couldn't start the interview", err.message);
      }
    });
    return;
  }

  if (s.status === "finished") {
    app().innerHTML = `
      ${header}
      ${renderTranscript(transcript)}
      <div class="state">
        <div class="success-tick">✓</div>
        <h3>That's everything — thank you</h3>
        <p>Your answers go to the reviewer with your application. Nothing has been decided.</p>
      </div>`;
    return;
  }

  if (s.status === "error" || link.reservation_error) {
    app().innerHTML = `
      ${header}
      <div class="banner banner-error">
        Something went wrong on our side, and it was not your answer. You can try again.
      </div>
      ${renderTranscript(transcript)}
      <div class="actions"><button class="btn-ghost" id="retryBtn">Try again</button></div>`;
    document.getElementById("retryBtn").addEventListener("click", async () => {
      try {
        renderInterview(id, await interviewAction(id, "retry"));
      } catch (err) {
        showError("That didn't work either", err.message);
      }
    });
    return;
  }

  // active
  const question = s.pending_question;
  // The fixture's answer for this turn, with a button to drop it in. Typing a
  // 60-word answer on camera is dead air; pasting it by hand means finding the
  // right one in a file mid-take.
  const fixture = demoFixture();
  // The scripted answer for this turn. Reachable by keyboard only -- there is
  // no button, because the founder's screen is filmed and anything saying
  // "demo" on it would be in the recording. Alt+P fills the box.
  const scripted = fixture && id === DEMO_INTERVIEW_ID
    ? (fixture.interview[demoTurn()] || {}).answer
    : null;
  app().innerHTML = `
    ${header}
    <p class="meta" style="margin-bottom:18px">Question ${asked} of up to ${maxTurns}</p>
    ${renderTranscript(transcript.slice(0, -1))}
    <div class="card">
      <h3>${esc(question ? question.text : "Thinking of the next question…")}</h3>
      <div class="field" style="margin-top:14px">
        <label for="answer" class="sr-label">Your answer</label>
        <textarea id="answer" rows="6" placeholder="Answer in your own words…"></textarea>
      </div>
      <div id="answerError"></div>
      <div class="actions">
        <button class="btn-primary" id="sendBtn">Send answer</button>
        <button class="btn-ghost" id="skipBtn">I can't answer this</button>
        <button class="btn-ghost" id="endBtn">End the interview</button>
        <span class="hint" id="sendHint"></span>
      </div>
      <p class="hint">
        You can stop at any point. The reviewer sees what you answered, and the
        questions you did not reach are recorded as unexplored rather than as
        anything against you.
      </p>
    </div>`;

  if (scripted) {
    // Ctrl+Shift+P -- invisible on camera, instant to use. Nothing on the page
    // advertises it, so a visitor who somehow reached this address with the
    // parameter set would see an ordinary interview screen.
    //
    // Matched on event.code, the PHYSICAL key, not event.key: on macOS a
    // modifier changes the character a key produces (Option+P gives a Greek
    // pi), so matching the character would never fire there.
    const fill = (event) => {
      if (!event.ctrlKey || !event.shiftKey || event.code !== "KeyP") return;
      event.preventDefault();
      const box = document.getElementById("answer");
      if (!box) return;
      box.value = scripted;
      box.focus();
    };
    document.addEventListener("keydown", fill);
  }

  const send = async (skip) => {
    const text = document.getElementById("answer").value.trim();
    const box = document.getElementById("answerError");
    box.innerHTML = "";
    if (!skip && !text) {
      box.innerHTML = `<div class="banner banner-error">Write an answer first, or say you can't answer this one.</div>`;
      return;
    }
    document.getElementById("sendBtn").disabled = true;
    document.getElementById("skipBtn").disabled = true;
    document.getElementById("sendHint").textContent = "Sending…";
    try {
      const next = await interviewAction(id, "answers", {
        answer: skip ? "" : text,
        skip: !!skip,
        client_message_id: newMessageId(),
      });
      renderInterview(id, next);
      window.scrollTo(0, 0);
    } catch (err) {
      document.getElementById("sendBtn").disabled = false;
      document.getElementById("skipBtn").disabled = false;
      document.getElementById("sendHint").textContent = "";
      box.innerHTML = `<div class="banner banner-error">${esc(err.message)}</div>`;
    }
  };

  document.getElementById("sendBtn").addEventListener("click", () => send(false));
  document.getElementById("skipBtn").addEventListener("click", () => send(true));

  // "explicit_user_request" is one of the service's own finish reasons. Without
  // this the only ways out are the turn limit and the clock, which makes a
  // founder sit through questions they have nothing to add to.
  document.getElementById("endBtn").addEventListener("click", async (e) => {
    e.target.disabled = true;
    e.target.textContent = "Ending…";
    try {
      renderInterview(id, await interviewAction(id, "finish"));
      window.scrollTo(0, 0);
    } catch (err) {
      showError("We couldn't end the interview", err.message);
    }
  });
}

function renderTranscript(events) {
  if (!events || !events.length) return "";
  return `
    <div class="card">
      <fieldset>
        <legend>So far</legend>
        ${events.map((e) => `
          <div class="qa">
            <h3>${e.role === "interviewer" ? "Question" : "You said"}</h3>
            <p>${esc(e.text)}</p>
          </div>`).join("")}
      </fieldset>
    </div>`;
}

/* ------------------------------------------------------------------ *
 * Reviewer — the queue
 * ------------------------------------------------------------------ */

const DEFAULT_CAPACITY = 20;

/* Reviewer sign-in.
 *
 * This replaced HTTP basic auth on 8 December. The browser's pop-up could not
 * carry the product's name, could not say "that password was wrong", and could
 * not be signed out of without closing the browser.
 *
 * It is one shared password, not accounts -- the same thing basic auth gave us.
 * So it cannot say *which* reviewer did something, and the page says so rather
 * than implying otherwise.
 *
 * The cookie is HttpOnly, so this code cannot read it. Whether we are signed in
 * is a question for the server, which is why `requireReviewer` asks rather than
 * inspecting document.cookie.
 */
async function reviewerAuthState() {
  try {
    return await api("/auth/reviewer");
  } catch {
    // An older api-service has no such route. Treat that as "no gate", because
    // the alternative is locking a reviewer out of a working deployment.
    return { signed_in: true, configured: false };
  }
}

function renderSignIn(message = "") {
  app().className = "narrow";
  app().innerHTML = `
    <p class="eyebrow">Reviewer</p>
    <h2>Sign in</h2>
    <p class="lede">
      The reviewer side shows every applicant's answers, so it needs a password.
      The application form does not.
    </p>
    <form id="signInForm" class="card" style="margin-top:20px">
      <div class="field">
        <label for="reviewerPassword">Password</label>
        <input type="password" id="reviewerPassword" autocomplete="current-password" required autofocus>
      </div>
      <div id="signInError" class="banner banner-error" ${message ? "" : "hidden"}>${esc(message)}</div>
      <button type="submit" class="btn" id="signInButton" style="margin-top:14px">Sign in</button>
    </form>
    <p class="hint" style="margin-top:16px">
      One shared password for the whole review team — it identifies the team, not a person.
    </p>`;

  document.getElementById("signInForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = document.getElementById("signInButton");
    const box = document.getElementById("signInError");
    button.disabled = true;
    button.textContent = "Signing in…";
    try {
      await api("/auth/reviewer", {
        method: "POST",
        body: JSON.stringify({ password: document.getElementById("reviewerPassword").value }),
      });
      // render(), not route(): the router here is render(), reading
      // window.location. Signing in does not change the URL, so re-rendering
      // the current one is exactly right -- it lands the reviewer on the page
      // they asked for rather than bouncing them to the queue.
      render();
    } catch (err) {
      box.hidden = false;
      box.textContent = err.message || "That password is not right.";
      button.disabled = false;
      button.textContent = "Sign in";
      document.getElementById("reviewerPassword").select();
    }
  });
}

/* Returns true when the caller may carry on. Renders the form and returns
 * false otherwise, so every reviewer view starts with the same one-liner.
 */
async function requireReviewer() {
  const state = await reviewerAuthState();
  if (state.signed_in) return true;
  if (!state.configured) {
    showError("Reviewer sign-in is not set up", "This deployment has no reviewer password configured, so the queue cannot be opened.");
    return false;
  }
  renderSignIn();
  return false;
}

async function signOutReviewer() {
  try {
    await api("/auth/reviewer/logout", { method: "POST" });
  } catch { /* already gone; the form below is the point */ }
  renderSignIn("You are signed out.");
}

async function viewReview() {
  if (!(await requireReviewer())) return;
  roleBadge().textContent = "Reviewer";
  // Signing out is part of having a real sign-in: under basic auth the only way
  // out was to close the browser, which is no answer on a shared machine.
  foot().innerHTML = `Ranking only. No application is accepted or rejected automatically.
    <button type="button" class="link-button" id="signOut">Sign out</button>`;
  foot().querySelector("#signOut").addEventListener("click", signOutReviewer);
  app().className = "";

  const url = new URL(window.location.href);
  const capacity = Number(url.searchParams.get("capacity")) || DEFAULT_CAPACITY;

  app().innerHTML = `
    <p class="eyebrow">Reviewer</p>
    <h2>The queue</h2>
    <p class="lede">
      Every application in this cycle, highest score first. The score is the model's
      estimate out of 100 — it says where to read first, nothing more. You decide
      how far down to go.
    </p>

    <div class="queue-controls">
      <div class="field">
        <label for="capacity">Interview capacity</label>
        <input type="number" id="capacity" min="1" max="1000" step="1" value="${capacity}">
      </div>
      <button class="btn-ghost" id="applyCapacity">Update</button>
      <span class="hint">How many you have room to interview. The line is drawn here.</span>
    </div>

    <div id="queueBody">
      <div class="state"><div class="spinner"></div>Loading the queue…</div>
    </div>`;

  const onUpdate = () => {
    const next = Number(document.getElementById("capacity").value) || DEFAULT_CAPACITY;
    navigate(`/review?capacity=${next}`);
  };
  document.getElementById("applyCapacity").addEventListener("click", onUpdate);
  document.getElementById("capacity").addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); onUpdate(); }
  });

  const body = document.getElementById("queueBody");
  // Ask for more than the cut-off so the reviewer can look past it.
  const limit = Math.min(1000, Math.max(capacity * 2, capacity + 10));

  try {
    const rows = await api(`/applications?limit=${limit}`);
    body.innerHTML = renderQueue(rows, capacity);
  } catch (err) {
    body.innerHTML = `
      <div class="state">
        <h3>The queue could not be loaded</h3>
        <p>${esc(err.message)}</p>
        <p class="hint">The API should be at <span class="meta">${esc(API)}</span>. Is it running?</p>
      </div>`;
  }
}

function renderQueue(rows, capacity) {
  if (!rows.length) {
    return `
      <div class="state">
        <h3>No applications yet</h3>
        <p>When founders submit, they appear here in score order.</p>
      </div>`;
  }

  const row = (r) => `
    <a class="row" href="/review/${encodeURIComponent(r.id)}" data-link>
      <span class="rank">${r.rank}</span>
      <span class="vname">${esc(r.venture_name)}</span>
      <span class="score">${r.score}<span class="bar"><span style="width:${Math.max(0, Math.min(100, r.score))}%"></span></span></span>
      <span class="when">${esc(fmtDate(r.created_at))}</span>
    </a>`;

  const above = rows.filter((r) => r.rank <= capacity);
  const below = rows.filter((r) => r.rank > capacity);

  return `
    <div class="rows">
      <div class="row row-head">
        <span>Rank</span><span>Venture</span><span>Score</span><span>Submitted</span>
      </div>
      ${above.map(row).join("")}
      ${below.length ? `<div class="cutoff">Capacity reached at ${capacity}. Everything below is still readable.</div>` : ""}
      ${below.map(row).join("")}
    </div>
    <p class="hint">${rows.length} shown. Raise the capacity to see further down.</p>`;
}

/* ------------------------------------------------------------------ *
 * Reviewer — one venture
 * ------------------------------------------------------------------ */

const FEATURE_LABELS = {
  info_legal_status: "Legal status",
  info_venture_country_hq: "HQ country",
  info_sector: "Sector",
  info_has_website: "Has a website",
  fins_revenues_m1: "Revenue last year",
  fins_revenues_sincefound: "Revenue since founding",
  inv_outequity_sincefound: "Outside equity raised",
  inv_ownmoney_sincefound: "Own money invested",
  inv_totaldebt_m1: "Total debt last year",
  info_financial_goals: "Financial goal",
  info_target_margin: "Target margin",
  fins_profit_m1: "Profit margin last year",
  fins_ft_employees_m1: "Full-time employees",
  fins_pt_employees_m1: "Part-time employees",
  found_additional_cnt: "Additional founders",
  found_name2_education: "Second founder's education",
  found_name3_education: "Third founder's education",
  found_name2_prior_np: "Co-founder's prior nonprofits",
};

async function viewOne(id) {
  // Gated for the same reason as the queue: this page shows one applicant's
  // answers in full. A deep link to it must not be a way around sign-in.
  if (!(await requireReviewer())) return;
  roleBadge().textContent = "Reviewer";
  foot().innerHTML = "";
  app().className = "";
  showLoading("Loading the application…");

  let data;
  try {
    data = await api(`/applications/${encodeURIComponent(id)}`);
  } catch (err) {
    showError("That application could not be loaded", err.message, "/review");
    return;
  }

  const questionLabel = Object.fromEntries(QUESTIONS.map(([k, q]) => [k, q]));
  const answers = data.answers || {};
  const features = data.features || {};

  const featureRows = Object.entries(FEATURE_LABELS)
    .filter(([key]) => features[key] !== undefined && features[key] !== null)
    .map(([key, label]) => `
      <tr><td>${esc(label)}</td><td>${esc(formatFeature(key, features[key]))}</td></tr>`)
    .join("");

  app().innerHTML = `
    <p><a href="/review" data-link>← Back to the queue</a></p>

    <div class="card">
      <div class="detail-head">
        <div>
          <p class="eyebrow">Application</p>
          <h2 style="margin-bottom:4px">${esc(data.venture_name)}</h2>
          <p class="meta">submitted ${esc(fmtDate(data.created_at))} · ${esc(data.model_version || "model unknown")}</p>
        </div>
        <div style="margin-left:auto;text-align:right">
          <div class="bigscore">${data.score}</div>
          <p class="meta">out of 100</p>
        </div>
      </div>
    </div>

    <div class="card">
      <fieldset>
        <legend>In the founder's own words</legend>
        ${QUESTIONS.map(([key]) => `
          <div class="qa">
            <h3>${esc(questionLabel[key])}</h3>
            <p>${esc(answers[key] || "—")}</p>
          </div>`).join("")}
      </fieldset>
    </div>

    <div class="card">
      <fieldset>
        <legend>What the model read</legend>
        ${featureRows ? `<table class="features">${featureRows}</table>`
                      : `<p class="hint">No structured fields recorded.</p>`}
      </fieldset>
    </div>

    <div class="card">
      <fieldset>
        <legend>Interview</legend>
        <div id="interviewPanel">
          <p class="hint" style="margin-bottom:14px">
            An interview asks this founder about whatever their application left open.
            Opening it here creates the invitation if one does not exist yet.
          </p>
          <div class="actions">
            <button class="btn-ghost" id="openInterview">Open interview</button>
          </div>
        </div>
      </fieldset>
    </div>`;

  document.getElementById("openInterview").addEventListener("click",
    () => openInterviewPanel(id, data.venture_name));
}

/* The reviewer's side of the interview.
 *
 * There is no "get the interview for this application" route; POST /interviews is
 * idempotent and returns the existing link with 200 if there is one, so that is
 * what we call. It is a button rather than something the page does on load,
 * because opening a page should not create anything.
 */
async function openInterviewPanel(applicationId, ventureName) {
  const panel = document.getElementById("interviewPanel");

  // The scripted interview, for recording. Only for the fixture's own venture,
  // and only with ?demo=1 -- every other application on the page behaves
  // normally, so a reviewer looking at real applications sees real state.
  const fixture = demoFixture();
  if (fixture && ventureName === fixture.application.venture_name) {
    const link = `${window.location.origin}/interview/${DEMO_INTERVIEW_ID}?demo=1`;
    const head = `
      <p class="meta" style="margin-bottom:6px">Founder's link</p>
      <input readonly value="${esc(link)}" onclick="this.select()" style="margin-bottom:18px">`;

    // The report appears only once the interview has actually been done. Before
    // that the panel says what the real one says while an interview is in
    // flight -- so the walk has to happen in order, and the reviewer screen is
    // never showing findings for an interview nobody has sat yet.
    if (!demoFinished()) {
      panel.innerHTML = `${head}
        <div class="banner banner-note">
          This interview is <strong>waiting on the founder</strong>. The findings
          appear here once they have finished.
        </div>`;
      return;
    }

    const transcript = [];
    for (const turn of fixture.interview) {
      transcript.push({ role: "interviewer", text: turn.question });
      transcript.push({ role: "founder", text: turn.answer });
    }
    panel.innerHTML = head + renderReport(fixture.report, transcript);
    return;
  }

  panel.innerHTML = `<div class="state"><div class="spinner"></div>Opening…</div>`;

  let link;
  const waking = () => { panel.innerHTML = `<div class="state"><div class="spinner"></div>The interview service was asleep. Waking it up\u2026</div>`; };
  try {
    link = await apiWakingUp("/interviews", {
      method: "POST",
      body: JSON.stringify({ application_id: applicationId }),
    }, waking);
    // POST only carries the session when it has just reserved one. Asked again
    // for an interview that already exists, it answers 200 with session: null,
    // so read the link to find out where the interview actually got to.
    if (!link.session && link.session_id) {
      link = await apiWakingUp(`/interviews/${encodeURIComponent(link.id)}`, {}, waking);
    }
  } catch (err) {
    panel.innerHTML = `<div class="banner banner-error">${esc(err.message)}</div>`;
    return;
  }

  // A saved invitation can still lack an upstream session. Only another
  // reservation attempt can repair it. Do not send a founder to a dead link.
  if (!link.session_id) {
    panel.innerHTML = `
      <p class="banner banner-note">The invitation is saved, but the interview could not be reserved yet.</p>
      <button type="button" class="btn-ghost" id="retryInvitation">Retry invitation</button>`;
    panel.querySelector("#retryInvitation").addEventListener("click", () =>
      openInterviewPanel(applicationId, ventureName));
    return;
  }

  const status = (link.session && link.session.status) || link.reservation_status;
  const founderLink = `${window.location.origin}/interview/${encodeURIComponent(link.id)}`;

  // Warm it now, so the founder does not wait.
  //
  // Preparation takes minutes and does not need the founder present -- it reads
  // the application, which is already submitted. Starting it here means the
  // question is usually waiting by the time they open their link. Not awaited:
  // the reviewer should not sit watching a spinner either.
  if (status === "preparing" && !(link.session || {}).model_calls?.length) {
    beginPreparation(link.id);
  }

  panel.innerHTML = `
    <label class="meta" for="founderLink">Founder's link</label>
    <input id="founderLink" readonly value="${esc(founderLink)}" onclick="this.select()">
    <div class="review-heading">
      <h3>Reviewer summary</h3>
      <button type="button" class="btn-ghost" id="refreshReview">Refresh summary</button>
    </div>
    <div id="reviewContent" aria-live="polite"></div>`;

  const content = panel.querySelector("#reviewContent");
  const refresh = panel.querySelector("#refreshReview");
  const path = `/interviews/${encodeURIComponent(link.id)}`;
  // Refresh only reads saved data. It must never reserve, prepare or answer.
  async function update(snapshot) {
    refresh.disabled = true;
    content.innerHTML = '<p class="hint">Reading the saved interview…</p>';
    try {
      const current = snapshot || await apiWakingUp(path);
      content.innerHTML = await readReviewerSummary(current);
    } catch (err) {
      if ((err.status === 401 || err.status === 403) && panel.isConnected) {
        renderSignIn("Please sign in again to read the interview.");
      } else {
        content.innerHTML = '<div class="banner banner-note">The interview is unavailable. Refresh to try again.</div>';
      }
    } finally {
      refresh.disabled = false;
    }
  }
  refresh.addEventListener("click", () => update());
  await update(link);
}

async function readReviewerSummary(link) {
  const session = link.session;
  if (!session || session.status === "preparing") {
    return `<div class="banner banner-note">${session ? "Preparing the interview." : "The invitation is pending."}
      Refresh to check progress.</div>`;
  }
  const inconsistent = '<div class="banner banner-note">The interview changed. Refresh to load a consistent summary.</div>';
  if (!link.session_id || session.session_id !== link.session_id) return inconsistent;
  let summary = "";
  try {
    const data = await apiWakingUp(`/interviews/${encodeURIComponent(link.id)}/reviewer`);
    const view = data?.reviewer;
    // An answer may arrive between GETs. Never pair its assessment with an older transcript.
    if (view && (data.id !== link.id || data.application_id !== link.application_id ||
        data.session_id !== link.session_id || view.session_id !== link.session_id ||
        data.revision !== session.revision || view.revision !== session.revision ||
        view.status !== session.status)) {
      return inconsistent;
    }
    if (view) summary = window.renderReviewerSummary(view, esc);
  } catch (err) {
    if (err.status === 401 || err.status === 403) throw err;
    // Keep the transcript usable without promoting unchecked claims from /report.
  }
  const events = session.transcript || [];
  return `${summary || '<div class="banner banner-note">No reviewer summary is available. Refresh to try again.</div>'}
    ${session.stop_reason ? `<p class="hint">Interview ended because ${esc(STOP_REASONS[session.stop_reason] || "the interview closed")}.</p>` : ""}
    ${events.length ? renderExchange(events, !summary) : ""}`;
}

function renderExchange(events, expanded) {
  return `<details style="margin-top:20px"${expanded ? " open" : ""}>
    <summary>Full transcript</summary>
    ${events.map((e) => `
      <div class="qa" style="margin-top:16px">
        <h3>${e.role === "interviewer" ? "Asked" : e.skip ? "Founder skipped" : "The founder answered"}</h3>
        <p>${esc(e.text)}</p>
      </div>`).join("")}
  </details>`;
}

const STOP_REASONS = {
  explicit_user_request: "the founder chose to stop",
  turn_limit: "the twelve-question limit was reached",
  elapsed_target: "the time ran out",
  sufficiently_characterized: "there was enough to go on",
  no_feasible_material_action: "there was nothing useful left to ask",
};

// The recording fixture has its own report and no backend session.
function renderReport(payload, transcript) {
  const report = payload.report || {};
  const criteria = report.criteria || [];
  const claims = report.claims || [];
  const asked = transcript.filter((e) => e.role === "interviewer").length;
  const answered = transcript.filter((e) => e.role === "founder").length;

  // A claim from the interview is the founder's answer text, stored verbatim --
  // the service does not paraphrase, so there is no finding to show that the
  // exchange does not already say. Rather than relabel the transcript as
  // analysis, the page says what the interview did and did not produce.
  const paraphrased = claims.filter(
    (c) => c.source_type === "interview" &&
           (c.statement || c.proposition) &&
           (c.statement || c.proposition).trim() !== (c.quote || "").trim());

  const concerns = criteria.flatMap((c) => c.concerns || []);
  const askedButOpen = criteria.filter((c) => c.coverage === "partial");
  const neverAsked = criteria.filter((c) => c.coverage === "unexplored");

  const bullets = (items) =>
    `<ul style="margin:6px 0 0 18px;padding:0">${items.map((i) => `<li>${i}</li>`).join("")}</ul>`;

  const findings = paraphrased.length
    ? `<fieldset style="margin-top:4px">
         <legend>What the interview established</legend>
         ${bullets(paraphrased.map((c) =>
           `${esc(c.statement || c.proposition)}<br><span class="hint">\u201c${esc(c.quote || "")}\u201d</span>`))}
       </fieldset>`
    : `<div class="banner banner-error">
         <strong>No summary was produced.</strong> The interview asked ${asked}
         question${asked === 1 ? "" : "s"} and recorded ${answered}
         answer${answered === 1 ? "" : "s"}, but it did not distil them into findings
         \u2014 so there is nothing here that reading the exchange below would not tell
         you. Judge this on the application and the founder's answers.
       </div>`;

  const openBlock = `
    ${askedButOpen.length ? `
      <p style="margin:0"><strong>Asked, not resolved</strong></p>
      ${bullets(askedButOpen.map((c) => esc(c.definition || c.criterion_id)))}` : ""}
    ${neverAsked.length ? `
      <p style="margin:12px 0 0"><strong>Never asked about</strong></p>
      ${bullets(neverAsked.map((c) => esc(c.definition || c.criterion_id)))}
      <p class="hint" style="margin:6px 0 0">
        Not asked is not the same as not true. These are gaps in the interview,
        not marks against the venture.
      </p>` : ""}
    ${!askedButOpen.length && !neverAsked.length
      ? `<p class="hint" style="margin:0">Every area was covered.</p>` : ""}`;

  return `
    <div class="banner banner-note">
      <strong>${asked} question${asked === 1 ? "" : "s"} asked, ${answered} answered.</strong>
      Ended because
      ${esc(STOP_REASONS[report.stop_reason] || report.stop_reason || "the interview closed")}.
    </div>

    ${findings}

    ${concerns.length ? `
      <fieldset style="margin-top:18px">
        <legend>Concerns raised</legend>
        ${bullets(concerns.map(esc))}
      </fieldset>` : ""}

    <fieldset style="margin-top:18px">
      <legend>Still open</legend>
      ${openBlock}
    </fieldset>

    ${renderExchange(transcript, !paraphrased.length)}

    <div class="banner banner-note" style="margin-top:20px">
      <strong>What this is not.</strong> The founder's answers are recorded as they said
      them. Nothing here has been independently checked, and this does not recommend a
      decision.
    </div>`;
}

function formatFeature(key, value) {
  if (key === "info_has_website") return value ? "Yes" : "No";
  if (typeof value === "number" && /^(fins_rev|inv_)/.test(key)) {
    return "$" + value.toLocaleString();
  }
  return value;
}

/* ------------------------------------------------------------------ *
 * Routing
 * ------------------------------------------------------------------ */

const ROUTES = [
  [/^\/apply\/done\/?$/, () => viewApplyDone()],
  [/^\/apply\/?$/, () => viewApply()],
  [/^\/interview\/([^/]+)\/?$/, (m) => viewInterview(decodeURIComponent(m[1]))],
  [/^\/review\/([^/]+)\/?$/, (m) => viewOne(decodeURIComponent(m[1]))],
  [/^\/review\/?$/, () => viewReview()],
];

function render() {
  const path = window.location.pathname.replace(/\/{2,}/g, "/");

  if (path === "/" || path === "") {
    // The founder's front door. A reviewer is told /review directly; the
    // founder is never shown a way to it.
    window.history.replaceState({}, "", "/apply");
    return viewApply();
  }

  for (const [pattern, handler] of ROUTES) {
    const match = path.match(pattern);
    if (match) return handler(match);
  }

  roleBadge().textContent = "";
  app().className = "narrow";
  app().innerHTML = `
    <div class="state">
      <h3>Nothing here</h3>
      <p>That address does not match a page.</p>
      <p><a href="/apply" data-link>Go to the application form</a></p>
    </div>`;
}

function navigate(href) {
  // Carry ?demo=1 across in-app navigation. Without this the fixture switches
  // itself off the moment a reviewer clicks from the queue into an
  // application, which is exactly the walk the video records.
  let target = href;
  if (demoFixture() && !/[?&]demo=1\b/.test(href)) {
    target += (href.includes("?") ? "&" : "?") + "demo=1";
  }
  window.history.pushState({}, "", target);
  render();
  window.scrollTo(0, 0);
}

document.addEventListener("click", (event) => {
  const link = event.target.closest("a[data-link]");
  if (!link) return;
  event.preventDefault();
  navigate(link.getAttribute("href"));
});

window.addEventListener("popstate", render);

render();
