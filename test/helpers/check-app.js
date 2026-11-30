#!/usr/bin/env node
// `npm run check:app` — after a Claude Code update, tells whether the panel
// the tests mirror (fixtures/claude-code-2.1.332.css + helpers/app.js) still
// matches the newest installed Claude Code. Exit code 1 means: re-check the
// DOM and refresh the fixtures before trusting the browser tests.
const fs = require("fs");
const os = require("os");
const path = require("path");
const { APP_CSS } = require("./app");

const BLOCK_RE = /\r?\n?\/\*CLAUDE-ARABIC-FIX-BEGIN\*\/[\s\S]*?\/\*CLAUDE-ARABIC-FIX-END\*\/\r?\n?/g;

// Facts about the DOM that helpers/app.js reproduces, as they appear in the
// minified bundle.
const DOM_FACTS = [
  ['user text is a <span dir="auto">', /u\("span",\{dir:"auto",children:/],
  ['the composer is contenteditable="plaintext-only"', /contentEditable:"plaintext-only"/],
  ["the composer paints its text in an aria-hidden mirror", /mentionMirror,"aria-hidden":"true"/],
  ["the markdown root is a <span>", /g\("span",\{ref:\w+,className:\w+\.root,"data-may-hold-math"/],
  ["tool calls render a <summary> row", /u\("summary",\{className:\w+\.toolSummary/],
  ["code blocks sit in a wrapper with a copy button", /className:\w+\.codeBlockWrapper/],
];

function newestClaude() {
  const root = path.join(os.homedir(), ".vscode", "extensions");
  const parse = (name) => (name.match(/^anthropic\.claude-code-(\d+)\.(\d+)\.(\d+)/) || []).slice(1).map(Number);
  const dirs = fs
    .readdirSync(root)
    .filter((n) => parse(n).length === 3)
    .sort((a, b) => {
      const [x, y] = [parse(a), parse(b)];
      return x[0] - y[0] || x[1] - y[1] || x[2] - y[2];
    });
  return dirs.length ? path.join(root, dirs[dirs.length - 1], "webview") : null;
}

function pristine(file) {
  const bak = file + ".bak";
  return (fs.existsSync(bak) ? fs.readFileSync(bak, "utf8") : fs.readFileSync(file, "utf8")).replace(BLOCK_RE, "");
}

const webview = newestClaude();
if (!webview) {
  console.log("Claude Code is not installed in ~/.vscode/extensions — nothing to compare.");
  process.exit(0);
}
console.log("Comparing against " + path.basename(path.dirname(webview)));

const css = pristine(path.join(webview, "index.css"));
const js = pristine(path.join(webview, "index.js"));
const missingRules = APP_CSS.split("\n")
  .filter((line) => /^[.#a-z].*\{.*\}$/.test(line))
  .filter((rule) => !css.includes(rule));
const missingFacts = DOM_FACTS.filter(([, re]) => !re.test(js)).map(([label]) => label);

for (const rule of missingRules) console.log("  changed CSS rule: " + rule);
for (const fact of missingFacts) console.log("  changed DOM fact: " + fact);
if (missingRules.length || missingFacts.length) {
  console.log("\nThe chat panel changed. Inspect webview/index.js and index.css, update test/fixtures and test/helpers/app.js, then re-run npm test.");
  process.exit(1);
}
console.log("The test fixtures still match this Claude Code version.");
