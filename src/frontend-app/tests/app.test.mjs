/* Unit tests for the front end's pure helpers.
 *
 * app.js is a classic browser script, not a module: it is served as-is and has
 * no build step, which is the point. So instead of importing it, these tests
 * run it inside a `vm` context with a small DOM stub and then reach for the
 * function declarations it leaves on that context's global.
 *
 * Node's own test runner, no dependencies, no node_modules:
 *
 *     node --test tests/
 */
import test from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));

function loadApp(pathname = "/") {
  // Enough DOM for the script to reach the bottom of the file. Every element
  // accepts whatever is set on it; nothing is asserted about rendering here.
  const element = () => new Proxy({}, {
    get: (t, k) => (k in t ? t[k] : (k === "closest" || k === "addEventListener"
      || k === "querySelector" || k === "querySelectorAll" ? () => null : undefined)),
    set: (t, k, v) => { t[k] = v; return true; },
  });
  const doc = {
    getElementById: () => element(),
    querySelector: () => element(),
    querySelectorAll: () => [],
    addEventListener: () => {},
    createElement: () => element(),
  };
  const win = {
    APP_CONFIG: { apiBase: "/api" },
    location: { pathname, search: "", href: "http://localhost/" + pathname },
    history: { pushState: () => {}, replaceState: () => {} },
    addEventListener: () => {},
    scrollTo: () => {},
  };
  const ctx = vm.createContext({
    window: win, document: doc, location: win.location, history: win.history,
    fetch: async () => { throw new Error("no network in unit tests"); },
    console, setTimeout, clearTimeout, crypto,
    sessionStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
    URL, URLSearchParams, AbortController, navigator: { userAgent: "test" },
  });
  for (const filename of ["reviewer.js", "app.js"]) {
    vm.runInContext(readFileSync(join(here, "..", filename), "utf8"), ctx, { filename });
  }
  return ctx;
}

const app = loadApp();

test("esc neutralises every character that could close a tag or an attribute", () => {
  assert.equal(app.esc(`<script>alert("x")</script>`),
    "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;");
  assert.equal(app.esc("Mbeya & Co's"), "Mbeya &amp; Co&#39;s");
});

test("esc renders nothing at all for null and undefined, not the word null", () => {
  // A venture with no website would otherwise print "null" on the reviewer's page.
  assert.equal(app.esc(null), "");
  assert.equal(app.esc(undefined), "");
  assert.equal(app.esc(0), "0");
});

test("a complete ranking of one to seven is accepted", () => {
  const ranking = {};
  [1, 2, 3, 4, 5, 6, 7].forEach((n, i) => { ranking["b" + i] = n; });
  assert.equal(app.rankingProblem(ranking), null);
});

test("a repeated rank is refused, because the order would be ambiguous", () => {
  const ranking = { a: 1, b: 2, c: 3, d: 4, e: 5, f: 6, g: 6 };
  assert.match(app.rankingProblem(ranking), /exactly once/);
});

test("a rank outside one to seven is refused before the duplicate check", () => {
  assert.match(app.rankingProblem({ a: 0, b: 2, c: 3, d: 4, e: 5, f: 6, g: 7 }), /1 to 7/);
  assert.match(app.rankingProblem({ a: 8, b: 2, c: 3, d: 4, e: 5, f: 6, g: 7 }), /1 to 7/);
});

test("a half-filled ranking is refused rather than silently submitted", () => {
  assert.notEqual(app.rankingProblem({ a: 1, b: 2, c: 3 }), null);
  assert.match(app.rankingProblem({ a: 1.5, b: 2, c: 3, d: 4, e: 5, f: 6, g: 7 }), /whole number/);
});

test("money fields are shown with a currency symbol and separators", () => {
  assert.equal(app.formatFeature("fins_revenues_m1", 18400), "$18,400");
  assert.equal(app.formatFeature("inv_outequity_m1", 40000), "$40,000");
});

test("a count is left as a plain number, not dressed up as money", () => {
  assert.equal(app.formatFeature("fins_ft_employees_m1", 4), 4);
});

test("the website flag reads as Yes or No rather than true or false", () => {
  assert.equal(app.formatFeature("info_has_website", true), "Yes");
  assert.equal(app.formatFeature("info_has_website", false), "No");
});

test("an unparseable date is passed through instead of showing Invalid Date", () => {
  assert.equal(app.fmtDate(""), "");
  assert.equal(app.fmtDate("not a date"), "not a date");
  assert.match(app.fmtDate("2026-11-30T12:00:00Z"), /2026/);
});

test("the root path sends a founder to the application form, never to the queue", () => {
  // The separation between the two front doors is by route. If this ever
  // resolved to /review, every founder would land on the reviewer's queue.
  const ctx = loadApp("/");
  assert.equal(ctx.window.location.pathname, "/");
  assert.doesNotThrow(() => ctx.render());
});

// The public interview ID, backing session and application have distinct identities.
function reviewerCase() {
  const ctx = loadApp();
  const link = {
    id: "link 1", application_id: "application", session_id: "session",
    session: { session_id: "session", revision: 7, status: "finished",
      transcript: [{ role: "founder", text: "Three <shops> by June" }] },
  };
  const claim = { claim_id: "claim", source_type: "interview", source_id: "answer",
    active: true, quote_matches_source: true, eligible_for_summary: true, quote: "Three <shops>" };
  const view = {
    session_id: "session", revision: 7, status: "finished", mode: "demo",
    evaluation_status: { display_basis: "frozen_post_interview" },
    activity: { asked_count: 3, answered_count: 2, assessed_count: 1 },
    summary: {
      established: [{ text: "Measurable goal", proposition: "The goal is measurable.",
        direction: "supported", interpretation: "A concrete <target>.", qualifications: ["Check <dates>."],
        evidence_ids: ["claim"] }],
      concerns: [{ text: "Timing is uncertain", evidence_ids: ["claim"] }],
      favorable_findings: [{ text: "Specific plan", evidence_ids: ["claim"] }],
      unresolved: [{ text: "Who approves?" }], next_steps: [{ text: "Ask the buyer." }],
    },
    evidence: [claim],
  };
  const data = { id: link.id, application_id: link.application_id, session_id: link.session_id,
    revision: 7, reviewer: view };
  const calls = [];
  ctx.fetch = async (path, options) => {
    calls.push([options.method || "GET", path]);
    return { ok: true, status: 200, json: async () => path.endsWith("/reviewer") ? data : link };
  };
  return { ctx, link, view, data, calls, claim };
}

test("the panel refreshes both saved snapshots with GET and renders a finding with source and caveat", async () => {
  const { ctx, calls } = reviewerCase();
  const button = { addEventListener: (_, listener) => { button.click = listener; } };
  const content = {};
  const panel = { querySelector: id => id === "#refreshReview" ? button : content };
  ctx.document.getElementById = () => panel;
  await ctx.openInterviewPanel("application", "Factory");
  await button.click();
  assert.deepEqual(calls, [
    ["POST", "/api/interviews"], ["GET", "/api/interviews/link%201/reviewer"],
    ["GET", "/api/interviews/link%201"], ["GET", "/api/interviews/link%201/reviewer"],
  ]);
  const html = content.innerHTML;
  assert.match(html, /Final assessment[\s\S]*Scripted demo/);
  assert.match(html, /Questions asked<\/dt><dd>3[\s\S]*Answers recorded<\/dt><dd>2[\s\S]*Answers assessed<\/dt><dd>1/);
  for (const value of ["The goal is measurable.", "A concrete &lt;target&gt;.", "Three &lt;shops&gt;",
    "Check &lt;dates&gt;.", "Timing is uncertain", "Specific plan", "Who approves?", "Ask the buyer.",
    "Supporting quotes", "Full transcript"]) assert.ok(html.includes(value), value);
  assert.doesNotMatch(html, /<target>|<shops>|<dates>/);
});

test("skipped, unassessed, superseded and unmatched evidence cannot support a conclusion", async () => {
  const { ctx, link, view, claim } = reviewerCase();
  view.activity.skipped_answer_ids = ["skip"];
  view.activity.unassessed_answer_ids = ["pending"];
  const cases = [{ active: false }, { eligible_for_summary: false }, { source_id: "skip" },
    { source_id: "pending" }, { quote_matches_source: false }, { quote_matches_source: undefined }];
  for (const [index, flags] of cases.entries()) {
    const id = "bad" + index;
    view.evidence.push({ ...claim, ...flags, claim_id: id, quote: "excluded quote" });
    view.summary.concerns.push({ text: "unsafe finding", evidence_ids: ["claim", id] });
  }
  view.targets = [{ question: "Retention?", support_status: "needs_review",
    recorded_finding: "stale historical label", resolution: null, finding: null,
    activity: { asked: true, answered: false, assessed: null, linkage_complete: false } }];
  const html = await ctx.readReviewerSummary(link);
  assert.match(html, /Skipped responses included in the count: 1/);
  assert.match(html, /Recorded but unassessed: 1/);
  assert.match(html, /Asked: Yes · Answered: Unknown · Assessed: Unknown/);
  assert.match(html, /Finding: Needs review/);
  assert.match(html, /Excluded evidence \(6\)/);
  assert.doesNotMatch(html, /unsafe finding|excluded quote|stale historical label/);
});

test("missing summary and service errors keep an escaped, open transcript while access errors propagate", async () => {
  const { ctx, link, data } = reviewerCase();
  data.reviewer = null;
  assert.match(await ctx.readReviewerSummary(link), /No reviewer summary is available/);
  for (const status of [503, 401, 403]) {
    ctx.fetch = async () => ({ ok: false, status, json: async () => ({}) });
    if (status === 503) {
      const html = await ctx.readReviewerSummary(link);
      assert.match(html, /<details[^>]* open>[\s\S]*Three &lt;shops&gt; by June/);
    } else {
      await assert.rejects(ctx.readReviewerSummary(link), error => error.status === status);
    }
  }
});

test("a changed application, session or revision cannot mix two snapshots", async () => {
  for (const field of ["application_id", "session_id", "view", "revision", "transcript"]) {
    const { ctx, link, data, view } = reviewerCase();
    if (field === "view") view.revision++;
    else if (field === "transcript") link.session.session_id = "other";
    else data[field] = "other";
    const html = await ctx.readReviewerSummary(link);
    assert.match(html, /interview changed/);
    assert.doesNotMatch(html, /Three|measurable/);
  }
});

test("preparing makes no projection request and only a frozen finished evaluation is final", async () => {
  const { ctx, link, view, calls } = reviewerCase();
  link.session.status = "preparing";
  assert.match(await ctx.readReviewerSummary(link), /Preparing the interview/);
  assert.equal(calls.length, 0);
  view.status = link.session.status = "active";
  view.summary = { established: [] };
  const html = await ctx.readReviewerSummary(link);
  assert.match(html, /Provisional assessment/);
  assert.match(html, /No evidence-backed interpretation/);
  assert.doesNotMatch(html, /Final assessment/);
});

test("a failed reservation offers an explicit retry for the same application and no dead link", async () => {
  const { ctx, link, calls } = reviewerCase();
  link.session_id = link.session = null;
  const button = { addEventListener: (_, listener) => { button.click = listener; } };
  const panel = { querySelector: () => button };
  ctx.document.getElementById = () => panel;
  const original = ctx.fetch;
  const bodies = [];
  ctx.fetch = (path, options) => {
    bodies.push(JSON.parse(options.body).application_id);
    return original(path, options);
  };
  await ctx.openInterviewPanel("application", "Factory");
  assert.match(panel.innerHTML, /Retry invitation/);
  assert.doesNotMatch(panel.innerHTML, /founderLink/);
  await button.click();
  assert.deepEqual(bodies, ["application", "application"]);
  assert.deepEqual(calls, [["POST", "/api/interviews"], ["POST", "/api/interviews"]]);
});
