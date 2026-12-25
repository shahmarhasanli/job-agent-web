# job-agent-web

Public job search website: people sign in, add a CV and see tech jobs that fit them. Not part of ShahAgent.
FastAPI + SQLAlchemy (sync) + PostgreSQL, and React 19 + TypeScript in `web/`. The personal, single-user version
is `../job-agent/`; working code is copied from there, never imported.

## Commands

```powershell
uv sync --all-groups ; npm --prefix web install
uv run python -m scripts.database start     # local PostgreSQL on port 5434. No Docker.
uv run python -m scripts.serve              # API on 8010; starts the database and migrates
npm --prefix web run dev                    # pages on 5174
uv run ruff check . ; uv run ruff format .
uv run pytest                               # needs the local database
npm --prefix web run build ; npm --prefix web test
uv run alembic revision --autogenerate -m "what changed"   # after a models change; review it
```

In development, sign-in codes appear in the API's log instead of an email.

## Layout

- `app/core/`: `ownership.py` (keeps people's data apart), `db.py`, `ratelimit.py`, `mail.py`, `config.py`.
- `app/features/<name>/`: one folder per feature. `app/models.py` lists every table; add new models there.
- `migrations/security.py`: `owned()` or `shared()` must be called for every new table.
- `web/src/`: `i18n.tsx` (texts), `api.ts` (calls), `parts.tsx` (shared parts), `pages/`.

## Rules

- A table with personal data mixes in `Owned`, calls `owned()` in its migration and gets an example row in
  `tests/test_ownership.py`. Read it only through `db.owned_session(user.id)`.
- The app connects as `jobweb_app`, never as the database owner. It refuses to start otherwise.
- Never log or return a CV, an email address or a code. The development email log is the only exception.
- CVs, adverts and typed text are untrusted. Never give the model tools while it reads them. Never invent a fact.
- The site never submits an application.
- Every text in `web/src/i18n.tsx` in EN and AZ. The API returns error codes, not sentences.
- Tests use made-up people and never touch the network.
