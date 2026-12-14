# Personal Assistant

An interactive, multi-turn AI assistant built on the OpenJarvis SDK. It keeps
track of the conversation, remembers long-term notes between sessions, and
uses tools (web search, calculator, weather, file reading) when they help.

You can talk to it in two ways:

- **Terminal:** `assistant.py`
- **Web chat:** `web.py`, a password-protected chat page that works on phones
  and computers. You can run it on your own computer or host it online (see
  [Web chat](#web-chat) below).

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

## Web chat

`web.py` serves a chat page with the same assistant, notes and commands.
Each browser tab has its own conversation, and **New chat** starts a fresh
one. Saved notes are shared by all of them.

### On your own computer

```bash
uv sync --extra server
ASSISTANT_PASSWORD=choose-a-password uv run python examples/personal_assistant/web.py
```

Open http://localhost:8080 and sign in with your password. A phone on the
same Wi-Fi can open `http://<your-computer's-local-IP>:8080`.

It refuses to start without `ASSISTANT_PASSWORD` unless you add
`--host 127.0.0.1` (this computer only).

### Hosted online (reach it from anywhere)

The repository includes a Docker image (`deploy/docker/Dockerfile.assistant`)
and a [Render](https://render.com) blueprint (`render-assistant.yaml`) that
use a Claude model, so no GPU is needed.

1. Get an API key at [console.anthropic.com](https://console.anthropic.com)
   (paid per message).
2. Sign up at [render.com](https://render.com) with your GitHub account.
3. Choose **New > Blueprint**, pick this repository and the branch that has
   this code, and set the blueprint path to `render-assistant.yaml`.
4. When asked, enter `ASSISTANT_PASSWORD` (make one up) and
   `ANTHROPIC_API_KEY`.
5. Wait for the first build (10–20 minutes), then open the
   `https://personal-assistant-….onrender.com` address Render shows you.
   On a phone, use "Add to Home Screen" to make it feel like an app.

Things to know about Render's free plan:

- It sleeps after 15 minutes without use, so the first message afterwards
  takes about a minute.
- Saved notes are lost whenever the service restarts or redeploys. A paid
  plan with a persistent disk keeps them: mount the disk at `/data` and set
  `ASSISTANT_NOTES_PATH=/data/assistant_notes.json`.

The same image runs on any Docker host:

```bash
docker build -f deploy/docker/Dockerfile.assistant -t personal-assistant .
docker run -p 8080:8080 -e ASSISTANT_PASSWORD=... -e ANTHROPIC_API_KEY=... \
    personal-assistant
```

### Settings

| Variable | Default | Meaning |
|---|---|---|
| `ASSISTANT_PASSWORD` | (required) | Password for the chat page |
| `ASSISTANT_NAME` | `Jarvis` | The assistant's name |
| `ASSISTANT_ENGINE` | auto (`cloud` in Docker) | Engine backend |
| `ASSISTANT_MODEL` | from config (`claude-sonnet-4-6` in Docker) | Model |
| `ASSISTANT_NOTES_PATH` | `~/.openjarvis/assistant_notes.json` | Where notes are kept |
| `PORT` | `8080` | Web server port |

On the web, the assistant can search the web, do maths and check the weather.
File reading is turned off there so the page can't read the server's files.
