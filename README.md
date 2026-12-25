# Job agent for the web

A website where people add their CV, see the tech jobs that fit them and why, and get a CV and cover letter
for each one. Being built in phases; so far it has accounts, private data and the page shell.

## Run it

Needs [uv](https://docs.astral.sh/uv/), Node 20.19 or newer, and PostgreSQL 16 or newer installed (its programs
only; the project runs its own private server on port 5434).

```powershell
uv sync --all-groups
npm --prefix web install
uv run python -m scripts.serve
npm --prefix web run dev
```

Open http://localhost:5174. The sign-in code appears in the API's window.

## Settings

Environment variables. Development needs none; production refuses to start without the first group.

| Variable | Meaning |
|---|---|
| `JOBWEB_ENVIRONMENT` | `production` turns on https-only cookies and these checks |
| `JOBWEB_SECRET` | 32 or more random characters |
| `JOBWEB_PUBLIC_URL` | where people open the site, with https |
| `JOBWEB_DATABASE_URL` | PostgreSQL as the restricted `jobweb_app` role |
| `JOBWEB_SMTP_HOST`, `JOBWEB_SMTP_PORT`, `JOBWEB_SMTP_USER`, `JOBWEB_SMTP_PASSWORD`, `JOBWEB_EMAIL_FROM` | sending the codes |
| `JOBWEB_OWNER_DATABASE_URL` | the database owner, only for `uv run alembic upgrade head` |
| `JOBWEB_GOOGLE_CLIENT_ID`, `JOBWEB_GOOGLE_CLIENT_SECRET` | optional: shows "Continue with Google" |
| `JOBWEB_POSTGRES_BIN` | optional, development: PostgreSQL's `bin` folder |
