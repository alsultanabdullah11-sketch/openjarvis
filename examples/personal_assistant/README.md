# Personal Assistant

An interactive, multi-turn AI assistant built on the OpenJarvis SDK. It keeps
track of the conversation, remembers long-term notes between sessions, and
uses tools (web search, calculator, weather, file reading) when they help.

## Requirements

- OpenJarvis installed (`uv sync`)
- An inference engine: a local one such as Ollama (`ollama serve && ollama pull qwen3:8b`),
  or a cloud model with `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` set in `.env`

## Usage

```bash
uv run python examples/personal_assistant/assistant.py                 # start chatting
uv run python examples/personal_assistant/assistant.py --name Friday   # rename it
uv run python examples/personal_assistant/assistant.py --engine cloud --model claude-sonnet-4-6
uv run python examples/personal_assistant/assistant.py --no-tools      # plain chat, faster on small models
uv run python examples/personal_assistant/assistant.py --ask "What's 17% of 2,340?"
```

## Commands

| Command | What it does |
|---|---|
| `/remember <fact>` | Save a note it will remember in every future session |
| `/notes` | List saved notes |
| `/forget <n>` / `/forget all` | Delete a note |
| `/tools on` / `/tools off` | Turn tool use on or off |
| `/clear` | Forget the current conversation |
| `/help`, `/quit` | Help, exit |

Notes are stored in `~/.openjarvis/assistant_notes.json`.

## How It Works

Each message is sent to the `orchestrator` agent together with the
assistant's persona, the current date and time, your saved notes, and the last
eight exchanges. The orchestrator decides whether to call a tool or answer
directly. With `--no-tools` the message goes straight to the model.
