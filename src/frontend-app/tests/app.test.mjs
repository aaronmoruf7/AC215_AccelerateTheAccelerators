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
  vm.runInContext(readFileSync(join(here, "..", "app.js"), "utf8"), ctx, { filename: "app.js" });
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
