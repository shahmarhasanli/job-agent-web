# job-agent-web

Public job search website: people sign in, add a CV and see tech jobs that fit them. Not part of ShahAgent.
FastAPI + SQLAlchemy (sync) + PostgreSQL, and React 19 + TypeScript in `web/`. The personal, single-user version
is `../job-agent/`; working code is copied from there, never imported.

## Commands

```powershell
uv sync --all-groups ; npm --prefix web install
uv run python -m scripts.database start     # local PostgreSQL on port 5434. No Docker.
uv run python -m scripts.serve              # API on 8010 with the worker; starts the database and migrates
npm --prefix web run dev                    # pages on 5174
uv run python -m scripts.serve --made-up-ai # API with a made-up AI; every CV is the same made-up person
uv run python -m evals.check --tokens 400000   # the real AI on made-up CVs. Costs money: ask first.
uv run python -m evals.applying --tokens 250000   # the same for scores, letters and form answers. Ask first.
uv run python -m evals.english --tokens 100000   # the same for the English versions of CV lines. Ask first.
uv run python -m scripts.workflows write    # after changing AI instructions. Then: check, pin (see README)
uv run python -m scripts.load                # 50 made-up people at once, for free: speed and database connections
uv run python -m scripts.backup make backups    # then: check <file>, which restores it into a temporary database
uv run ruff check . ; uv run ruff format .
uv run pytest                               # needs the local database; JOBWEB_TEST_DATABASE=2 to 8 for runs side by side
npm --prefix web run build ; npm --prefix web test
uv run alembic revision --autogenerate -m "what changed"   # after a models change; review it
```

In development, sign-in codes appear in the API's log instead of an email.

## Layout

- `app/core/`: `ownership.py` (keeps people's data apart), `db.py`, `ratelimit.py`, `mail.py`, `config.py`,
  `llm.py` (every AI answer comes through it: the token limits, second tries and outages), `shahagent.py` (talks to
  ShahAgent; only `llm.py` uses it),
  `gate.py` (lets only `JOBWEB_AI_PARALLEL` runs through at once, urgent ones first),
  `workflows.py` (what a workflow is), `queue.py` (slow work for the worker; a feature
  registers a handler for its kind), `files.py` (uploaded files in Cloudflare R2; the folder `.files` in development).
  `alerts.py` (errors by email, without personal data), `pages.py` (serves `web/dist`), `worker_life.py`,
  `watch.py` (looks every minute for work that waits too long and an AI that fails often).
- `app/features/<name>/`: one folder per feature. Each uses only those below it: `docs/architecture.md` has the order,
  and `tests/test_borders.py` checks it. `app/models.py` lists every table; add new models there.
- `app/features/guide/`: `extract.py` + `parse_file.py` (file to text, in its own process), `cv_reader.py` (text to
  facts, each looked up in the CV), `wishes.py` (typed wishes to settings), `cv_file.py` (the stored CV),
  `service.py` (which step comes next).
- `app/features/profile/`: the facts and saved answers. `english.py` makes the English version of each line in the worker;
  the person confirms it with their own words. Applications use `in_english()` copies of the facts, and nothing can be
  downloaded while an English line is unconfirmed.
- `app/features/jobs/`: jobs shared by everyone. `companies.csv` is the approved list, `sources/` has one file per
  public feed, `service.py` stores what they return and closes jobs that disappear, `places.py` and `relocation.py` read
  locations and visa sentences.
- `app/features/matching/`: `ranking.py` sorts jobs for free, `scoring.py` has the AI judge the best ones,
  `service.py` holds the daily limits, `models.py` also has the table of applications.
- `app/features/applications/`: `tailor.py` (CV and letter from confirmed facts), `verify.py` (finds claims the facts
  don't support; English only), `questions.py` (the form's questions), `render.py` (Word, and PDF with ReportLab and
  the font in `fonts/`, made by `scripts/pdf_font.py`),
  `messages.py` (visa question, follow-up), `service.py` (steps, limits, reminders).
- `app/features/admin/`: counts and AI use for the owner. `site_steps()` in migration 0005 counts across people.
- `app/features/account/retention.py`: deletes expired codes and unused accounts.
- `app/worker.py`: fetches hourly, scores and writes applications. `scripts/serve.py` runs it inside the API in development.
- `evals/`: made-up CVs, people and adverts with what a right answer has. `tests/test_cvs.py` and
  `tests/test_applying.py` and `tests/test_translating.py` run them without AI.
- `workflows/`: the six AI workflows as ShahAgent saves them, made from the code, and the pinned `revisions.json`.
- `migrations/security.py`: `owned()` or `shared()` must be called for every new table.
- `docs/server.md`: Azure, new versions, backups. This repository is public: the owner's own notes, `docs/launch.md`
  (launch checklist) and `docs/for-the-lawyer.md` (who gets which data; keep it equal to the privacy page), are only on
  the owner's computer. Git ignores them; never add them.
- `deploy/`: what is on Azure (`azure.json`), the settings, and `start.sh`, which runs at every start. `scripts/server.py`
  uses it. `preview` and `logs` change nothing; `create` costs money, `domain` and `release` change the live site, so
  ask before each.
- `web/src/`: `texts/` (en, az), `i18n.tsx`, `api.ts` (calls), `parts.tsx` (shared parts), `guide/`, `matches/`,
  `applications/`, `legal/` (privacy, terms, AI), `pages/`.

## Rules

- A table with personal data mixes in `Owned`, calls `owned()` in its migration and gets an example row in
  `tests/test_ownership.py`. Read it only through `db.owned_session(user.id)`.
- The app connects as `jobweb_app`, never as the database owner. It refuses to start otherwise.
- Never log or return a CV, an email address or a code. The development email log is the only exception.
- CVs, adverts and typed text are untrusted. Never give the model tools while it reads them. Never invent a fact.
- Log or email an unexpected error only through `alerts.failed`, which leaves out its message.
- The owner's page shows counts and AI use only, never one person. Never share scores with employers.
- `web/src/legal/` must match what the code does. A new kind of data, service or storage time changes it in both
  languages, and needs a new legal review.
- The site never submits an application.
- A claim that `verify.py` finds must be confirmed by the person or removed before a download. Personal and legal
  questions on a form are never sent to the AI, answered or stored.
- Generated files are never stored. Name, email and phone are never sent to the AI after the CV is read.
- AI instructions live in the code, as a `Workflow` beside the feature that uses it. A workflow has no tools and names
  no model: the ShahAgent workspace decides. After a change: `scripts.workflows write`, save it in the workspace, then
  `pin`.
- Every screen that uses AI must also work without it. Call `llm.ask` with no database session open.
- Never open a database session inside another: with 8 connections, they could wait for each other. A test checks it.
- Slow AI work is a queue task, except typed wishes and pasted text. A task can start over at any point (a restart, an
  outage), so it returns `llm`'s problem unchanged, and asks `queue.wanted(s)` before it replaces something the person
  can change. The same question in the same task gets the run it had, and is paid for once.
- An uploaded CV is stored only through `cv_file.py`, one for each person, under a random name. Pasted text is never
  stored. Downloads go through the API after an ownership check, never through a public or signed link.
- A stored file is deleted by deleting its row: a trigger puts it into `file_deletions`, and `files.delete_due` tries
  until it is gone. A new table that owns files needs the same trigger.
- Never show or return an advert's own text beyond the visa sentence: show our summary and link to the advert.
- Ask before changing which companies are in `companies.csv`. Public feeds only, and slow down when a source says so.
- Every text in `web/src/texts/` in EN and AZ. The API returns error codes, not sentences.
- Tests use made-up people and never touch the network.
