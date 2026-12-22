import json
import shutil
import subprocess
from pathlib import Path

import pytest

APP_JS = Path(__file__).resolve().parent.parent / "static" / "js" / "app.js"


def _copy_text_source() -> str:
    source = APP_JS.read_text(encoding="utf-8")
    start = source.index("async function copyText")
    end = source.index("\nfunction avatar", start)
    return source[start:end]


def test_copy_button_uses_copy_text_helper():
    source = APP_JS.read_text(encoding="utf-8")
    helper = _copy_text_source()
    assert "navigator.clipboard.writeText" in helper
    assert "window.isSecureContext" in helper
    assert 'document.execCommand("copy")' in helper
    assert "document.createElement(\"textarea\")" in helper
    assert 'const ok = await copyText(item.link);' in source
    assert 'toast("URLをコピーしました")' in source
    assert 'toast("コピーできませんでした")' in source
    assert "await navigator.clipboard.writeText(item.link)" not in source


NODE_HARNESS = r"""
const helperSource = process.argv[1];
const scenario = process.argv[2];

function makeTextarea() {
  const node = {
    value: "",
    readOnly: false,
    style: {},
    attrs: {},
    focused: false,
    selected: false,
    selection: null,
    parent: null,
    setAttribute(name, value) { this.attrs[name] = String(value); },
    focus(opts) {
      if (this._focusThrows) throw new Error("focus failed");
      this.focused = true;
      this.focusOpts = opts;
      document.activeElement = this;
    },
    select() { this.selected = true; },
    setSelectionRange(start, end) { this.selection = [start, end]; },
    remove() {
      this.parent = null;
      document.body.children = document.body.children.filter((child) => child !== this);
    },
  };
  return node;
}

const document = {
  body: {
    children: [],
    appendChild(node) {
      node.parent = this;
      this.children.push(node);
      return node;
    },
  },
  activeElement: { id: "prev", focus() { document.activeElement = this; this.focused = true; } },
  created: [],
  createElement(tag) {
    if (tag !== "textarea") throw new Error("unexpected tag " + tag);
    const node = makeTextarea();
    this.created.push(node);
    return node;
  },
  execCommand(cmd) {
    this.lastCommand = cmd;
    if (scenario === "exec-false") return false;
    if (scenario === "exec-throw") throw new Error("exec failed");
    return cmd === "copy";
  },
  getSelection() {
    return {
      rangeCount: 0,
      getRangeAt() { throw new Error("no ranges"); },
      removeAllRanges() {},
      addRange() {},
    };
  },
};

const navigator = { clipboard: null };
const window = { isSecureContext: false };
let clipboardCalls = [];

if (scenario === "secure-success") {
  window.isSecureContext = true;
  navigator.clipboard = {
    writeText: async (text) => { clipboardCalls.push(text); },
  };
} else if (scenario === "secure-reject") {
  window.isSecureContext = true;
  navigator.clipboard = {
    writeText: async () => { throw new Error("denied"); },
  };
} else if (scenario === "insecure") {
  window.isSecureContext = false;
  navigator.clipboard = {
    writeText: async () => { throw new Error("should not be called"); },
  };
} else if (scenario === "no-clipboard") {
  window.isSecureContext = true;
  navigator.clipboard = undefined;
} else if (scenario === "focus-fallback") {
  window.isSecureContext = false;
}

const copyText = eval(`(${helperSource})`);

(async () => {
  if (scenario === "focus-fallback") {
    const originalCreate = document.createElement.bind(document);
    document.createElement = (tag) => {
      const node = originalCreate(tag);
      const originalFocus = node.focus.bind(node);
      node.focus = (opts) => {
        if (opts) throw new Error("preventScroll unsupported");
        return originalFocus();
      };
      return node;
    };
  }

  const ok = await copyText("https://example.com/article");
  const textarea = document.created[0] || null;
  const result = {
    ok,
    clipboardCalls,
    command: document.lastCommand || null,
    leftover: document.body.children.length,
    textarea: textarea && {
      value: textarea.value,
      readOnly: textarea.readOnly,
      ariaHidden: textarea.attrs["aria-hidden"],
      position: textarea.style.position,
      top: textarea.style.top,
      left: textarea.style.left,
      opacity: textarea.style.opacity,
      fontSize: textarea.style.fontSize,
      selected: textarea.selected,
      selection: textarea.selection,
      removed: textarea.parent == null,
    },
    restoredFocus: document.activeElement && document.activeElement.id === "prev",
  };
  process.stdout.write(JSON.stringify(result));
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""


def _run_copy_text(scenario: str) -> dict:
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not available")
    completed = subprocess.run(
        [node, "-e", NODE_HARNESS, _copy_text_source(), scenario],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(completed.stdout)


def test_copy_text_uses_clipboard_in_secure_context():
    result = _run_copy_text("secure-success")
    assert result["ok"] is True
    assert result["clipboardCalls"] == ["https://example.com/article"]
    assert result["textarea"] is None


@pytest.mark.parametrize("scenario", ["secure-reject", "insecure", "no-clipboard", "focus-fallback"])
def test_copy_text_falls_back_to_textarea(scenario):
    result = _run_copy_text(scenario)
    assert result["ok"] is True
    assert result["command"] == "copy"
    assert result["leftover"] == 0
    textarea = result["textarea"]
    assert textarea["value"] == "https://example.com/article"
    assert textarea["readOnly"] is True
    assert textarea["ariaHidden"] == "true"
    assert textarea["position"] == "fixed"
    assert textarea["top"] == "0"
    assert textarea["left"] == "-9999px"
    assert textarea["opacity"] == "0"
    assert textarea["fontSize"] == "16px"
    assert textarea["selected"] is True
    assert textarea["selection"] == [0, len("https://example.com/article")]
    assert textarea["removed"] is True
    assert result["restoredFocus"] is True


def test_copy_text_returns_false_when_exec_command_fails():
    result = _run_copy_text("exec-false")
    assert result["ok"] is False
    assert result["leftover"] == 0


def test_copy_text_returns_false_when_exec_command_throws():
    result = _run_copy_text("exec-throw")
    assert result["ok"] is False
    assert result["leftover"] == 0
