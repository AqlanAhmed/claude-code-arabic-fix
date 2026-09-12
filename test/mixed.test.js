// Mixed Arabic/English content in a real Chrome. Every assertion is about
// where a specific run of text physically landed — the only way to tell a
// well-ordered bilingual line from a scrambled one.
const test = require("node:test");
const assert = require("node:assert");
const { render, closeBrowser, findChrome } = require("./helpers/browser");

const skip = findChrome() ? false : "no Chrome/Edge found (set CHROME_PATH)";

test.after(async () => {
  await closeBrowser();
});

// In a right-to-left line, "comes first" means "sits further right".
async function order(page, selector, needles) {
  const boxes = [];
  for (const needle of needles) {
    const box = await page.textX(selector, needle);
    assert.ok(box, "could not find the run: " + needle);
    boxes.push({ needle, ...box });
  }
  return boxes;
}

function readsRightToLeft(boxes) {
  for (let i = 1; i < boxes.length; i++) {
    if (boxes[i].left >= boxes[i - 1].left) {
      return `"${boxes[i - 1].needle}" then "${boxes[i].needle}" are in the wrong order`;
    }
  }
  return null;
}

function readsLeftToRight(boxes) {
  for (let i = 1; i < boxes.length; i++) {
    if (boxes[i].left <= boxes[i - 1].left) {
      return `"${boxes[i - 1].needle}" then "${boxes[i].needle}" are in the wrong order`;
    }
  }
  return null;
}

test("an Arabic sentence ending in an English brand reads in order", { skip }, async () => {
  const page = await render(`<p id="t">الخطة الأفضل لك هي البدء مع منصة FundingPips</p>`);
  const boxes = await order(page, "#t", ["الخطة", "البدء", "FundingPips"]);
  assert.strictEqual(readsRightToLeft(boxes), null);
  await page.close();
});

test("an Arabic sentence starting with an English brand reads in order", { skip }, async () => {
  const page = await render(`<p id="t">FundingPips أرخص بأضعاف من غيرها وتقسيمها أفضل</p>`);
  const boxes = await order(page, "#t", ["FundingPips", "أرخص", "أفضل"]);
  assert.strictEqual(readsRightToLeft(boxes), null);
  await page.close();
});

test("two English terms inside one Arabic sentence keep their places", { skip }, async () => {
  const page = await render(`<p id="t">قارنت بين FundingPips و FTMO فوجدت الفرق كبيرا</p>`);
  const boxes = await order(page, "#t", ["قارنت", "FundingPips", "FTMO", "كبيرا"]);
  assert.strictEqual(readsRightToLeft(boxes), null);
  await page.close();
});

test("an English term in parentheses stays beside its Arabic word", { skip }, async () => {
  const page = await render(`<p id="t">نستخدم واجهة برمجية (REST API) للتكامل مع النظام</p>`);
  const boxes = await order(page, "#t", ["واجهة برمجية", "REST API", "للتكامل"]);
  assert.strictEqual(readsRightToLeft(boxes), null);
  await page.close();
});

test("a bold English word inside an Arabic line sits in the right place", { skip }, async () => {
  const page = await render(`<p id="t">ابدأ بتثبيت <strong>Node.js</strong> قبل أي خطوة أخرى</p>`);
  const boxes = await order(page, "#t", ["ابدأ بتثبيت", "Node.js", "قبل أي"]);
  assert.strictEqual(readsRightToLeft(boxes), null);
  await page.close();
});

test("inline code inside an Arabic line sits in the right place", { skip }, async () => {
  const page = await render(`<p id="t">شغّل الأمر <code>npm install</code> ثم أعد التشغيل</p>`);
  const boxes = await order(page, "#t", ["شغّل الأمر", "npm install", "ثم أعد"]);
  assert.strictEqual(readsRightToLeft(boxes), null);
  await page.close();
});

test("a link inside an Arabic line sits in the right place and reads forward", { skip }, async () => {
  const page = await render(
    `<p id="t">حمّل الملف من <a href="#" id="a">github.com/example/repo</a> ثم فك الضغط</p>`
  );
  const boxes = await order(page, "#t", ["حمّل الملف من", "github.com", "ثم فك"]);
  assert.strictEqual(readsRightToLeft(boxes), null);
  const inside = await order(page, "#a", ["github", "example", "repo"]);
  assert.strictEqual(readsLeftToRight(inside), null, "the URL itself must read left to right");
  await page.close();
});

test("a Windows path inside an Arabic line is not reversed", { skip }, async () => {
  const page = await render(
    `<p id="t">الملف موجود في <code id="c">C:/Users/Ahmed/.claude/skills</code> تحت اسم المشروع</p>`
  );
  const inside = await order(page, "#c", ["C:", "Users", "skills"]);
  assert.strictEqual(readsLeftToRight(inside), null);
  const boxes = await order(page, "#t", ["الملف موجود", "C:", "تحت اسم"]);
  assert.strictEqual(readsRightToLeft(boxes), null);
  await page.close();
});

test("digits inside an Arabic sentence stay in reading order", { skip }, async () => {
  const page = await render(`<p id="t">السعر يبدأ من 7,000 ريال ويصل إلى 12,500 ريال سنويا</p>`);
  const boxes = await order(page, "#t", ["السعر يبدأ", "7,000", "12,500", "سنويا"]);
  assert.strictEqual(readsRightToLeft(boxes), null);
  await page.close();
});

test("a number and its Latin unit read in Arabic reading order", { skip }, async () => {
  const page = await render(`<p id="t">العائد بلغ 12.5% أي ما يعادل 3,400 SAR خلال الشهر</p>`);
  // Reading an RTL line means starting from the right: the amount comes
  // first, the unit next to its left. That is what the bidi algorithm does
  // with a Latin unit, and it is what an Arabic reader expects.
  const boxes = await order(page, "#t", ["العائد", "12.5%", "3,400", "SAR", "خلال الشهر"]);
  assert.strictEqual(readsRightToLeft(boxes), null);
  await page.close();
});

test("an English sentence quoting Arabic stays left-aligned and in order", { skip }, async () => {
  const page = await render(
    `<p id="t">The report says "الربح الصافي" in the summary section of the file</p>`
  );
  const boxes = await order(page, "#t", ["The report says", "الربح الصافي", "in the summary"]);
  assert.strictEqual(readsLeftToRight(boxes), null);
  const box = await page.box("#t");
  const first = await page.textX("#t", "The report");
  assert.ok(first.left - box.left < 4, "an English-dominant line must stay on the left");
  await page.close();
});

test("a heading mixing Arabic and an English file name is right-aligned", { skip }, async () => {
  const page = await render(`<h3 id="h">حزمة الإطلاق — الملف الذي يقنع العميل</h3>`);
  const box = await page.box("#h");
  const first = await page.textX("#h", "حزمة");
  assert.ok(box.right - first.right < 6, "the heading must start from the right");
  await page.close();
});

test("a bilingual list keeps each item on its own side", { skip }, async () => {
  const page = await render(`
    <ul id="l">
      <li id="ar">ابدأ بتثبيت الحزمة من المستودع الرسمي</li>
      <li id="en">Then run the installer as administrator</li>
      <li id="mix">بعدها شغّل <code>npm run build</code> للتأكد من الإعداد</li>
    </ul>`);
  const arBox = await page.box("#ar");
  const arText = await page.textX("#ar", "ابدأ");
  assert.ok(arBox.right - arText.right < 8, "the Arabic item starts from the right");
  const enBox = await page.box("#en");
  const enText = await page.textX("#en", "Then run");
  assert.ok(enText.left - enBox.left < 8, "the English item starts from the left");
  const mix = await order(page, "#mix", ["بعدها شغّل", "npm run build", "للتأكد"]);
  assert.strictEqual(readsRightToLeft(mix), null);
  await page.close();
});

test("an ordered list numbers Arabic items on the right", { skip }, async () => {
  const page = await render(`<ol id="l"><li id="i">الخطوة الأولى في الإعداد</li></ol>`);
  const item = await page.box("#i");
  const text = await page.textX("#i", "الخطوة");
  assert.ok(item.right - text.right < 10, "the marker side must flip with the text");
  await page.close();
});

test("a table with English headers and Arabic rows reads right to left", { skip }, async () => {
  const page = await render(`
    <table id="t">
      <tr><th id="h1">الأداة</th><th id="h2">Command</th><th id="h3">الحالة</th></tr>
      <tr><td>التثبيت</td><td id="cmd">npm install</td><td>تم</td></tr>
    </table>`);
  const h1 = await page.box("#h1");
  const h2 = await page.box("#h2");
  const h3 = await page.box("#h3");
  assert.ok(h1.left > h2.left && h2.left > h3.left, "columns must run right to left");
  const cmd = await order(page, "#cmd", ["npm", "install"]);
  assert.strictEqual(readsLeftToRight(cmd), null, "the command cell keeps its own order");
  await page.close();
});

test("an English table next to Arabic text keeps its own direction", { skip }, async () => {
  const page = await render(`
    <p>الجدول التالي يوضح الأوامر المطلوبة للتثبيت</p>
    <table id="t"><tr><th id="a">Step</th><th id="b">Command</th></tr>
    <tr><td>Install</td><td>npm i</td></tr></table>`);
  const a = await page.box("#a");
  const b = await page.box("#b");
  assert.ok(a.left < b.left, "English columns stay left to right");
  await page.close();
});

test("a quote mixing both scripts follows its dominant language", { skip }, async () => {
  const page = await render(`
    <blockquote id="ar">قال العميل إن السعر مرتفع مقارنة بـ FTMO</blockquote>
    <blockquote id="en">The client said the price is higher than FTMO offers</blockquote>`);
  const arBox = await page.box("#ar");
  const arText = await page.textX("#ar", "قال العميل");
  const arIndent = arBox.right - arText.right;
  assert.ok(arIndent > 0 && arIndent < 30, "the Arabic quote is indented from the right, got " + arIndent);
  assert.notStrictEqual(await page.style("#ar", "borderRightWidth"), "0px", "the quote bar moves to the right");
  assert.strictEqual(await page.style("#ar", "borderLeftWidth"), "0px");
  const enBox = await page.box("#en");
  const enText = await page.textX("#en", "The client");
  assert.ok(enText.left - enBox.left < 16, "the English quote stays on the left");
  assert.strictEqual(await page.style("#en", "borderRightWidth"), "0px", "an English quote keeps its left bar");
  await page.close();
});

test("an Arabic paragraph with an emoji keeps the emoji beside its word", { skip }, async () => {
  const page = await render(`<p id="t">تم التثبيت بنجاح ✅ ويمكنك البدء الآن</p>`);
  const boxes = await order(page, "#t", ["تم التثبيت", "✅", "ويمكنك"]);
  assert.strictEqual(readsRightToLeft(boxes), null);
  await page.close();
});

test("a bilingual tool card keeps its English label readable", { skip }, async () => {
  const page = await render(`
    <p>سأتحقق من المجلد أولا ثم أنزّل الحزمة</p>
    <div class="tool" id="card"><div class="toolhead" id="head">
      <span id="name">Bash</span><span id="what">Check if skills directory exists</span></div></div>`);
  const boxes = await order(page, "#head", ["Bash", "Check if"]);
  assert.strictEqual(readsLeftToRight(boxes), null, "the tool label and its description must not swap");
  await page.close();
});

test("an Arabic answer around a code block keeps everything on its own side", { skip }, async () => {
  const page = await render(`
    <p id="before">أولا شغّل الأمر التالي في الطرفية</p>
    <pre id="code"><code>git clone https://github.com/example/repo.git</code></pre>
    <p id="after">ثم افتح المجلد وابدأ التعديل على الملفات</p>`);
  const beforeBox = await page.box("#before");
  const beforeText = await page.textX("#before", "أولا");
  assert.ok(beforeBox.right - beforeText.right < 6);
  const codeBox = await page.box("#code");
  const codeText = await page.textX("#code", "git clone");
  assert.ok(codeText.left - codeBox.left < 20, "the command must stay on the left");
  const afterBox = await page.box("#after");
  const afterText = await page.textX("#after", "ثم افتح");
  assert.ok(afterBox.right - afterText.right < 6);
  await page.close();
});

test("switching language between consecutive paragraphs switches sides", { skip }, async () => {
  const page = await render(`
    <p id="p1">هذه فقرة عربية كاملة تشرح الفكرة</p>
    <p id="p2">This paragraph explains the same idea in English</p>
    <p id="p3">وهذه فقرة عربية أخرى تختم الشرح</p>`);
  for (const [id, needle, side] of [["p1", "هذه فقرة", "right"], ["p2", "This paragraph", "left"], ["p3", "وهذه فقرة", "right"]]) {
    const box = await page.box("#" + id);
    const text = await page.textX("#" + id, needle);
    if (side === "right") assert.ok(box.right - text.right < 4, id + " should be right-aligned");
    else assert.ok(text.left - box.left < 4, id + " should be left-aligned");
  }
  await page.close();
});

test("a line that is half Arabic and half English picks one side and keeps order", { skip }, async () => {
  const page = await render(
    `<p id="t">الخلاصة: this plan works only if you keep the budget under control تماما</p>`
  );
  const box = await page.box("#t");
  // Whichever side the line takes, its opening run must be flush with it.
  const opening = await page.textX("#t", "الخلاصة");
  const hugsOneSide = box.right - opening.right < 6 || opening.left - box.left < 6;
  assert.ok(
    hugsOneSide,
    "a mixed line must be flush with one side, box " + box.left + "-" + box.right +
      " opening " + opening.left + "-" + opening.right
  );
  const boxes = await order(page, "#t", ["الخلاصة", "this plan", "تماما"]);
  const consistent = readsLeftToRight(boxes) === null || readsRightToLeft(boxes) === null;
  assert.ok(consistent, "the runs must follow one reading direction");
  await page.close();
});

test("bold Arabic inside an English sentence does not break the flow", { skip }, async () => {
  const page = await render(
    `<p id="t">The file named <strong>الخطة النهائية</strong> is ready for review today</p>`
  );
  const boxes = await order(page, "#t", ["The file named", "الخطة النهائية", "is ready"]);
  assert.strictEqual(readsLeftToRight(boxes), null);
  await page.close();
});

test("a list item is sided by its dominant language, not its first word", { skip }, async () => {
  const page = await render(`
    <ul><li id="ar">Status: تم إنجاز المهمة بالكامل وسلمت الملفات</li></ul>
    <ul><li id="en">الحالة: everything is ready and the files were delivered</li></ul>`);
  // "Status:" is a label on an otherwise Arabic line, so the item reads RTL.
  const arItem = await page.box("#ar");
  const arText = await page.textX("#ar", "تم إنجاز");
  assert.ok(arItem.right - arText.right < 90, "the Arabic-dominant item must start from the right");
  // The mirror case stays left, so the rule is dominance and not the script
  // of the first word.
  const enItem = await page.box("#en");
  const enText = await page.textX("#en", "everything is ready");
  assert.ok(enText.left - enItem.left < 90, "the English-dominant item stays on the left");
  await page.close();
});

test("a long bilingual answer never scrolls sideways", { skip }, async () => {
  const page = await render(`
    <p>هذه فقرة عربية طويلة فيها مصطلحات مثل webhook و API و rate limiting للتوضيح الكامل</p>
    <p>This is an English paragraph that mentions كلمة عربية once and continues normally</p>
    <ul><li>عنصر عربي مع <code>inline code</code> بداخله</li><li>English item with كلمة</li></ul>
    <table><tr><th>الأداة</th><th>Command</th></tr><tr><td>التثبيت</td><td>npm install --save-dev</td></tr></table>
    <pre><code>npx @vscode/vsce package --allow-missing-repository</code></pre>`);
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth
  );
  assert.ok(overflow <= 0, "page scrolls sideways by " + overflow + "px");
  assert.deepStrictEqual(page.errors, []);
  await page.close();
});

test("streaming a bilingual sentence settles in the correct order", { skip }, async () => {
  const page = await render(`<p id="s"></p>`);
  await page.evaluate(async () => {
    const el = document.querySelector("#s");
    for (const chunk of ["ابدأ ", "بتثبيت ", "Node.js ", "ثم ", "شغّل ", "npm install ", "مرة واحدة"]) {
      el.textContent += chunk;
      await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    }
  });
  const boxes = await order(page, "#s", ["ابدأ", "Node.js", "ثم", "npm install", "مرة واحدة"]);
  assert.strictEqual(readsRightToLeft(boxes), null);
  await page.close();
});

test("a mixed sentence split across fragments keeps every piece in order", { skip }, async () => {
  const page = await render(`
    <div class="frag" id="f"><span>ثبّت </span><code>prompt-master</code><span> من المستودع ثم شغّل </span><strong>npm test</strong><span> للتأكد</span></div>`);
  const boxes = await order(page, "#f", ["ثبّت", "prompt-master", "من المستودع", "npm test", "للتأكد"]);
  assert.strictEqual(readsRightToLeft(boxes), null);
  await page.close();
});
