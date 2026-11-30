# Changelog

## 1.4.0

Rebuilt against Claude Code 2.1.332, whose chat panel changed a lot since 1.3.0. A new test suite renders the panel with its real 2.1.332 stylesheet rules and the DOM its components produce, plus 27 fixtures taken from a long real Arabic session (anonymized), and measures every run of text in Chrome: 157 tests in total, 108 of them in a real browser. 27 of the new tests fail on 1.3.0.

- **Fixed:** an Arabic line that opened with English came out scrambled ("**Claude Code** يدعم…", "- **R2:** يصير…", table cells and thinking blocks too). Claude Code 2.1 now gives paragraphs, list items, headings, quotes and cells `unicode-bidi: plaintext`, which lets the first letter pick the direction and silently overrode ours. The dominant language decides again, both ways.
- **Fixed:** your own message was scrambled when it opened with English ("PostHog مستقبلية…", "code execution مع MCP…"). The app wraps it in `<span dir="auto">`, which resolves from the first letter; that span now gets the dominant-language direction too.
- **Fixed:** in views without sticky turn headers, an Arabic message bubble stayed on the left: it is now an inline-block inside its turn's own boxes, which the patch now aligns (they hold that one message only). In the main chat the prompt is a full-width header and its Arabic text sits on the right.
- **Fixed:** in the composer, the visible text and the caret drifted apart (up to a few hundred pixels) as soon as a message mixed Arabic and English. Claude Code 2.1 paints the text in a mirror laid over a transparent field; the patch gave the two different directions. Both are now left to per-line resolution, so Arabic lines sit on the right, English lines on the left, and the caret stays on the text.
- **Fixed:** tool-call rows with an Arabic description were mirrored (the tool name jumped to the end). Rows that are controls (`<summary>`, buttons, Focus-view rows) keep their layout and height; only their text pieces get a reading order. The app's own lists (sessions, menus, todo list, grouped tool calls) are never turned either.
- **Fixed:** list items holding a nested list, loose lists (blank line between items), lists holding a code block and quotes holding a list kept their bullets, numbers and quote bar on the left. Lists and quotes now take the direction of their own words, explicitly both ways, so an English sub-list inside an Arabic item keeps its bullets on the left.
- **Fixed:** inline code and file paths no longer count towards a paragraph's language, so "المسار الكامل: `C:\…\quote.pdf`" stays Arabic.
- **Fixed:** `install.ps1` (manual install) corrupted non-ASCII characters of the Claude Code bundle under Windows PowerShell 5.1 and added a byte-order mark. It now reads and writes UTF-8 explicitly, repairs a bundle an older run damaged (from its `.bak`), and `-Remove` restores the files byte for byte.
- **New:** `npm run check:app` tells, after a Claude Code update, whether the panel the tests mirror still matches the installed version.
- **Known limitation:** an ISO date right after Arabic words is painted "26-11-2026" (read right to left it is 2026, 11, 26). That is the Unicode bidi algorithm; changing it would mean inserting marks into the text itself. A message whose lines mix languages takes one direction from its dominant language.

## 1.3.0

A test suite dedicated to mixed Arabic/English content (27 more tests in real Chrome, 109 in total) and the three issues it uncovered:

- **Fixed:** a mostly-English line that opened with an Arabic word flipped to the right. The direction was decided by the dominant language but written as `dir="auto"`, which the browser resolves from the first strong character instead. English lines are now marked explicitly, so the dominant language decides both ways.
- **Fixed:** an English line inside an Arabic block (a bullet in an Arabic list, a cell in an Arabic table) inherited the right alignment of its parent and drifted to the wrong side.
- **Fixed:** an Arabic item in a list pushed its bullet outside the list box, which overflowed the panel by a pixel and could clip the marker. The list now turns around with its items, so the indent is reserved on the correct side.

## 1.2.5

- **Fixed:** an Arabic user message dragged its neighbours to the right — tool cards next to it were indented in a staircase and lost their full width. The bubble was moving itself by changing its parent's alignment, which in a column layout moves every sibling. It now pushes itself over with its own margin and leaves the rest of the conversation alone.

## 1.2.4

Adds a real-browser test suite (33 tests in headless Chrome that measure where the text and boxes actually land) on top of the existing 47 — 80 in total. Two real bugs it caught:

- **Fixed:** Arabic tables were left on the left of a right-aligned answer with their first column on the wrong side. A table only takes the width of its content and a block box ignores text-align, so the table itself now carries the direction: first column on the right, table pushed to the right. English tables are untouched.
- **Fixed:** the composer row could have its buttons swapped when the text was Arabic. A row of sentence fragments is painted edge to edge while a control strip spaces its items out — the spacing now tells the two apart, so toolbars and the composer keep their layout.

## 1.2.3

- **Fixed:** a regression from 1.2.2 — the panel layout itself could be mirrored: tool cards drifted to the right in a staircase, indentation flipped and code blocks were clipped. `direction` is inherited, so flipping a box flips everything inside it. The direction is now only ever applied to boxes that contain text alone, never to boxes that hold layout (tool cards, buttons, code, nested containers).
- **Improved:** an English tool row sitting next to an Arabic message is left alone instead of being pulled right.

## 1.2.2

- **Fixed:** an Arabic sentence split into sibling fragments (a bold word, a link, a streamed run) inside a flex row came out scrambled — each fragment was aligned on its own while the fragments themselves stayed in left-to-right order. The row is now flipped as one sentence. Reproduced in a real browser and covered by tests.
- **Fixed:** layout rows (avatar, buttons, toolbars) are explicitly left alone — only rows made purely of text fragments are turned around.

## 1.2.1

Found and fixed by a new automated test suite (43 tests: extension-host behaviour on a simulated extensions folder, plus the injected script running in a real DOM).

- **Fixed:** a text replacement of the same length (e.g. an English word swapped for an Arabic one of equal length) was skipped and kept the wrong direction
- **Fixed:** text inside nested inline elements could get the direction on the inline box instead of the block, so the alignment did nothing — the payload no longer depends on the browser reporting a computed display
- **Fixed:** a font value containing CSS syntax could break or inject rules into the panel stylesheet; settings are now sanitized and the line height is clamped
- **Fixed:** one locked or read-only Claude Code folder no longer stops the running version from being patched — failures are reported per folder and the diagnostics screen shows them

## 1.2.0

- **New:** settings — pick the Arabic font (`claudeArabicFix.fontFamily`), line height, mirror the whole panel layout to RTL (`forceRtlLayout`), and turn the fix, the reload prompt or the status-bar item off
- **New:** status-bar indicator showing whether the fix is live on the running Claude Code version, with a Status / Diagnostics command (which versions are patched, which patch stamp, current settings)
- **Improved:** direction now follows the dominant script of a line, so an Arabic sentence quoting English terms no longer flips to LTR
- **Improved:** quotes, nested lists and table cells align and indent correctly in RTL; links, file paths and inline code are bidi-isolated so Arabic punctuation lands on the right side
- **Improved:** much lighter during streaming — each element is re-evaluated only when its text actually changes, and large DOM bursts collapse into a single pass
- **Fixed:** the fix no longer overrides a direction Claude Code set itself
- **Fixed:** patch code is written with unicode escapes so re-encoding of the bundle can never corrupt the RTL detection
- **Fixed:** removing or disabling the fix restores the original bundle byte-for-byte

## 1.1.0

- **Fixed:** updating this extension now refreshes the injected fix — previously an old patch stayed in place forever (patches are now version-stamped)
- **Fixed:** Claude Code auto-updates are now patched the moment the new version lands on disk (startup + live extension changes + a 10-minute safety check), so the next reload starts already fixed — no broken window in between
- **Fixed:** all installed Claude Code version folders are patched, not just one
- **Improved:** composer detection covers all `contenteditable` variants
- **Improved:** table cells (`td`/`th`) now get RTL auto-direction
- **Improved:** Arabic lists indent correctly from the right (the app uses physical `padding-left` in places)
- **Improved:** English lines inside the composer are no longer forced to right alignment

## 1.0.4

- Marketplace description and keywords update (Hebrew, BiDi); no code changes

## 1.0.3

- Arabic user message bubbles are pinned to the right (inline styles override the app's flex alignment)

## 1.0.2

- Right-align user messages: climb past inline wrappers to the nearest block container

## 1.0.1

- Fix RTL detection for user messages rendered in plain divs

## 1.0.0

- Initial release
