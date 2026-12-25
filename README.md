# Job agent for the web

A website where people add their CV, see the tech jobs that fit them and why, and get a CV and cover letter
for each one. Being built in phases; so far it has accounts, private data, the guided start (CV, check, search
and two questions) and the matches: open jobs from about 200 tech companies, scored by Claude. Applications come next.

## Run it

Needs [uv](https://docs.astral.sh/uv/), Node 20.19 or newer, and PostgreSQL 16 or newer installed (its programs
only; the project runs its own private server on port 5434).

```powershell
uv sync --all-groups
npm --prefix web install
uv run python -m scripts.serve
npm --prefix web run dev
```

Open http://localhost:5174. The sign-in code appears in the API's window. The first start reads every company's
jobs, which takes some minutes; the pages work meanwhile.

Reading CVs needs Claude: `ant auth login   # or set ANTHROPIC_API_KEY, ant CLI:
https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart`. Without it the pages offer forms instead.
To try every screen for free, start the API with `uv run python -m scripts.serve --made-up-ai`: every CV is then
read as the same made-up person.

## Check the quality of CV reading

`uv run python -m evals.check --spend 4` reads the made-up CVs in `evals/cvs.py` with the real Claude and reports
mistakes, time and cost. It costs money and stops before passing the amount given.

## Jobs

`app/features/jobs/companies.csv` lists the companies: the source (`greenhouse`, `ashby` or `lever`), the name of the
board in its address, and the company's name. Changes take effect when the worker starts. A removed company's jobs
are closed.

In development the worker runs inside the API. On a server it runs beside it: `uv run python -m app.worker`.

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
| `ANTHROPIC_API_KEY` | Claude, on a server |
| `JOBWEB_ADMIN_EMAIL` | hears when half and 80% of the month's AI money is used |
| `JOBWEB_AI_MONTHLY_USD`, `JOBWEB_AI_PERSON_MONTHLY_USD` | optional: the most AI may cost a month, for the site (100) and per person (3) |
| `JOBWEB_GOOGLE_CLIENT_ID`, `JOBWEB_GOOGLE_CLIENT_SECRET` | optional: shows "Continue with Google" |
| `JOBWEB_POSTGRES_BIN` | optional, development: PostgreSQL's `bin` folder |
