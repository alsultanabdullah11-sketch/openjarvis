#!/usr/bin/env python3
# ruff: noqa: E501  (long lines are inside the HTML template below)
"""Web chat for the personal assistant — talk to it from any browser.

Starts a small password-protected web server with a mobile-friendly chat page.
It uses the same assistant as ``assistant.py`` (persona, saved notes, tools).

Usage::

    # On your own computer (open http://localhost:8080):
    ASSISTANT_PASSWORD=choose-a-password python examples/personal_assistant/web.py

    # With a cloud model:
    ASSISTANT_PASSWORD=... ANTHROPIC_API_KEY=... \\
        python examples/personal_assistant/web.py --engine cloud \\
        --model claude-sonnet-4-6

Settings can also come from environment variables, which is how a hosting
service configures it: ``ASSISTANT_PASSWORD``, ``ASSISTANT_NAME``,
``ASSISTANT_MODEL``, ``ASSISTANT_ENGINE``, ``ASSISTANT_NOTES_PATH``, ``PORT``.
"""

# No "from __future__ import annotations": FastAPI must resolve the request
# model defined inside create_app() at runtime.

import hmac
import os
import sys
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Optional

import click

sys.path.insert(0, str(Path(__file__).resolve().parent))
from assistant import Assistant, Notes  # noqa: E402

# file_read is left out on purpose: on a server it would let the chat read
# the server's own files.
WEB_TOOLS = ["web_search", "calculator", "get_weather", "think"]
MAX_SESSIONS = 50
MAX_MESSAGE_CHARS = 8000


class ChatService:
    """Keeps one conversation per browser tab, sharing the model and notes."""

    def __init__(self, jarvis: object, name: str, notes: Notes) -> None:
        self.jarvis = jarvis
        self.name = name
        self.notes = notes
        self._sessions: OrderedDict[str, Assistant] = OrderedDict()
        self._lock = threading.Lock()

    def _session(self, session_id: str) -> Assistant:
        a = self._sessions.get(session_id)
        if a is None:
            a = Assistant(
                self.jarvis, self.name, self.notes, use_tools=True, tools=WEB_TOOLS
            )
            self._sessions[session_id] = a
            while len(self._sessions) > MAX_SESSIONS:
                self._sessions.popitem(last=False)
        self._sessions.move_to_end(session_id)
        return a

    def chat(self, session_id: str, message: str) -> str:
        with self._lock:  # one model call at a time keeps the engine simple
            assistant = self._session(session_id)
            if message.startswith("/"):
                if message.split()[0].lower() in ("/quit", "/exit", "/q"):
                    return "Just close the tab when you're done."
                out = assistant.handle_command(message)
                return out or ""
            return assistant.reply(message)


def create_app(service: ChatService, password: str):  # noqa: ANN201
    from fastapi import Depends, FastAPI, Header, HTTPException
    from fastapi.responses import HTMLResponse
    from pydantic import BaseModel

    app = FastAPI(title=f"{service.name} web chat", docs_url=None, redoc_url=None)

    def check_auth(authorization: str = Header(default="")) -> None:
        if not password:
            return
        given = authorization.removeprefix("Bearer ").strip()
        if not hmac.compare_digest(given.encode(), password.encode()):
            time.sleep(1)  # slow down password guessing
            raise HTTPException(status_code=401, detail="Wrong password")

    class ChatIn(BaseModel):
        message: str
        session: str = "default"

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return PAGE.replace("__NAME__", _html_escape(service.name))

    @app.get("/health")
    def health() -> dict:
        return {"ok": True}

    @app.post("/api/login", dependencies=[Depends(check_auth)])
    def login() -> dict:
        return {"ok": True, "name": service.name}

    @app.post("/api/chat", dependencies=[Depends(check_auth)])
    def chat(body: ChatIn) -> dict:
        message = body.message.strip()[:MAX_MESSAGE_CHARS]
        if not message:
            raise HTTPException(status_code=400, detail="Empty message")
        try:
            reply = service.chat(body.session[:64], message)
        except Exception as exc:  # surface engine problems in the chat
            raise HTTPException(
                status_code=502, detail=f"The model didn't answer: {exc}"
            ) from exc
        return {"reply": reply}

    return app


def _html_escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


@click.command()
@click.option("--name", default=lambda: os.environ.get("ASSISTANT_NAME", "Jarvis"))
@click.option("--model", default=lambda: os.environ.get("ASSISTANT_MODEL") or None)
@click.option(
    "--engine",
    "engine_key",
    default=lambda: os.environ.get("ASSISTANT_ENGINE") or None,
    help="Engine backend: ollama, cloud, ... (default: auto-detect).",
)
@click.option("--host", default="0.0.0.0", show_default=True)
@click.option("--port", default=lambda: int(os.environ.get("PORT", "8080")), type=int)
def main(
    name: str,
    model: Optional[str],
    engine_key: Optional[str],
    host: str,
    port: int,
) -> None:
    """Serve the assistant as a web chat page."""
    password = os.environ.get("ASSISTANT_PASSWORD", "")
    local_only = host in ("127.0.0.1", "localhost", "::1")
    if not password and not local_only:
        click.echo(
            "Refusing to start without a password, because anyone who can "
            "reach this computer could use your assistant.\n"
            "Set one, for example:\n"
            "  ASSISTANT_PASSWORD=choose-a-password python "
            "examples/personal_assistant/web.py\n"
            "or run only for this computer with --host 127.0.0.1",
            err=True,
        )
        sys.exit(1)

    try:
        import uvicorn

        from openjarvis import Jarvis
    except ImportError as exc:
        click.echo(
            f"Missing dependency ({exc.name}). Install with:\n"
            "  uv sync --extra server --extra inference-cloud",
            err=True,
        )
        sys.exit(1)

    jarvis = Jarvis(model=model, engine_key=engine_key)
    service = ChatService(jarvis, name, Notes())
    app = create_app(service, password)
    shown = "localhost" if host in ("0.0.0.0", "::") else host
    click.echo(f"{name} web chat running at http://{shown}:{port}")
    try:
        uvicorn.run(app, host=host, port=port, log_level="warning")
    finally:
        jarvis.close()


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#0f1115">
<meta name="apple-mobile-web-app-capable" content="yes">
<title>__NAME__</title>
<style>
:root {
  --bg: #f6f7f9; --panel: #ffffff; --text: #16181d; --muted: #6b7280;
  --line: #e3e5ea; --me: #2f6fed; --me-text: #ffffff; --bot: #eef0f4;
  --danger: #c53030;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #0f1115; --panel: #171a21; --text: #e8eaee; --muted: #9aa1ad;
    --line: #262a33; --me: #3b7bff; --me-text: #ffffff; --bot: #1f232c;
    --danger: #f87171;
  }
}
* { box-sizing: border-box; }
html, body { height: 100%; margin: 0; }
body {
  background: var(--bg); color: var(--text);
  font: 16px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  display: flex; flex-direction: column;
}
header {
  display: flex; align-items: center; gap: 12px;
  padding: 12px 16px; padding-top: max(12px, env(safe-area-inset-top));
  background: var(--panel); border-bottom: 1px solid var(--line);
}
header h1 { font-size: 17px; margin: 0; flex: 1; }
header .dot { width: 9px; height: 9px; border-radius: 50%; background: #22c55e; }
button {
  font: inherit; border: 1px solid var(--line); background: var(--panel);
  color: var(--text); border-radius: 10px; padding: 7px 12px; cursor: pointer;
}
button.primary { background: var(--me); color: var(--me-text); border-color: var(--me); }
button:disabled { opacity: .5; cursor: default; }
#log {
  flex: 1; overflow-y: auto; padding: 16px; display: flex;
  flex-direction: column; gap: 10px;
}
.msg {
  max-width: min(680px, 85%); padding: 10px 14px; border-radius: 16px;
  white-space: pre-wrap; overflow-wrap: anywhere;
}
.me { align-self: flex-end; background: var(--me); color: var(--me-text);
      border-bottom-right-radius: 4px; }
.bot { align-self: flex-start; background: var(--bot); border-bottom-left-radius: 4px; }
.err { align-self: center; color: var(--danger); font-size: 14px; }
.msg pre { background: rgba(0,0,0,.18); padding: 8px; border-radius: 8px;
           overflow-x: auto; white-space: pre; margin: 6px 0; }
.msg code { font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 14px; }
.typing { color: var(--muted); font-style: italic; }
.hint { color: var(--muted); font-size: 14px; text-align: center; margin: auto 0; }
form#composer {
  display: flex; gap: 8px; padding: 10px 12px;
  padding-bottom: max(10px, env(safe-area-inset-bottom));
  background: var(--panel); border-top: 1px solid var(--line);
}
textarea {
  flex: 1; resize: none; font: inherit; color: var(--text);
  background: var(--bg); border: 1px solid var(--line); border-radius: 12px;
  padding: 9px 12px; max-height: 160px;
}
textarea:focus, input:focus { outline: 2px solid var(--me); outline-offset: -1px; }
#login {
  position: fixed; inset: 0; background: var(--bg); display: flex;
  align-items: center; justify-content: center; padding: 16px;
}
#login form {
  background: var(--panel); border: 1px solid var(--line); border-radius: 16px;
  padding: 24px; width: 100%; max-width: 340px; display: flex;
  flex-direction: column; gap: 12px;
}
#login h2 { margin: 0; font-size: 20px; }
#login input {
  font: inherit; padding: 10px 12px; border-radius: 10px; color: var(--text);
  border: 1px solid var(--line); background: var(--bg);
}
#login .err { text-align: left; min-height: 1.2em; }
.hidden { display: none !important; }
</style>
</head>
<body>
<header>
  <span class="dot"></span>
  <h1>__NAME__</h1>
  <button id="newchat" type="button" title="Start a new conversation">New chat</button>
</header>
<main id="log">
  <p class="hint" id="hint">Say hello. Type <b>/help</b> to see commands like
  <b>/remember</b>.</p>
</main>
<form id="composer">
  <textarea id="input" rows="1" placeholder="Message __NAME__…" autocomplete="off"></textarea>
  <button class="primary" id="send" type="submit">Send</button>
</form>

<div id="login" class="hidden">
  <form id="loginform">
    <h2>__NAME__</h2>
    <input id="password" type="password" placeholder="Password"
           autocomplete="current-password" required>
    <button class="primary" type="submit">Sign in</button>
    <div class="err" id="loginerr"></div>
  </form>
</div>

<script>
(() => {
  const store = {
    get(k) { try { return localStorage.getItem(k); } catch { return null; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch {} },
    del(k) { try { localStorage.removeItem(k); } catch {} },
  };
  const newId = () => Math.random().toString(36).slice(2) + Date.now().toString(36);
  let password = store.get("pa_password") || "";
  let session = store.get("pa_session") || newId();
  store.set("pa_session", session);

  const $ = (id) => document.getElementById(id);
  const log = $("log"), input = $("input"), send = $("send");

  function esc(s) {
    return s.replace(/[&<>"]/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
  }
  // Light formatting: ```code blocks```, `inline code`, **bold**.
  function format(text) {
    return esc(text)
      .replace(/```[a-zA-Z0-9_-]*\n?([\s\S]*?)```/g, "<pre><code>$1</code></pre>")
      .replace(/`([^`\n]+)`/g, "<code>$1</code>")
      .replace(/\*\*([^*\n]+)\*\*/g, "<b>$1</b>");
  }
  function add(cls, text) {
    $("hint")?.remove();
    const div = document.createElement("div");
    div.className = "msg " + cls;
    div.innerHTML = cls === "me" ? esc(text) : format(text);
    log.appendChild(div);
    log.scrollTop = log.scrollHeight;
    return div;
  }

  async function api(path, body) {
    const res = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json",
                 "Authorization": "Bearer " + password },
      body: JSON.stringify(body || {}),
    });
    if (res.status === 401) {
      showLogin(store.get("pa_password") ? "Please sign in again." : "");
      throw null;
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || ("Error " + res.status));
    return data;
  }

  function showLogin(msg) {
    $("login").classList.remove("hidden");
    $("loginerr").textContent = msg || "";
    $("password").focus();
  }

  $("loginform").addEventListener("submit", async (e) => {
    e.preventDefault();
    password = $("password").value;
    try {
      await api("/api/login");
      store.set("pa_password", password);
      $("login").classList.add("hidden");
      input.focus();
    } catch (err) {
      if (err) $("loginerr").textContent = err.message;
      else $("loginerr").textContent = "Wrong password.";
    }
  });

  $("composer").addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text) return;
    input.value = ""; autosize();
    add("me", text);
    send.disabled = true;
    const typing = add("bot typing", "Thinking…");
    try {
      const data = await api("/api/chat", { message: text, session });
      typing.remove();
      add("bot", data.reply);
    } catch (err) {
      typing.remove();
      if (err) add("err", err.message);
    } finally {
      send.disabled = false;
      input.focus();
    }
  });

  input.addEventListener("keydown", (e) => {
    // Enter sends on computers; on phones Enter adds a new line.
    if (e.key === "Enter" && !e.shiftKey && !("ontouchstart" in window)) {
      e.preventDefault();
      $("composer").requestSubmit();
    }
  });
  function autosize() {
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 160) + "px";
  }
  input.addEventListener("input", autosize);

  $("newchat").addEventListener("click", () => {
    session = newId();
    store.set("pa_session", session);
    log.innerHTML = '<p class="hint" id="hint">New conversation started.</p>';
    input.focus();
  });

  // Check the saved password (or whether one is needed) on load.
  api("/api/login").then(() => input.focus()).catch((err) => {
    if (err) add("err", err.message);
  });
})();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    main()
