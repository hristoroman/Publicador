# Contributing to Publicador

Thanks for your interest! Publicador is small on purpose: plain Python + Flask on the backend, vanilla JavaScript
on the frontend, no build step.

## Development setup

```bash
git clone https://github.com/hristoroman/Publicador.git
cd Publicador/publicador
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Safe mode: separate data folder, nothing is published, no browser pop-up
PUBLICADOR_DATA=/tmp/publicador-dev PUBLICADOR_NO_WORKER=1 PUBLICADOR_NO_BROWSER=1 python app.py
```

Networks that are not connected run in **simulation mode**, so you can work on the whole flow without real accounts.

## Adding a network

1. Create `publicador/publishers/<network>.py` with a class extending `Publisher` (see `base.py`).
2. Implement `is_connected()` and `publish(post)`; return the public URL of the published video.
3. Set `native_schedule = True` if the platform can store scheduled posts on its own servers.
4. Register it in `publishers/__init__.py`.

## Rules

- **Never commit credentials, tokens, `publicador/data/`, or real videos.** Check `git status` before every commit.
  If you paste API responses in an issue, redact tokens first.
- Keep dependencies to a minimum and explain any new one in your pull request.
- Code comments and UI strings are currently in Spanish; new code may use English comments.
- One feature or fix per pull request, with a short description of how you tested it.
