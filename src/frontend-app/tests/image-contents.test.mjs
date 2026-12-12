/* Every script the page loads has to be in the image.
 *
 * The Dockerfile names its files one by one rather than copying the folder,
 * which keeps tests and scratch files out of the image. The cost is that
 * adding a file and forgetting that line produces an image that builds, passes
 * every test, and then 404s the script in a browser -- where the only symptom
 * is a feature quietly not working.
 *
 * The same mistake cost a deploy on the API service on 8 December. This checks
 * the front end cannot repeat it.
 */

import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..");

const dockerfile = readFileSync(join(root, "Dockerfile"), "utf8");
const indexHtml = readFileSync(join(root, "index.html"), "utf8");

/** Files the Dockerfile copies into the served directory. */
function copiedFiles() {
  const copied = new Set();
  for (const line of dockerfile.split("\n")) {
    const text = line.trim();
    if (!text.toUpperCase().startsWith("COPY ") || text.includes("--from=")) continue;
    if (!text.includes("/usr/share/nginx/html")) continue;
    for (const token of text.split(/\s+/).slice(1, -1)) copied.add(token);
  }
  return copied;
}

test("every local script the page loads is copied into the image", () => {
  const copied = copiedFiles();
  const srcs = [...indexHtml.matchAll(/<script\s+src="\/([^"]+)"/g)].map((m) => m[1]);

  assert.ok(srcs.length > 0, "expected index.html to load at least one script");
  for (const src of srcs) {
    assert.ok(
      copied.has(src),
      `index.html loads /${src}, but the Dockerfile does not COPY it into the served directory`,
    );
  }
});

test("every local stylesheet the page loads is copied into the image", () => {
  const copied = copiedFiles();
  const hrefs = [...indexHtml.matchAll(/<link[^>]+href="\/([^"]+)"/g)].map((m) => m[1]);
  for (const href of hrefs) {
    assert.ok(
      copied.has(href),
      `index.html loads /${href}, but the Dockerfile does not COPY it`,
    );
  }
});
