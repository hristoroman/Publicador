# Roadmap

Publicador is in **beta**: it is used daily to publish real content, but it is still a one-person project.
This roadmap is a plan, not a promise — priorities may change with feedback from users and contributors.

## ✅ Done

- [x] **Phase 1 — Core app:** local Flask app, SQLite job queue, background worker, simulation mode for every network.
- [x] **Phase 2 — Meta:** Facebook Page Reels with native scheduling; Instagram Reels through the linked Page, with optional `ffmpeg` re-encoding.
- [x] **Phase 3 — YouTube:** OAuth with PKCE, resumable uploads, native scheduling (`publishAt`), multiple channels.
- [x] **Phase 4 — TikTok:** Content Posting API with direct post and drafts, chunked uploads, all disclosures required by TikTok's UX guidelines.
- [x] Bulk upload from Excel / CSV / Google Sheets with automatic time-slot distribution.
- [x] Google Drive for desktop integration.
- [x] PIN-protected access from phones on the same Wi-Fi.

## 🔜 Next (v1.0)

- [ ] **Threads:** implement real publishing with the Threads API (video containers + publish), sharing the Meta connection.
- [ ] **English UI** and an i18n layer so the interface can be translated (Spanish stays the default for existing users).
- [ ] **Automated tests:** unit tests for `hoja.py` (sheet parsing, dates/times), `db.py` (queue and scheduling) and the publishers against mocked APIs; GitHub Actions CI.
- [ ] **Token health checks:** warn before tokens expire or permissions are revoked, instead of failing at publish time.
- [ ] **Setup wizard:** step-by-step in-app guides for creating each developer app.

## 🧭 Later

- [ ] **Per-network captions and titles** (e.g. a shorter TikTok caption, different hashtags per platform).
- [ ] **Packaged desktop app** (Windows installer / macOS app) so non-technical creators do not need Python.
- [ ] **More destinations:** LinkedIn video, X, Pinterest, Bluesky.
- [ ] **AI-assisted metadata (optional, opt-in):** suggest titles, descriptions and hashtags from the video transcript using Claude, always reviewed by the creator before publishing.
- [ ] **Basic analytics:** pull views/likes back from each API into the history view.
- [ ] **Encrypted token storage** using the operating system keychain.

## 💡 Ideas welcome

Open an issue with the label `idea` — especially if you are a creator with a workflow Publicador does not cover yet.
