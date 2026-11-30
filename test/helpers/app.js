// A faithful stand-in for the Claude Code 2.1.332 chat panel: its real
// stylesheet rules (fixtures/claude-code-2.1.332.css) and the DOM its React
// components produce, mirrored from webview/index.js — class names, tags,
// nesting and the attributes the app sets itself (dir="auto",
// contenteditable="plaintext-only", aria-hidden mirrors).
const fs = require("fs");
const path = require("path");
const { marked } = require("marked");
const { render } = require("./browser");

const APP_CSS_FILE = path.join(__dirname, "..", "fixtures", "claude-code-2.1.332.css");
const APP_CSS = fs.readFileSync(APP_CSS_FILE, "utf8");

// VS Code theme variables the app stylesheet reads, plus a panel width close
// to a docked sidebar.
const PANEL_CSS =
  `
  :root { --vscode-chat-font-size: 13px; --vscode-chat-font-family: "Segoe UI", system-ui, sans-serif;
          --vscode-editor-font-family: Consolas, monospace; --vscode-editor-font-size: 12px;
          --app-input-border: #555; --app-primary-foreground: #ddd; --app-secondary-foreground: #999;
          --app-primary-background: #1f1f1f; --app-code-background: #111; --app-input-background: #2a2a2a;
          --app-tool-background: #252526; --app-monospace-font-family: Consolas, monospace;
          --corner-radius-medium: 6px; --corner-radius-large: 8px; --app-list-item-padding: 4px 8px; }
  body { color: #ddd; background: #1f1f1f; }
  #panel { width: 640px; }
` + APP_CSS;

// The main chat always carries `stickyMode` (the user prompt of each turn is
// a full-width sticky header); `{ sticky: false }` gives the plain message
// list used by other views, where a user bubble is shrink-wrapped.
function renderApp(html, options = {}) {
  const mode = options.sticky === false ? "" : " stickyMode_07S1Yg";
  return render(html, {
    ...options,
    panelCss: PANEL_CSS,
    wrap: (inner) =>
      `<div id="root"><div id="panel"><div class="messagesContainer_07S1Yg${mode}" id="chat">${inner}</div></div></div>`,
  });
}

function escapeHtml(text) {
  return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

// Markdown as react-markdown + GFM renders it in the app: plain semantic tags,
// links as <a target=_blank>, and every fenced block wrapped with its copy
// button.
function markdown(source) {
  const html = marked.parse(source, { gfm: true, async: false });
  return html
    .replace(
      /<pre>([\s\S]*?)<\/pre>/g,
      '<div class="codeBlockWrapper_-a7MRw"><button class="copyButton_-a7MRw" aria-label="Copy">⧉</button><pre>$1</pre></div>'
    )
    .replace(/<a href=/g, '<a target="_blank" rel="noopener noreferrer" href=');
}

// An assistant text turn: a timeline row holding the markdown root (a <span>).
function assistant(source, id = "a") {
  return `<div class="message_07S1Yg timelineMessage_07S1Yg" data-transcript-message="" id="${id}">
    <span class="root_-a7MRw">${markdown(source)}</span></div>`;
}

// A user turn: the .turn column, the turn's message box (classes
// `message userMessageContainer turnHeader stickyHeader`), the inner bubble
// container with its rewind control (t4), the bubble, the collapsible
// wrapper (U5) and the plain-text renderer (IQ), which the app renders as
// <span dir="auto">.
function user(text, id = "u") {
  return `<div class="turn_07S1Yg"><div class="message_07S1Yg userMessageContainer_07S1Yg turnHeader_07S1Yg stickyHeader_07S1Yg" data-transcript-message="" id="${id}-turn">
    <h3 class="visuallyHidden_1 screenReaderTurnHeading_07S1Yg" style="position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)">You said</h3>
    <div class="userMessageContainer_07S1Yg" id="${id}">
      <div class="rewind_1" style="position:absolute;top:0;right:0"><button aria-label="Rewind" style="display:none"></button></div>
      <div class="userMessage_07S1Yg" id="${id}-bubble">
        <div class="expandableContainer_1"><div class="contentWrapper_1"><div class="content_1">
          <div id="${id}-text"><span dir="auto">${escapeHtml(text)}</span></div>
        </div></div></div>
      </div>
    </div></div></div>`;
}

// A collapsed Bash tool call: <summary> (display:-webkit-box) with the bold
// tool name and the plain-text description Claude wrote.
function bashRow(description, id = "tool") {
  return `<div class="message_07S1Yg timelineMessage_07S1Yg"><div class="toolUse_uq5aLg">
    <div class="root_ZUQaOA" id="${id}">
      <summary class="toolSummary_ZUQaOA" id="${id}-summary"><span class="toolName_ZUQaOA"><span class="toolNameText_ZUQaOA">Bash </span><span class="toolNameTextSecondaryPlaintext_ZUQaOA" id="${id}-desc">${escapeHtml(description)}</span></span></summary>
      <div class="toolBody_ZUQaOA"><div class="toolBodyGrid_ZUQaOA">
        <div class="toolBodyRow_ZUQaOA"><div class="toolBodyRowLabel_ZUQaOA" id="${id}-label">IN</div>
          <div class="toolBodyRowContent_ZUQaOA"><pre><code>npm test</code></pre></div></div>
      </div></div>
    </div></div></div>`;
}

// A thinking block: <details> with an inline-flex summary and markdown inside.
function thinking(source, id = "think") {
  return `<div class="message_07S1Yg timelineMessage_07S1Yg"><details class="thinking_aHyQPQ thinkingV2_aHyQPQ" open id="${id}">
    <summary class="thinkingSummary_aHyQPQ" id="${id}-summary"><span>Thinking</span><svg width="16" height="16"></svg></summary>
    <div class="thinkingContent_aHyQPQ"><span class="root_-a7MRw">${markdown(source)}</span></div>
  </details></div>`;
}

// The composer: a transparent contenteditable="plaintext-only" field with an
// aria-hidden mirror on top that paints the visible text. Both are pre-wrap
// and keep the typed newlines as text.
function composer(text, id = "composer") {
  const body = escapeHtml(text);
  return `<fieldset class="inputContainer_cKsPxg" id="${id}"><div class="messageInputContainer_cKsPxg">
    <div class="messageInput_cKsPxg" contenteditable="plaintext-only" role="textbox" id="${id}-input">${body}</div>
    <div class="mentionMirror_cKsPxg" aria-hidden="true" id="${id}-mirror">${body}</div>
  </div></fieldset>`;
}

// AskUserQuestion: radio + label/description column.
function question(label, description, id = "q") {
  return `<div class="questionBlock_hONcXw"><div class="optionsContainer_hONcXw">
    <div class="option_hONcXw" role="radio" id="${id}"><div class="optionCheckbox_hONcXw" id="${id}-radio"><div class="radio_hONcXw" style="width:16px;height:16px"></div></div>
      <div class="optionContent_hONcXw"><div class="optionLabel_hONcXw" id="${id}-label">${escapeHtml(label)}</div>
        <div class="optionDescription_hONcXw" id="${id}-desc">${escapeHtml(description)}</div></div></div>
  </div></div>`;
}

module.exports = {
  renderApp,
  markdown,
  assistant,
  user,
  bashRow,
  thinking,
  composer,
  question,
  APP_CSS,
  APP_CSS_FILE,
};
