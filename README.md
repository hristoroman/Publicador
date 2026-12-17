<p align="center">
  <img src="iconos/publicador-icono-1024.png" alt="Publicador" width="120">
</p>

<h1 align="center">Publicador</h1>

<p align="center">
  <strong>Upload a video once. Publish or schedule it on YouTube, Facebook, Instagram, TikTok and Threads.</strong><br>
  A self-hosted, local-first publishing tool for independent creators — no cloud account, no subscription, your tokens never leave your computer.
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-blue.svg"></a>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-blue.svg">
  <img alt="Flask" src="https://img.shields.io/badge/flask-3.x-lightgrey.svg">
  <img alt="Status: beta" src="https://img.shields.io/badge/status-beta-orange.svg">
</p>

---

## What is Publicador?

*Publicador* ("publisher" in Spanish) is a small web app that runs on your own laptop. You drop in a short
vertical video, write the title, description and hashtags once, pick the networks and the time — and Publicador
uploads it to every platform through each platform's **official API**, one after another, in the background.

It was built by a surgeon who publishes medical short-form content and was tired of uploading the same video five
times a day. Everything — the code, this documentation and the integrations — was developed with
[Claude Code](https://claude.com/claude-code).

### Why local-first?

Commercial schedulers (Buffer, Later, Hootsuite…) store your social-media tokens on their servers and charge per
channel. Publicador takes the opposite approach:

- **Your credentials stay on your machine.** OAuth tokens live in a local JSON file; there is no backend server.
- **You use your own developer apps.** Each user registers their own Google / Meta / TikTok app, so there is no shared
  quota and no third party in the middle.
- **Free and auditable.** ~3,500 lines of plain Python and vanilla JavaScript, no build step, three dependencies.

## Features

- **One form, five networks** — title, description and hashtags are adapted to each network's caption limit.
- **Scheduling** — pick a date and time. YouTube and Facebook store the schedule on their own servers (your laptop
  can be off); the other networks are published by your laptop at the chosen time — or, for Instagram, by your own
  free Cloudflare Worker (see **Publishing with the laptop off**).
- **Bulk upload** — select many videos plus an Excel/CSV sheet (or a public Google Sheets link) with titles,
  descriptions and dates. Rows are matched to files by name; empty dates are spread automatically over your
  posting slots without colliding with posts already scheduled.
- **Google Drive for desktop** — browse your Drive folder from the app and publish videos without re-uploading them.
- **Use it from your phone** — open the app from any device on the same Wi-Fi, protected by a PIN. Connecting or
  disconnecting accounts is only allowed from the laptop itself.
- **Multiple YouTube channels** — connect several channels (even from different Google accounts) and choose per post.
- **History and retries** — every post shows its status on each network (pending, publishing, scheduled, published,
  error) with a link to the live video, and failed uploads can be retried with one click.
- **Simulation mode** — networks that are not connected are *simulated*, so you can try the whole flow safely
  before connecting any real account.

## The five integrations

| Network | API used | Status | Notes |
|---|---|---|---|
| **YouTube** | YouTube Data API v3 (resumable upload) | ✅ Working | OAuth 2.0 with PKCE for a *Desktop app* client. Native scheduling via `publishAt`. Several channels supported. Until Google audits your Cloud project, videos uploaded through the API are forced to **private** — the app detects and reports this. |
| **Facebook** | Graph API v23 — Page Reels (`video_reels` + `rupload`) | ✅ Working | Publishes Reels to a Facebook Page you manage. Native scheduling (10 min – 75 days ahead). |
| **Instagram** | Graph API v23 — Instagram Reels (resumable upload) | ✅ Working | Uses the Instagram professional account linked to the selected Facebook Page (same Page token). If `ffmpeg` is installed, videos are re-encoded to Instagram's recommended profile (H.264/AAC, 30 fps, ≤1080 px, faststart). |
| **TikTok** | Login Kit + Content Posting API v2 | ✅ Working | OAuth 2.0 with PKCE. Two modes per post: **direct post** (with the privacy, comment/duet/stitch and branded-content disclosures TikTok requires) or **send to drafts/inbox**. Chunked upload for large files. Unaudited apps can only post privately. |
| **Threads** | Threads API (Meta) | 🧪 Simulation only | The destination exists in the UI and in the publishing pipeline, but the real upload is not implemented yet — see the [roadmap](ROADMAP.md). |

Each integration lives in its own module under [`publicador/publishers/`](publicador/publishers) and implements a
tiny interface ([`base.py`](publicador/publishers/base.py)): `is_connected()`, `publish(post)` and, optionally,
`accounts()` and `native_schedule`. Adding a new network means adding one class.

## Requirements

- **Python 3.10+** (developed on 3.12)
- **Windows, macOS or Linux** — the one-click launcher (`iniciar.bat`) is Windows-only; on other systems run it from a terminal.
- *Optional:* [`ffmpeg`](https://ffmpeg.org/) on your `PATH` (better Instagram compatibility)
- *Optional:* [Google Drive for desktop](https://www.google.com/drive/download/) (to publish straight from Drive)
- A developer app on each platform you want to use (see **Configuration**).

## Installation

```bash
git clone https://github.com/hristoroman/Publicador.git
cd Publicador/publicador

python -m venv .venv
# Windows:  .venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
python app.py
```

The app opens at **http://127.0.0.1:5050**. On Windows you can simply double-click `publicador/iniciar.bat`, which
creates the virtual environment, installs dependencies and starts the app.

> **Language note:** the user interface is currently in Spanish. An English UI is on the [roadmap](ROADMAP.md).

## Configuration

There is **no `.env` file and no secret in the code**. All credentials are entered in the app's **Conexiones**
(*Connections*) tab and saved locally in `publicador/data/conexiones.json`, which is git-ignored.

Every network starts in simulation mode, so you can skip any platform you do not need.

### YouTube
1. In [Google Cloud Console](https://console.cloud.google.com/) create a project and enable **YouTube Data API v3**.
2. Configure the OAuth consent screen and add yourself as a test user.
3. Create an **OAuth client ID** of type **Desktop app**.
4. In Publicador → *Conexiones* → YouTube, paste the client ID and secret and click *Conectar con Google*.
   The redirect URI used is `http://127.0.0.1:5050/oauth/youtube`.

### Facebook + Instagram
1. Create an app in [Meta for Developers](https://developers.facebook.com/) (use case: manage a Page / Instagram content).
2. In the Graph API Explorer, generate a **User access token** for your Page with the permissions
   `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`, `instagram_basic` and `instagram_content_publish`.
3. In Publicador → *Conexiones* → Facebook, paste the **App ID**, **App Secret** and the **user token**, then choose
   your Page. Publicador exchanges it for a long-lived Page token. If the Page has a linked Instagram professional
   account, Instagram is connected automatically.

### TikTok
1. Create an app in [TikTok for Developers](https://developers.tiktok.com/) with **Login Kit** and **Content Posting API**
   (scopes `user.info.basic`, `video.upload`, `video.publish`).
2. Register the redirect URI `http://127.0.0.1:5050/oauth/tiktok`.
3. In Publicador → *Conexiones* → TikTok, paste the **Client Key** and **Client Secret** and authorize.

### Environment variables (all optional)

| Variable | Default | Purpose |
|---|---|---|
| `PUBLICADOR_PORT` | `5050` | HTTP port. If you change it, update the OAuth redirect URIs too. |
| `PUBLICADOR_HOST` | `0.0.0.0` | Bind address. Use `127.0.0.1` to disable access from other devices. |
| `PUBLICADOR_DATA` | `publicador/data` | Where tokens, the database and videos are stored (useful for tests). |
| `PUBLICADOR_DRIVE` | auto-detected | Path to your Google Drive for desktop folder. |
| `PUBLICADOR_NO_WORKER` | — | If set, the background publisher does not run (nothing is posted). |
| `PUBLICADOR_NO_BROWSER` | — | If set, the browser is not opened on start. |

**Local folders:** to also pick videos and thumbnails from folders on the laptop (outside Google Drive), create `publicador/data/carpetas.json` with `{"Display name": "C:\\path\\to\\folder"}`. Each one appears at the top level of the file browser, next to the Drive folders.

## Publishing with the laptop off (optional, Cloudflare)

Instagram and TikTok have no scheduling in their APIs, so normally your laptop must be on at the scheduled time.
The [`nube/`](nube) folder contains a small **Cloudflare Worker** you deploy to **your own Cloudflare account**
(free plan) that does it for you:

- When you schedule an Instagram Reel 20+ minutes ahead, Publicador uploads the video to a **private R2 bucket**
  and the post to a **D1** queue, and shows it as *En la nube ☁*.
- A cron runs every minute. 10 minutes before the time it hands Instagram a **signed, expiring link** to the video
  (`video_url`); at the time it publishes, then deletes the video.
- Publicador syncs the result (link or error) when you open it again. Deleting a post also cancels it in the cloud.
- Security: the laptop talks to the Worker with a shared secret key; network tokens are stored **AES-GCM encrypted**
  in D1 and never returned; the bucket is never public. Turn on two-factor authentication in Cloudflare.
- Cost: free tiers (Workers, Cron, D1, R2 10 GB). The Worker refuses uploads above 8 GB and cleans up leftovers daily.
- TikTok will be added once the TikTok app passes TikTok's audit (unaudited apps can only post privately).

Setup (from `nube/`, with Node.js): create the bucket (`wrangler r2 bucket create publicador-videos`) and the database
(`wrangler d1 create publicador`, put its id in `wrangler.jsonc`, then `wrangler d1 execute publicador --remote --file=schema.sql`),
set your domain in `wrangler.jsonc`, add the secrets `CLAVE`, `FIRMA` and `CIFRADO` with `wrangler secret put`,
and `wrangler deploy`. Then in Publicador → *Conexiones* → *Nube*, enter the Worker URL and `CLAVE`, and tick Instagram.
Start with `"SIMULACION": "1"` to test the whole flow without posting.

## How it works

```
 Browser (laptop or phone)
        │  form / bulk sheet
        ▼
 Flask app (app.py) ──► SQLite (data/publicador.db): posts + one "target" per network
        │                         ▲
        │                         │ claims the next due target
        ▼                         │
 Background worker ───────────────┘
        │
        ├─► publishers/youtube.py   YouTube Data API v3
        ├─► publishers/meta.py      Facebook Page Reels · Instagram Reels
        ├─► publishers/tiktok.py    TikTok Content Posting API
        └─► publishers/__init__.py  Threads (simulated)
```

| File | Role |
|---|---|
| `app.py` | Flask routes, OAuth callbacks, PIN-protected LAN access, background worker |
| `db.py` | SQLite schema and job queue (`pendiente → publicando → programado/publicado/error`) |
| `conexiones.py` | Local token storage (`data/conexiones.json`) |
| `acceso.py` | PIN hashing, brute-force lockout, LAN address discovery |
| `hoja.py` | Excel/CSV/Google Sheets parser for bulk uploads, downloadable template |
| `drive.py` | Safe browsing of the Google Drive for desktop folder (no path traversal) |
| `static/`, `templates/` | Vanilla JS + CSS single-page UI |

## Security and privacy

- **Nothing sensitive is in this repository.** Tokens, the PIN hash, the session key, the post database and your
  videos all live in `publicador/data/`, which is excluded by [`.gitignore`](.gitignore). Never commit or share that folder.
- Access from other devices on your network requires a PIN (hashed with Werkzeug, 5-attempt lockout). Without a PIN,
  remote access is blocked entirely. Account connections can only be changed from `127.0.0.1`.
- Publicador talks only to the official APIs of Google, Meta and TikTok. It has no telemetry.
- Privacy policy and terms (Spanish), used for the platform app reviews:
  [privacy](https://hristoroman.github.io/Publicador/privacidad.html) ·
  [terms](https://hristoroman.github.io/Publicador/terminos.html).

If you find a security issue, please open a GitHub issue without including any tokens, or contact the maintainer
through the address on the privacy page.

## Roadmap

See [ROADMAP.md](ROADMAP.md). Highlights: real Threads publishing, English UI, automated tests, packaging as a
desktop app, and per-network captions.

## Contributing

Contributions are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md). Good first issues: translating the UI,
writing tests for `hoja.py` and `db.py`, and implementing the Threads publisher.

## License

[MIT](LICENSE) © 2026 Hristo Román
