/*CLAUDE-ARABIC-FIX-BEGIN*/
(function () {
  "use strict";

  // ---- configuration (rewritten by the extension when settings change) ----
  var CFG = { rtlBias: 0.5, maxScan: 400 }; /*CAF-CFG*/

  // Strong RTL ranges: Arabic, Hebrew, Syriac, Thaana + Arabic presentation forms.
  // Escapes (not literal glyphs) so the file survives any re-encoding of index.js.
  var RTL_G = /[\u0590-\u08FF\uFB1D-\uFDFF\uFE70-\uFEFC]/g;
  var LTR_G = /[A-Za-z\u00C0-\u024F]/g;

  var EDITABLE = 'textarea,[contenteditable]:not([contenteditable="false"])';
  // Anything code-like keeps its own direction and is never touched. The
  // composer is skipped too: Claude Code resolves it per line itself
  // (unicode-bidi: plaintext) and paints the visible text in an aria-hidden
  // mirror laid over a transparent field. The two must keep identical bidi,
  // or the caret drifts away from the text.
  var SKIP =
    "pre,code,kbd,samp,.monaco-editor,svg," +
    EDITABLE +
    ',[contenteditable]:not([contenteditable="false"]) ~ [aria-hidden="true"]';
  // The bubble itself, then the per-message box that holds it.
  var BUBBLE =
    '[class*="userMessage"]:not([class*="userMessageContainer"]):not([class*="Attachments"])';
  var BUBBLE_HOST = '[class*="userMessageContainer"]';
  // Disclosure rows and buttons (tool-call rows, thinking toggles, Focus
  // rows): their text pieces get a reading order, the row is never turned.
  var CONTROL = 'summary,button,[role="button"],[role="tab"],[role="option"],[role="menuitem"]';
  // Markdown flow boxes. They may hold nested lists, paragraphs and code
  // blocks and still carry a direction: everything inside them is text flow,
  // and code keeps LTR on its own.
  var FLOW = /^(LI|BLOCKQUOTE|DD|DT)$/;
  // Interactive content that turns a list or a quote into app layout.
  var CONTROLS_INSIDE =
    'form,input:not([type="checkbox"]),textarea,select,canvas,iframe,video,button,[contenteditable]:not([contenteditable="false"])';
  var INLINE_TAGS = /^(SPAN|A|EM|STRONG|B|I|U|S|SMALL|SUB|SUP|MARK|CITE|Q|ABBR|TIME|LABEL|CODE|KBD|SAMP|VAR|FONT|BDI|BDO|BR|IMG|SVG)$/;
  var FLEXISH = /^(inline-)?(flex|grid)$/;
  // Elements that carry layout rather than text flow. `direction` is an
  // inherited property, so flipping a box that holds any of these mirrors the
  // whole subtree — tool cards, indentation, buttons — not just the sentence.
  var STRUCTURAL =
    "div,section,article,header,footer,nav,aside,main,form,button,input,textarea,select,table,pre,hr,video,canvas,iframe,ul,ol";
  // Layout a table must not contain for us to flip its column order.
  var TABLE_BLOCKERS = "table,div,form,button,input,textarea,select,canvas,iframe,video";

  // el -> { len, dir }: lets us skip untouched nodes during streaming and
  // tells us which elements are ours (so app-set dir attributes are respected).
  var seen = new WeakMap();
  // Lists and quotes already settled during the current pass.
  var settled = new Set();
  var MAX_QUEUE = 400;

  function directionOf(text) {
    var s = text.length > CFG.maxScan ? text.slice(0, CFG.maxScan) : text;
    var rtl = (s.match(RTL_G) || []).length;
    if (!rtl) return (s.match(LTR_G) || []).length ? "ltr" : "";
    var ltr = (s.match(LTR_G) || []).length;
    // A mostly-Arabic line stays RTL even when it quotes English terms.
    return rtl >= ltr * CFG.rtlBias ? "rtl" : "ltr";
  }

  // The text that decides an element's direction. Code never votes: a long
  // path or command quoted in an Arabic sentence is LTR on its own and must
  // not outvote the sentence around it. A list item or a quote is decided by
  // its own words, not by a sub-list or table nested in it (those only count
  // when the box has no words of its own).
  var NO_VOTE = /^(PRE|CODE|KBD|SAMP)$/;
  var NESTED = /^(UL|OL|BLOCKQUOTE|TABLE)$/;
  function textFor(el) {
    var walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, null);
    var own = "";
    var nested = "";
    var node;
    while ((node = walker.nextNode()) && own.length < CFG.maxScan) {
      var inCode = false;
      var inNested = false;
      for (var p = node.parentElement; p && p !== el; p = p.parentElement) {
        if (NO_VOTE.test(p.tagName)) {
          inCode = true;
          break;
        }
        if (NESTED.test(p.tagName)) inNested = true;
      }
      if (inCode) continue;
      if (!inNested) own += node.nodeValue;
      else if (nested.length < CFG.maxScan) nested += node.nodeValue;
    }
    return directionOf(own) ? own : nested;
  }

  function mark(el, dir) {
    if (dir === "rtl") {
      el.setAttribute("dir", "rtl");
      el.classList.add("caf-rtl");
      el.classList.remove("caf-ltr");
    } else {
      // Explicit, not "auto": the browser would resolve "auto" from the first
      // strong character, so a mostly-English line opening with an Arabic
      // label would flip. The dominant language decides both ways.
      el.setAttribute("dir", "ltr");
      el.classList.remove("caf-rtl");
      el.classList.add("caf-ltr");
    }
  }

  function apply(el) {
    if (!el || el.nodeType !== 1) return;
    if (el.closest(SKIP)) return;
    // Never fight a direction the app set itself.
    if (appDir(el)) return;

    var text = el.textContent || "";
    // Cheap change signature: a same-length swap ("abcde" -> Arabic of equal
    // length) must still be re-checked, but streaming must not rescan
    // untouched nodes on every frame.
    var sig = text.length + ":" + text.charCodeAt(0) + ":" + text.charCodeAt(text.length - 1);
    var prev = seen.get(el);
    if (prev && prev.sig === sig) return;

    var dir = directionOf(textFor(el));
    if (!dir) {
      seen.set(el, { sig: sig, dir: "" });
      return;
    }
    // A box that wraps layout is left alone; the text blocks inside it are
    // marked on their own, so the panel's structure never gets mirrored.
    var flowBox = FLOW.test(el.tagName || "") && isFlowBox(el);
    if (dir === "rtl" && (flowBox ? holdsControls(el) : !isTextOnly(el))) {
      seen.set(el, { sig: sig, dir: "" });
      alignBubble(el);
      return;
    }
    if (!prev || prev.dir !== dir) mark(el, dir);
    seen.set(el, { sig: sig, dir: dir });
    adoptAutoDir(el);
    alignFlow(el);

    if (dir === "rtl") {
      alignBubble(el);
      alignTable(el);
    }
  }

  // dir="auto" is not a decision the app made: it means "the first strong
  // letter wins", the very rule that scrambles an Arabic line opening with
  // an English product name. Only an explicit ltr/rtl is respected.
  function appDir(el) {
    var d = el.getAttribute("dir");
    return d !== null && d.toLowerCase() !== "auto" && !seen.has(el);
  }

  // The app wraps plain text in <span dir="auto"> (user messages). That
  // isolate would re-resolve the sentence from its first letter inside our
  // block, so it gets the dominant-script answer for its own text instead.
  function adoptAutoDir(el) {
    var autos;
    try {
      autos = el.querySelectorAll('[dir="auto" i]');
    } catch (e) {
      return;
    }
    for (var i = 0; i < autos.length; i++) {
      var a = autos[i];
      if (a.matches(EDITABLE + ",input,select,option")) continue;
      var d = directionOf(textFor(a));
      if (!d) continue;
      a.setAttribute("dir", d);
      seen.set(a, { sig: "auto", dir: d });
    }
  }

  // True when the box holds something interactive. The copy button Claude
  // Code places beside every code block does not count.
  function holdsControls(el) {
    var found;
    try {
      found = el.querySelectorAll(CONTROLS_INSIDE);
    } catch (e) {
      return true;
    }
    for (var i = 0; i < found.length; i++) {
      var c = found[i];
      var host = c.parentElement;
      if (c.tagName === "BUTTON" && host && host.querySelector(":scope > pre")) continue;
      return true;
    }
    return false;
  }

  // A paragraph inside a list item or a quote (loose lists, quoted steps),
  // and a list nested in another: the enclosing items, lists and quotes take
  // the direction of their own text, explicitly both ways, so an English
  // sub-list inside an Arabic item keeps its bullets on the left.
  function alignFlow(el) {
    var node = el.parentElement;
    for (var hops = 0; node && hops < 8; hops++) {
      var tag = node.tagName || "";
      if (!(FLOW.test(tag) || tag === "UL" || tag === "OL")) return;
      // Settled earlier in this pass (the other items of the same list):
      // its ancestors were settled with it.
      if (settled.has(node)) return;
      settled.add(node);
      if (appDir(node) || !isFlowBox(node) || holdsControls(node)) return;
      var d = directionOf(textFor(node));
      var prev = seen.get(node);
      if (d && (!prev || prev.dir !== d)) {
        mark(node, d);
        seen.set(node, { sig: "flow", dir: d });
      }
      node = node.parentElement;
    }
  }

  // Markdown lists and quotes, as opposed to the app's own lists (session
  // list, @ and / menus, todo list, grouped tool calls): those carry a role
  // or lay their rows out with flex, and turning them would mirror UI.
  function isFlowBox(node) {
    if (node.hasAttribute("role") || node.matches(CONTROL)) return false;
    var display = displayOf(node);
    // Not laid out yet (or no layout engine): judge by the tag alone.
    if (!display) return true;
    return display === (node.tagName === "LI" ? "list-item" : "block");
  }

  // User messages are inline-block bubbles pinned left by their flex parent —
  // direction alone cannot move them. The bubble pushes itself over with an
  // auto margin: touching the parent's alignment instead would drag every
  // sibling (tool cards, code blocks) along with it.
  //
  // Since 2.1 the bubble sits inside its turn's own boxes (the message box
  // and the bubble container), which hold this one message and nothing else;
  // a shrink-wrapped bubble is moved by their alignment, so no other turn
  // moves with it. In the main chat the prompt is a full-width sticky header
  // and only its text moves.
  function alignBubble(el) {
    var bubble = el.closest(BUBBLE) || el.closest(BUBBLE_HOST);
    if (!bubble || bubble.classList.contains("caf-rtl-bubble")) return;
    bubble.classList.add("caf-rtl-bubble");
    for (var host = bubble.parentElement; host && host.matches(BUBBLE_HOST); host = host.parentElement) {
      host.classList.add("caf-rtl-bubble-host");
    }
  }

  // A table is only as wide as its content and a block box ignores
  // text-align, so an Arabic table would sit on the left of a right-aligned
  // answer with its first column on the wrong side. The table itself carries
  // the direction; the cells keep resolving their own text.
  function alignTable(el) {
    var tag = el.tagName;
    var container = null;
    // (Lists are turned by alignFlow.)
    if (tag === "TD" || tag === "TH") container = el.closest("table");
    if (!container || container.classList.contains("caf-rtl")) return;
    if (appDir(container)) return;
    try {
      if (container.querySelector(TABLE_BLOCKERS)) return;
    } catch (e) {
      return;
    }
    if (directionOf(textFor(container)) !== "rtl") return;
    mark(container, "rtl");
    seen.set(container, { sig: "container", dir: "rtl" });
  }

  // Text in this app lands in plain divs and spans as often as in <p>, so we
  // walk up from the text node to the closest element that can actually be
  // aligned (inline boxes ignore text-align).
  function displayOf(el) {
    try {
      return getComputedStyle(el).display || "";
    } catch (e) {
      return "";
    }
  }

  function isInline(el) {
    var display = displayOf(el);
    // A detached or not-yet-styled node reports no display at all; fall back
    // to the tag so the direction still lands on a real block.
    if (!display) return INLINE_TAGS.test(el.tagName || "");
    return display.indexOf("inline") === 0 || display === "contents";
  }

  // A flex/grid container whose children are only text fragments (spans,
  // bold runs, links). Its children are blockified, so marking them
  // individually leaves the fragments themselves in left-to-right order —
  // only the container can put an Arabic sentence back in the right order.
  // True when the element holds text only — no nested layout to mirror.
  function isTextOnly(el) {
    try {
      return !el.querySelector(STRUCTURAL);
    } catch (e) {
      return false;
    }
  }

  // Fragments of one sentence are painted edge to edge. A control strip (the
  // composer, a toolbar) spaces its items out — flipping that would swap the
  // buttons around, so the spacing is what tells the two apart.
  function fragmentsAreContiguous(el) {
    var kids = el.children;
    var prev = null;
    for (var i = 0; i < kids.length; i++) {
      var r;
      try {
        r = kids[i].getBoundingClientRect();
      } catch (e) {
        return false;
      }
      if (prev && Math.abs(r.top - prev.top) < 2 && r.left - prev.right > 4) return false;
      prev = r;
    }
    return true;
  }

  function isTextRow(el) {
    if (!el || !FLEXISH.test(displayOf(el))) return false;
    var kids = el.children;
    if (!kids || kids.length < 2) return false;
    for (var i = 0; i < kids.length; i++) {
      if (!INLINE_TAGS.test(kids[i].tagName || "")) return false;
    }
    return isTextOnly(el) && fragmentsAreContiguous(el);
  }

  function blockAncestor(el) {
    // Inside a control row each text piece keeps to itself: climbing would
    // give the whole row (tool name plus an Arabic description) one direction
    // and swap its parts around.
    if (el.closest(CONTROL)) return el.matches(CONTROL) && el.children.length ? null : el;
    var hops = 0;
    while (el && el !== document.body && hops < 6) {
      if (!isInline(el)) break;
      // A child of a flex/grid container is blockified: it can be aligned on
      // its own, and climbing past it would hand the direction to a layout
      // row that only wants its items left where they are.
      if (el.parentElement && FLEXISH.test(displayOf(el.parentElement))) break;
      el = el.parentElement;
      hops++;
    }
    if (!el || el === document.body) return null;
    // Climb out of a fragmented text row so the whole sentence is ordered as
    // one run instead of a row of independently-aligned pieces.
    var guard = 0;
    while (
      el.parentElement &&
      el.parentElement !== document.body &&
      isTextRow(el.parentElement) &&
      guard < 4
    ) {
      el = el.parentElement;
      guard++;
    }
    return el;
  }

  // A plain <textarea> composer: its live value is invisible to the
  // observer, so the browser follows it with dir="auto"; plaintext bidi in
  // the stylesheet then orders and aligns every line on its own. A
  // contenteditable composer gets no attribute at all (see SKIP).
  function markTextarea(field) {
    if (field.tagName !== "TEXTAREA" || field.hasAttribute("dir")) return;
    field.setAttribute("dir", "auto");
    seen.set(field, { sig: "composer", dir: "auto" });
  }

  function applyFromText(node) {
    if (!node || !node.parentElement) return;
    if (!(node.nodeValue || "").trim()) return;
    var el = blockAncestor(node.parentElement);
    if (el) apply(el);
  }

  function scan(root) {
    if (!root || root.nodeType !== 1) return;
    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null);
    var node;
    var touched = new Set();
    while ((node = walker.nextNode())) {
      if (!(node.nodeValue || "").trim()) continue;
      if (!node.parentElement) continue;
      var el = blockAncestor(node.parentElement);
      if (el && !touched.has(el)) {
        touched.add(el);
        apply(el);
      }
    }
    var fields = root.querySelectorAll ? root.querySelectorAll("textarea") : [];
    for (var i = 0; i < fields.length; i++) markTextarea(fields[i]);
    markTextarea(root);
  }

  var queue = [];
  var pending = false;

  function flush() {
    pending = false;
    var batch = queue;
    queue = [];
    settled = new Set();
    try {
      // A very large batch (chat switch, history load) is cheaper to handle as
      // one pass over the container than as hundreds of individual updates.
      if (batch.length > MAX_QUEUE) {
        scan(document.body);
        return;
      }
      for (var i = 0; i < batch.length; i++) {
        var m = batch[i];
        if (m.type === "characterData") {
          applyFromText(m.target);
        } else {
          for (var j = 0; j < m.addedNodes.length; j++) {
            var n = m.addedNodes[j];
            if (n.nodeType === 1) scan(n);
            else if (n.nodeType === 3) applyFromText(n);
          }
        }
      }
    } catch (e) {
      // Never let a DOM shape change in Claude Code break the chat panel.
    }
  }

  function start() {
    try {
      scan(document.body);
    } catch (e) {}
    var observer = new MutationObserver(function (mutations) {
      for (var i = 0; i < mutations.length; i++) queue.push(mutations[i]);
      if (!pending) {
        pending = true;
        requestAnimationFrame(flush);
      }
    });
    observer.observe(document.body, {
      childList: true,
      subtree: true,
      characterData: true
    });
  }

  if (document.body) start();
  else document.addEventListener("DOMContentLoaded", start);
})();
/*CLAUDE-ARABIC-FIX-END*/
