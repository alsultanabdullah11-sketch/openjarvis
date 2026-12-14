#!/usr/bin/env python3
"""Personal Assistant — an interactive, multi-turn AI assistant on OpenJarvis.

Features:
  * Multi-turn chat that remembers the current conversation.
  * Long-term notes: tell it ``/remember <fact>`` and it keeps that fact
    across sessions (stored in ``~/.openjarvis/assistant_notes.json``).
  * Tools: web search, calculator, weather, file reading and a reasoning
    scratchpad, picked automatically by the orchestrator agent.
  * Slash commands for managing the session (type ``/help``).

Usage::

    python examples/personal_assistant/assistant.py
    python examples/personal_assistant/assistant.py --name Friday
    python examples/personal_assistant/assistant.py --engine cloud \
        --model claude-sonnet-4-6
    python examples/personal_assistant/assistant.py --no-tools   # plain chat
    python examples/personal_assistant/assistant.py --ask "What's 17% of 2,340?"
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

import click

DEFAULT_TOOLS = ["web_search", "calculator", "get_weather", "file_read", "think"]
NOTES_PATH = Path(
    os.environ.get("ASSISTANT_NOTES_PATH")
    or Path.home() / ".openjarvis" / "assistant_notes.json"
)
HISTORY_TURNS = 8  # how many recent exchanges to keep in the prompt
MAX_TURN_CHARS = 2000  # trim very long past messages to keep prompts small

HELP_TEXT = """\
Commands:
  /help              Show this help
  /remember <fact>   Save a long-term note (kept across sessions)
  /notes             List saved notes
  /forget <n>        Delete note number n (or 'all')
  /tools on|off      Toggle tool use (web search, calculator, ...)
  /clear             Forget the current conversation
  /quit              Exit (Ctrl-D also works)
"""


# ---------------------------------------------------------------------------
# Long-term notes
# ---------------------------------------------------------------------------


class Notes:
    """A tiny JSON-backed list of facts the user wants remembered."""

    def __init__(self, path: Path = NOTES_PATH) -> None:
        self.path = path
        self.items: List[str] = []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                self.items = [str(x) for x in data]
        except (OSError, ValueError):
            pass

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.items, indent=2), encoding="utf-8")

    def add(self, fact: str) -> None:
        self.items.append(fact)
        self._save()

    def remove(self, which: str) -> str:
        if which == "all":
            self.items.clear()
            self._save()
            return "All notes deleted."
        try:
            idx = int(which) - 1
            removed = self.items.pop(idx)
        except (ValueError, IndexError):
            return f"No note number {which!r}. Use /notes to see them."
        self._save()
        return f"Forgot: {removed}"


# ---------------------------------------------------------------------------
# Prompt construction
# ---------------------------------------------------------------------------


def _trim(text: str) -> str:
    if len(text) <= MAX_TURN_CHARS:
        return text
    return text[:MAX_TURN_CHARS] + " …[truncated]"


def build_prompt(
    name: str,
    notes: List[str],
    history: List[Tuple[str, str]],
    message: str,
    use_tools: bool,
) -> str:
    """Combine persona, notes, recent conversation and the new message."""
    now = datetime.now().strftime("%A, %d %B %Y, %H:%M")
    parts = [
        f"You are {name}, a friendly and capable personal AI assistant. "
        "Be concise, accurate and helpful. If you are unsure, say so. "
        f"The current local date and time is {now}.",
    ]
    if use_tools:
        parts.append(
            "You can use tools: web_search for current information, "
            "calculator for arithmetic, get_weather for forecasts, file_read "
            "for local files, and think for step-by-step reasoning. Use a tool "
            "only when it helps; otherwise answer directly."
        )
    if notes:
        parts.append(
            "Things the user asked you to remember:\n"
            + "\n".join(f"- {n}" for n in notes)
        )
    if history:
        lines = []
        for user_msg, reply in history[-HISTORY_TURNS:]:
            lines.append(f"User: {_trim(user_msg)}")
            lines.append(f"{name}: {_trim(reply)}")
        parts.append("Conversation so far:\n" + "\n".join(lines))
    parts.append(f"User's new message:\n{message}\n\nReply as {name}.")
    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# Assistant
# ---------------------------------------------------------------------------


class Assistant:
    def __init__(
        self,
        jarvis: object,
        name: str,
        notes: Notes,
        use_tools: bool,
        tools: List[str],
    ) -> None:
        self.j = jarvis
        self.name = name
        self.notes = notes
        self.use_tools = use_tools
        self.tools = tools
        self.history: List[Tuple[str, str]] = []

    def reply(self, message: str) -> str:
        prompt = build_prompt(
            self.name, self.notes.items, self.history, message, self.use_tools
        )
        if self.use_tools:
            answer = self.j.ask(prompt, agent="orchestrator", tools=self.tools)
        else:
            answer = self.j.ask(prompt)
        answer = (answer or "").strip() or "(no response)"
        self.history.append((message, answer))
        return answer

    def handle_command(self, line: str) -> Optional[str]:
        """Run a slash command. Returns text to print, or None to quit."""
        cmd, _, arg = line[1:].partition(" ")
        cmd, arg = cmd.lower(), arg.strip()
        if cmd in ("quit", "exit", "q"):
            return None
        if cmd == "help":
            return HELP_TEXT
        if cmd == "remember":
            if not arg:
                return "Usage: /remember <fact>"
            self.notes.add(arg)
            return f"Got it, I'll remember: {arg}"
        if cmd == "notes":
            if not self.notes.items:
                return "No saved notes yet. Add one with /remember <fact>."
            return "\n".join(f"{i}. {n}" for i, n in enumerate(self.notes.items, 1))
        if cmd == "forget":
            return self.notes.remove(arg) if arg else "Usage: /forget <n|all>"
        if cmd == "tools":
            if arg in ("on", "off"):
                self.use_tools = arg == "on"
            return f"Tools are {'on' if self.use_tools else 'off'}."
        if cmd == "clear":
            self.history.clear()
            return "Conversation cleared."
        return f"Unknown command /{cmd}. Type /help."


def _connect(model: Optional[str], engine_key: Optional[str]) -> object:
    try:
        from openjarvis import Jarvis
    except ImportError:
        click.echo(
            "Error: openjarvis is not installed. Install it with:  uv sync",
            err=True,
        )
        sys.exit(1)
    try:
        return Jarvis(model=model, engine_key=engine_key)
    except Exception as exc:  # pragma: no cover - depends on environment
        click.echo(f"Error: could not initialise Jarvis — {exc}", err=True)
        sys.exit(1)


ENGINE_HINT = (
    "Make sure an inference engine is available. For a local model:\n"
    "  ollama serve && ollama pull qwen3:8b\n"
    "For a cloud model, set ANTHROPIC_API_KEY or OPENAI_API_KEY in .env "
    "and pass --engine cloud --model <name>."
)


@click.command()
@click.option("--name", default="Jarvis", show_default=True, help="Assistant name.")
@click.option("--model", default=None, help="Model to use (default: from config).")
@click.option(
    "--engine",
    "engine_key",
    default=None,
    help="Engine backend: ollama, cloud, vllm, ... (default: auto-detect).",
)
@click.option("--no-tools", is_flag=True, help="Plain chat without tools.")
@click.option(
    "--tools",
    "tool_list",
    default=",".join(DEFAULT_TOOLS),
    show_default=True,
    help="Comma-separated tools available to the assistant.",
)
@click.option("--ask", "one_shot", default=None, help="Ask one question and exit.")
def main(
    name: str,
    model: Optional[str],
    engine_key: Optional[str],
    no_tools: bool,
    tool_list: str,
    one_shot: Optional[str],
) -> None:
    """Chat with your personal AI assistant."""
    tools = [t.strip() for t in tool_list.split(",") if t.strip()]
    j = _connect(model, engine_key)
    assistant = Assistant(j, name, Notes(), use_tools=not no_tools, tools=tools)

    try:
        if one_shot:
            try:
                click.echo(assistant.reply(one_shot))
            except Exception as exc:
                click.echo(f"Error: {exc}\n\n{ENGINE_HINT}", err=True)
                sys.exit(1)
            return

        click.secho(f"\n{name} is ready. Type /help for commands.\n", bold=True)
        while True:
            try:
                line = click.prompt(
                    click.style("You", fg="cyan", bold=True),
                    prompt_suffix=" › ",
                    default="",
                    show_default=False,
                ).strip()
            except (EOFError, KeyboardInterrupt, click.Abort):
                click.echo()
                break
            if not line:
                continue
            if line.startswith("/"):
                out = assistant.handle_command(line)
                if out is None:
                    break
                click.echo(out)
                continue
            try:
                answer = assistant.reply(line)
            except KeyboardInterrupt:
                click.echo("\n(interrupted)")
                continue
            except Exception as exc:
                click.secho(f"Error: {exc}", fg="red", err=True)
                click.echo(ENGINE_HINT, err=True)
                continue
            click.echo(f"{click.style(name, fg='green', bold=True)} › {answer}\n")
    finally:
        j.close()
        click.echo("Goodbye!")


if __name__ == "__main__":
    main()
