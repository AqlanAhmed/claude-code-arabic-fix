// The patch on top of the real Claude Code 2.1.332 chat panel: its own
// stylesheet rules and the DOM its components render (helpers/app.js), in a
// real Chrome. Two parts:
//   1. one test per defect found against 2.1.332 (the v1.4.0 fixes);
//   2. the transcript corpus (fixtures/transcript.js), every fixture measured.
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const path = require("path");
const os = require("os");
const { closeBrowser, findChrome, JS } = require("./helpers/browser");
const app = require("./helpers/app");
const corpus = require("./fixtures/transcript");

const skip = findChrome() ? false : "no Chrome/Edge found (set CHROME_PATH)";

test.after(async () => {
  await closeBrowser();
});

// ------------------------------------------------------------- measuring

// Where each run physically sits: the first occurrence inside `selector`.
function runs(page, selector, needles) {
  return page.evaluate(
    (sel, list) => {
      const root = document.querySelector(sel);
      return list.map((needle) => {
        const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null);
        let node;
        while ((node = walker.nextNode())) {
          const at = node.nodeValue.indexOf(needle);
          if (at === -1) continue;
          const range = document.createRange();
          range.setStart(node, at);
          range.setEnd(node, at + needle.length);
          const r = range.getClientRects()[0] || range.getBoundingClientRect();
          return { needle, left: r.left, right: r.right, top: r.top };
        }
        return { needle, missing: true };
      });
    },
    selector,
    needles
  );
}

// Logical order must be visual order: right to left for RTL, left to right
// for LTR, on the same line.
function assertOrder(boxes, dir, label) {
  for (const b of boxes) assert.ok(!b.missing, `${label}: run not found: ${b.needle}`);
  for (let i = 1; i < boxes.length; i++) {
    const a = boxes[i - 1];
    const b = boxes[i];
    assert.ok(Math.abs(a.top - b.top) < 4, `${label}: "${a.needle}" and "${b.needle}" wrapped onto different lines`);
    const ok = dir === "rtl" ? b.left < a.left : b.left > a.left;
    assert.ok(ok, `${label}: "${a.needle}" then "${b.needle}" are out of ${dir} order (${Math.round(a.left)} vs ${Math.round(b.left)})`);
  }
}

function geometry(page, selector) {
  return page.evaluate((sel) => {
    const el = document.querySelector(sel);
    if (!el) return null;
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    return {
      left: r.left,
      right: r.right,
      width: r.width,
      innerLeft: r.left + parseFloat(cs.paddingLeft) + parseFloat(cs.borderLeftWidth),
      // clientWidth leaves out a reserved scrollbar gutter (the composer).
      innerRight: r.left + el.clientLeft + el.clientWidth - parseFloat(cs.paddingRight),
      direction: cs.direction,
      unicodeBidi: cs.unicodeBidi,
      borderLeft: parseFloat(cs.borderLeftWidth),
      borderRight: parseFloat(cs.borderRightWidth),
    };
  }, selector);
}

// The painted extent of a block's first line (text, inline code, checkbox).
function firstLine(page, selector) {
  return page.evaluate((sel) => {
    const range = document.createRange();
    range.selectNodeContents(document.querySelector(sel));
    const rects = [...range.getClientRects()].filter((r) => r.width > 0);
    const top = Math.min(...rects.map((r) => r.top));
    const line = rects.filter((r) => Math.abs(r.top - top) < 6);
    return { left: Math.min(...line.map((r) => r.left)), right: Math.max(...line.map((r) => r.right)) };
  }, selector);
}

// A list keeps its marker room on the start side: in an RTL list the items
// end short of the list's right edge, in an LTR list they start past its left.
async function markerSide(page, listSelector) {
  const list = await geometry(page, listSelector);
  const item = await geometry(page, `${listSelector} > li`);
  if (!list || !item) return null;
  if (list.direction === "rtl" && list.right - item.right > 10) return "right";
  if (list.direction === "ltr" && item.left - list.left > 10) return "left";
  return "unclear";
}

// --------------------------------------------- 1. defects against 2.1.332

test("2.1.332: an Arabic sentence opening with a bold English name is not scrambled", { skip }, async () => {
  // The app gives every paragraph `unicode-bidi: plaintext`, which lets the
  // first letter (here "C") pick the direction and ignores ours.
  const page = await app.renderApp(app.assistant("**Claude Code** يدعم العربي في المحادثة الآن.", "a"));
  assertOrder(await runs(page, "#a", ["Claude", "يدعم", "الآن"]), "rtl", "paragraph");
  assert.strictEqual((await geometry(page, "#a p")).unicodeBidi, "isolate");
  assert.deepStrictEqual(page.errors, []);
  await page.close();
});

test("2.1.332: an English sentence opening with an Arabic word stays LTR", { skip }, async () => {
  const page = await app.renderApp(app.assistant("«تمام» is what the client replied, so we ship the build today.", "a"));
  assertOrder(await runs(page, "#a", ["is what", "client", "today"]), "ltr", "paragraph");
  const p = await geometry(page, "#a p");
  const [first] = await runs(page, "#a", ["«"]);
  assert.ok(first.left - p.innerLeft < 4, "the sentence must start at the left edge");
  await page.close();
});

test("2.1.332: a user message opening with English reads right to left", { skip }, async () => {
  // The app renders user text in <span dir="auto">, an isolate resolved from
  // its first letter.
  const page = await app.renderApp(app.user("PostHog مستقبلية نقترحها لهم ممكن", "u"));
  assertOrder(await runs(page, "#u", ["PostHog", "مستقبلية", "ممكن"]), "rtl", "user message");
  assert.strictEqual(await page.attr("#u span", "dir"), "rtl");
  await page.close();
});

test("2.1.332: in the main chat an Arabic prompt fills its header and reads from the right", { skip }, async () => {
  // The main chat always runs in sticky mode: each user prompt is a
  // full-width sticky header, so the bubble does not move, its text does.
  const page = await app.renderApp(app.user("ايوه ثبته", "u") + app.assistant("This is the answer.", "a"));
  const chat = await geometry(page, "#chat");
  const bubble = await geometry(page, "#u-bubble");
  assert.ok(bubble.left - chat.innerLeft < 2 && chat.innerRight - bubble.right < 2, "the header keeps its full width");
  const [text] = await runs(page, "#u-text", ["ايوه"]);
  assert.ok(bubble.innerRight - text.right < 4, "the text sits on the right of the header");
  const [answer] = await runs(page, "#a", ["This"]);
  assert.ok(answer.left - chat.innerLeft < 40, "the next message stayed in place");
  await page.close();
});

test("2.1.332: outside sticky mode an Arabic bubble moves right, alone", { skip }, async () => {
  // Shrink-wrapped bubble inside the turn's own boxes (.turn > message box >
  // bubble container > bubble): those boxes hold this message only.
  const html = app.user("ايوه ثبته", "u") + app.user("ok go ahead", "e") + app.assistant("This is the answer.", "a");
  const page = await app.renderApp(html, { sticky: false });
  const chat = await geometry(page, "#chat");
  const bubble = await geometry(page, "#u-bubble");
  assert.ok(chat.innerRight - bubble.right < 4, "bubble gap " + (chat.innerRight - bubble.right));
  assert.ok(bubble.left - chat.innerLeft > 200, "the bubble must leave room on the left");
  const english = await geometry(page, "#e-bubble");
  assert.ok(english.left - chat.innerLeft < 4, "an English bubble next to it stays on the left");
  const [answer] = await runs(page, "#a", ["This"]);
  assert.ok(answer.left - chat.innerLeft < 40, "the next message stayed in place");
  await page.close();
});

test("2.1.332: the composer's caret and visible text stay on top of each other", { skip }, async () => {
  // The visible text is an aria-hidden mirror over a transparent field. The
  // old patch gave the field dir=auto + isolate and the mirror a forced RTL
  // box: the text was painted ~300px away from the caret.
  const page = await app.renderApp(
    app.composer("Claude Code لازم يدعم العربي\nسطر عربي ثاني\nthis line is English", "c")
  );
  for (const needle of ["Claude", "لازم", "سطر", "this"]) {
    const [field] = await runs(page, "#c-input", [needle]);
    const [mirror] = await runs(page, "#c-mirror", [needle]);
    assert.ok(Math.abs(field.left - mirror.left) < 1, `"${needle}" drifted ${field.left - mirror.left}px from the caret`);
  }
  // Each line is aligned and ordered on its own: the Arabic line on the
  // right, the English line on the left, and nothing set on the field.
  const box = await geometry(page, "#c-mirror");
  const [ar] = await runs(page, "#c-mirror", ["سطر"]);
  const [en] = await runs(page, "#c-mirror", ["this"]);
  assert.ok(box.innerRight - ar.right < 4, "the Arabic line must sit on the right");
  assert.ok(en.left - box.innerLeft < 4, "the English line must sit on the left");
  assertOrder(await runs(page, "#c-mirror", ["this", "line", "English"]), "ltr", "English line");
  assert.strictEqual(await page.attr("#c-input", "dir"), null);
  assert.strictEqual(await page.attr("#c-mirror", "dir"), null);
  await page.close();
});

test("2.1.332: the composer follows the text as it is typed and cleared", { skip }, async () => {
  const page = await app.renderApp(app.composer("", "c"));
  const type = (text) =>
    page.evaluate(async (t) => {
      // React re-renders both the field and the mirror on every keystroke.
      document.getElementById("c-input").textContent = t;
      document.getElementById("c-mirror").textContent = t;
      await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    }, text);
  await type("please run the tests");
  await type("شغّل الاختبارات كلها");
  const [field] = await runs(page, "#c-input", ["شغّل"]);
  const [mirror] = await runs(page, "#c-mirror", ["شغّل"]);
  assert.ok(Math.abs(field.left - mirror.left) < 1, "caret and text agree");
  const box = await geometry(page, "#c-mirror");
  assert.ok(box.innerRight - mirror.right < 4, "typed Arabic sits on the right");
  await type("");
  assert.strictEqual(await page.attr("#c-input", "dir"), null, "the field is never given a direction");
  assert.strictEqual(await page.attr("#c-mirror", "dir"), null);
  await page.close();
});

test("2.1.332: a tool-call row with an Arabic description keeps the tool name first", { skip }, async () => {
  const page = await app.renderApp(app.bashRow("تشغيل الاختبارات كاملة بعد التعديل", "t"));
  const summary = await geometry(page, "#t-summary");
  const [name] = await runs(page, "#t-summary", ["Bash"]);
  assert.strictEqual(summary.direction, "ltr", "the row itself is never turned around");
  assert.ok(name.left - summary.left < 4, "the tool name must stay on the left");
  assertOrder(await runs(page, "#t-desc", ["تشغيل", "الاختبارات", "التعديل"]), "rtl", "description");
  const [desc] = await runs(page, "#t-desc", ["التعديل"]);
  assert.ok(desc.left > name.right, "the description follows the name");
  // Tool input stays code.
  assert.strictEqual((await geometry(page, "#t pre")).direction, "ltr");
  await page.close();
});

test("2.1.332: a Focus-view row (role=button) is not mirrored", { skip }, async () => {
  const page = await app.renderApp(
    `<div class="message_07S1Yg timelineMessage_07S1Yg" role="button" id="f" style="display:flex;flex-direction:row;gap:6px">
       <label id="f-label">مراجعة التعديلات على الملفات</label><span id="f-count">3 tool uses</span><svg width="12" height="12"></svg></div>`
  );
  const label = await geometry(page, "#f-label");
  const count = await geometry(page, "#f-count");
  assert.strictEqual((await geometry(page, "#f")).direction, "ltr");
  assert.ok(count.left > label.right, "the count stays after the label");
  assert.strictEqual(label.direction, "rtl", "the Arabic label reads right to left");
  await page.close();
});

test("2.1.332: a thinking block orders Arabic correctly and keeps its toggle", { skip }, async () => {
  const page = await app.renderApp(app.thinking("**Plan:** نبدأ بقراءة الملفات ثم نعدّل الكود", "t"));
  assertOrder(await runs(page, "#t .root_-a7MRw", ["Plan", "نبدأ", "الكود"]), "rtl", "thinking");
  assert.strictEqual((await geometry(page, "#t-summary")).direction, "ltr");
  await page.close();
});

test("2.1.332: a list item holding a nested list still carries the direction", { skip }, async () => {
  // The old patch refused any box that contains a <ul>, so the item kept
  // the app's first-letter rule and its English opening scrambled the line.
  const page = await app.renderApp(
    app.assistant("- **Plan B:** نبدأ بالمراجعة ثم النشر\n  - أولاً الاختبارات\n  - ثانياً الحزمة", "a")
  );
  assertOrder(await runs(page, "#a", ["Plan", "نبدأ", "النشر"]), "rtl", "item");
  assert.strictEqual(await markerSide(page, "#a ul"), "right");
  assert.strictEqual(await markerSide(page, "#a ul ul"), "right");
  await page.close();
});

test("2.1.332: a loose list and a list holding a code block put markers on the right", { skip }, async () => {
  const page = await app.renderApp(
    app.assistant("- البند الأول في القائمة\n\n- البند الثاني بعد سطر فارغ", "a") +
      app.assistant("1. شغّل الأمر التالي:\n\n   ```bash\n   npm test\n   ```\n\n2. راجع النتيجة", "b")
  );
  assert.strictEqual(await markerSide(page, "#a ul"), "right");
  assert.strictEqual(await markerSide(page, "#b ol"), "right");
  const pre = await geometry(page, "#b pre");
  const [code] = await runs(page, "#b pre", ["npm"]);
  assert.strictEqual(pre.direction, "ltr");
  assert.ok(code.left - pre.left < 16, "code starts at the left of its block");
  await page.close();
});

test("2.1.332: an Arabic quote holding a list has its bar on the right", { skip }, async () => {
  const page = await app.renderApp(
    app.assistant("> هلا، صار عندنا قاعة حقيقية:\n>\n> 1. افتح الرابط\n> 2. سجّل دخول", "a")
  );
  const quote = await geometry(page, "#a blockquote");
  assert.strictEqual(quote.direction, "rtl");
  assert.ok(quote.borderRight > 0 && quote.borderLeft === 0, "the quote bar must be on the right");
  await page.close();
});

test("2.1.332: an English sub-list inside an Arabic item keeps its bullets on the left", { skip }, async () => {
  const page = await app.renderApp(
    app.assistant("- **F1:** الثغرة الأولى في رمز التحقق\n  - Where: the service file, line 233.\n  - Defect: any request calls it again.", "a")
  );
  assert.strictEqual(await markerSide(page, "#a ul"), "right");
  assert.strictEqual(await markerSide(page, "#a ul ul"), "left");
  assertOrder(await runs(page, "#a ul ul", ["Where", "service", "233"]), "ltr", "sub-item");
  await page.close();
});

test("2.1.332: question options keep the radio beside an Arabic label", { skip }, async () => {
  // The dialog layout is not mirrored (radio stays at the start); only the
  // label text gets its direction.
  const page = await app.renderApp(app.question("Claude Code يرد بالعربي دائماً", "خيار مقترح للمحادثة", "q"));
  const radio = await geometry(page, "#q-radio");
  const label = await geometry(page, "#q-label");
  assert.ok(radio.right <= label.left, "the radio stays at the start of the row");
  assertOrder(await runs(page, "#q-label", ["Claude", "يرد", "دائماً"]), "rtl", "label");
  await page.close();
});

test("2.1.332: a full rescan of a patched panel changes nothing (idempotent)", { skip }, async () => {
  const html =
    app.user("PostHog مستقبلية نقترحها لهم ممكن", "u") +
    app.assistant("- **R2:** يصير طابوراً (outbox) بدل 100 رسالة.\n  - Sub item in English", "a") +
    app.bashRow("تشغيل الاختبارات", "t") +
    app.composer("سطر عربي", "c");
  const page = await app.renderApp(html);
  const before = await page.evaluate(() => document.getElementById("chat").innerHTML);
  // More than 400 mutations in one frame (a chat switch) make the running
  // script rescan the whole document instead of the changed nodes.
  await page.evaluate(async () => {
    const box = document.createElement("div");
    document.body.appendChild(box);
    for (let i = 0; i < 450; i++) box.appendChild(document.createElement("span"));
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  });
  const after = await page.evaluate(() => document.getElementById("chat").innerHTML);
  assert.strictEqual(after, before);
  assert.deepStrictEqual(page.errors, []);
  await page.close();
});

test("2.1.332: the app's own lists (sessions, todo list) are never mirrored", { skip }, async () => {
  // Flex rows with a role or a checkbox: an Arabic title must not move the
  // time or the checkbox, and the list must not gain RTL indentation.
  const page = await app.renderApp(`
    <ul role="listbox" id="s" style="display:flex;flex-direction:column;list-style:none;margin:0;padding:0">
      <li role="option" id="s1" style="display:flex;justify-content:space-between"><span>مراجعة عرض السعر</span><span id="s1-time">2h</span></li>
      <li role="option" id="s2" style="display:flex;justify-content:space-between"><span>Fix the login page</span><span id="s2-time">3h</span></li>
    </ul>
    <ul class="todoList_xheXVQ" id="todo">
      <li class="todoItem_xheXVQ" id="t1"><span class="cb" id="t1-cb" style="width:12px;height:12px;border:1px solid"></span><div class="content_xheXVQ">تحديث ملاحظة المشروع في الخزنة</div></li>
      <li class="todoItem_xheXVQ" id="t2"><span class="cb" id="t2-cb" style="width:12px;height:12px;border:1px solid"></span><div class="content_xheXVQ">Run the full test suite</div></li>
    </ul>`);
  const t1 = await geometry(page, "#s1-time");
  const t2 = await geometry(page, "#s2-time");
  assert.ok(Math.abs(t1.right - t2.right) < 1, "both times stay at the same edge");
  assert.strictEqual((await geometry(page, "#s1")).direction, "ltr");
  const c1 = await geometry(page, "#t1-cb");
  const c2 = await geometry(page, "#t2-cb");
  assert.ok(Math.abs(c1.left - c2.left) < 1, "checkboxes stay in one column");
  assert.strictEqual((await geometry(page, "#todo")).direction, "ltr");
  assert.strictEqual(await page.attr("#s", "dir"), null);
  assert.strictEqual(await page.attr("#todo", "dir"), null);
  await page.close();
});

test("2.1.332: an Arabic tool row is no taller than an English one", { skip }, async () => {
  const page = await app.renderApp(app.bashRow("تشغيل الاختبارات", "ar") + app.bashRow("Run the tests", "en"));
  const ar = await geometry(page, "#ar-summary");
  const en = await geometry(page, "#en-summary");
  const height = (sel) => page.evaluate((s) => document.querySelector(s).getBoundingClientRect().height, sel);
  assert.ok(Math.abs((await height("#ar-summary")) - (await height("#en-summary"))) < 1, "row heights differ");
  assert.ok(ar.width > 0 && en.width > 0);
  await page.close();
});

test("2.1.332: a streamed list item settles in the right order", { skip }, async () => {
  const page = await app.renderApp(app.assistant("- placeholder", "a"));
  await page.evaluate(async () => {
    const li = document.querySelector("#a li");
    const frame = () => new Promise((r) => requestAnimationFrame(() => r()));
    li.textContent = "";
    const strong = document.createElement("strong");
    strong.textContent = "Release:";
    li.appendChild(strong);
    await frame();
    for (const word of [" نرفع", " النسخة", " الجديدة", " اليوم"]) {
      li.appendChild(document.createTextNode(word));
      await frame();
    }
    await frame();
    await frame();
  });
  assertOrder(await runs(page, "#a", ["Release", "نرفع", "اليوم"]), "rtl", "streamed item");
  assert.strictEqual(await markerSide(page, "#a ul"), "right");
  await page.close();
});

// ------------------------------------------------- 2. transcript corpus

for (const fx of corpus) {
  test(`corpus: ${fx.name}`, { skip }, async () => {
    const id = "fx";
    const html = fx.kind === "user" ? app.user(fx.source, id) : app.assistant(fx.source, id);
    const page = await app.renderApp(html);
    const scope = fx.kind === "user" ? `#${id}-text` : `#${id}`;

    if (fx.order) assertOrder(await runs(page, scope, fx.order), fx.dir, fx.name);

    for (const [a, b] of fx.ltrRuns || []) {
      const [ra, rb] = await runs(page, scope, [a, b]);
      assert.ok(!ra.missing && !rb.missing, "runs present");
      assert.ok(ra.left < rb.left, `"${a}" must stay left of "${b}" (an LTR run)`);
    }

    if (fx.side) {
      const block = await page.evaluate(
        (sel, needle) => {
          const walker = document.createTreeWalker(document.querySelector(sel), NodeFilter.SHOW_TEXT, null);
          let node;
          while ((node = walker.nextNode())) if (node.nodeValue.includes(needle)) break;
          const el = node.parentElement.closest("p,li,h1,h2,h3,h4,td,th");
          el.id = el.id || "fx-block";
          return "#" + el.id;
        },
        scope,
        fx.order[0]
      );
      const box = await geometry(page, block);
      const line = await firstLine(page, block);
      if (fx.side === "right") {
        assert.ok(box.innerRight - line.right < 4, `text must touch the right edge (gap ${box.innerRight - line.right})`);
      } else {
        assert.ok(line.left - box.innerLeft < 4, `text must touch the left edge (gap ${line.left - box.innerLeft})`);
      }
    }

    if (fx.markers) assert.strictEqual(await markerSide(page, `#${id} :is(ul,ol)`), fx.markers);
    if (fx.nestedMarkers) assert.strictEqual(await markerSide(page, `#${id} li > :is(ul,ol)`), fx.nestedMarkers);

    if (fx.quote) {
      const quote = await geometry(page, `#${id} blockquote`);
      assert.ok(fx.quote === "right" ? quote.borderRight > 0 && quote.borderLeft === 0 : quote.borderLeft > 0);
    }

    if (fx.code) {
      const pre = await geometry(page, `#${id} pre`);
      const [code] = await runs(page, `#${id} pre`, [fx.code]);
      assert.strictEqual(pre.direction, "ltr");
      assert.ok(code.left - pre.left < 16, "code starts at the left of its block");
    }

    if (fx.checkbox) {
      const cb = await geometry(page, `#${id} li input[type=checkbox]`);
      const [first] = await runs(page, `#${id} li`, [fx.order[0]]);
      assert.ok(fx.checkbox === "right" ? cb.left >= first.right : cb.right <= first.left, "checkbox side");
    }

    if (fx.table) {
      const [first, second] = await runs(page, `#${id} table`, [fx.table.first, fx.table.second]);
      assert.ok(first.left > second.left, "the first column must be the right-most one");
      const table = await geometry(page, `#${id} table`);
      const root = await geometry(page, `#${id} .root_-a7MRw`);
      assert.ok(root.right - table.right < 4, "an Arabic table sits on the right of the answer");
    }

    if (fx.bubble) {
      // Main chat (sticky, full-width prompt): the text takes the side.
      const bubble = await geometry(page, `#${id}-bubble`);
      const line = await firstLine(page, `#${id}-text`);
      if (fx.bubble === "right") assert.ok(bubble.innerRight - line.right < 4, "text must sit on the right of the prompt");
      else assert.ok(line.left - bubble.innerLeft < 4, "text must stay on the left of the prompt");
      // Other views (shrink-wrapped bubble): the bubble itself takes the side.
      const plain = await app.renderApp(html, { sticky: false });
      const chat = await geometry(plain, "#chat");
      const shrunk = await geometry(plain, `#${id}-bubble`);
      if (fx.bubble === "right") assert.ok(chat.innerRight - shrunk.right < 4, "bubble must be on the right");
      else assert.ok(shrunk.left - chat.innerLeft < 4, "bubble must stay on the left");
      await plain.close();
    }

    // Nothing ever scrolls sideways, and the patch never throws.
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth);
    assert.strictEqual(overflow, false, "horizontal overflow");
    assert.deepStrictEqual(page.errors, []);
    await page.close();
  });
}

// ------------------------------------------- the excerpt vs the real app

// The rules in fixtures/claude-code-2.1.332.css are copied from the app. When
// that exact version is installed, prove the copy is faithful; for another
// version run `npm run check:app` to see which rules changed.
function installedClaude() {
  const root = path.join(os.homedir(), ".vscode", "extensions");
  let dirs = [];
  try {
    dirs = fs.readdirSync(root).filter((n) => /^anthropic\.claude-code-2\.1\.332(-|$)/.test(n));
  } catch (e) {}
  if (!dirs.length) return null;
  const webview = path.join(root, dirs[0], "webview");
  const bak = path.join(webview, "index.css.bak");
  const file = fs.existsSync(bak) ? bak : path.join(webview, "index.css");
  return fs.existsSync(file) ? fs.readFileSync(file, "utf8") : null;
}

const installed = installedClaude();
test(
  "the app stylesheet excerpt matches the installed Claude Code 2.1.332",
  { skip: installed ? false : "Claude Code 2.1.332 is not installed here" },
  () => {
    const missing = app.APP_CSS.split("\n")
      .filter((line) => /^[.#a-z].*\{.*\}$/.test(line))
      .filter((rule) => !installed.includes(rule));
    assert.deepStrictEqual(missing, []);
  }
);
