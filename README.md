# Job agent for the web

A website where people add their CV, see the tech jobs that fit them and why, and get a CV and cover letter
for each one. Being built in phases; so far it has accounts, private data, the guided start (CV, check, search
and two questions), the matches (open jobs from about 200 tech companies, scored by AI) and the applications:
a CV, a letter and answers for one job, which people send themselves, and reminders afterwards.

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

Reading CVs needs a ShahAgent workspace with the workflows below, and its key in `JOBWEB_SHAHAGENT_KEY`. Without it
the pages offer forms instead. Scanned CVs can't be read, because workflows take text only.
To try every screen for free, start the API with `uv run python -m scripts.serve --made-up-ai`: every CV is then
read as the same made-up person.

The last uploaded CV file is kept, so people can download it or have it read again: in the ignored folder `.files` in
development, in a private Cloudflare R2 bucket on a server. The bucket needs the EU jurisdiction, and its key should
only reach this bucket. Without the `JOBWEB_R2_*` settings a server reads CVs but keeps no file.

## AI

Every AI answer comes from a workflow in the site's own ShahAgent workspace, through its public API. The workspace
decides which model runs, so the model can change without changing the site.

| Workflow | What it does | Longest answer (tokens) |
|---|---|---|
| `read-cv` | sorts a CV's own words into facts | 16,000 |
| `understand-wishes` | turns typed wishes into search settings | 3,000 |
| `score-job` | judges one job for one person | 4,000 |
| `write-application` | chooses and rewords lines for a CV, and writes a letter | 12,000 |
| `answer-questions` | answers a form from saved answers and facts | 8,000 |

`workflows/*.json` has each one as ShahAgent saves it. They are made from the instructions in the code:

1. Change the instructions in the code, then run `uv run python -m scripts.workflows write`.
2. Save the changed workflow in the workspace.
3. Run `uv run python -m scripts.workflows pin`. It writes the workspace's current revisions into
   `workflows/revisions.json`. The site only uses these, so an edit in the workspace changes nothing until then.

`uv run python -m scripts.workflows check` compares the workspace with the code at any time. It runs no AI. It can't see
a workflow's instructions, only its inputs and revision.

In the workspace, set the AI model, and keep "Help improve the AI model" off. The key needs the six workflows and no
permissions. Give it a limit of 300 requests a minute, and a monthly token limit as a second stop.

Limits are in tokens: a month for the site and for each person. Before a run, the most it could use is counted. A
second try, after an answer that doesn't fit, counts too. So does one after a moment without the AI provider.

`uv run python -m evals.check --tokens 400000` reads the made-up CVs in `evals/cvs.py` with the real AI and reports
mistakes, time and tokens. `uv run python -m evals.applying --tokens 250000` does the same for job scores, letters and
form answers, with `--save letters.txt` to read them. `uv run python -m evals.english --tokens 100000` does it for the
English versions of CV lines. All three cost money and stop before passing the number given. Run them for every new model.

## Jobs

`app/features/jobs/companies.csv` lists the companies: the source (`greenhouse`, `ashby` or `lever`), the name of the
board in its address, and the company's name. Changes take effect when the worker starts. A removed company's jobs
are closed.

In development the worker runs inside the API. On a server it runs beside it: `uv run python -m app.worker`.

## Applications

AI writes 3 a month for each person. After that, or without AI, people get their CV as it is and can change
it. Word and PDF files are made when someone downloads them and are never stored. The PDF font has
Latin, Cyrillic and Greek letters. For a text with others, such as Arabic, people are asked to use the Word file.

## Before strangers use it

`docs/launch.md` has the launch checklist, the server's setup, and how to make, test and restore a backup. After
`npm --prefix web run build` the API also serves the pages, so a server needs no second program for them.
`docs/server.md` says how to create the server on Azure and put a new version live.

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
| `JOBWEB_SHAHAGENT_KEY` | the key (`sa_...`) of the site's ShahAgent workspace, for AI |
| `JOBWEB_ADMIN_EMAIL` | the owner: hears about errors and when half and 80% of the month's AI tokens are used, and sees the owner's page under Account |
| `JOBWEB_OPERATOR_NAME`, `JOBWEB_OPERATOR_ADDRESS`, `JOBWEB_CONTACT_EMAIL` | who runs the site, for the privacy and terms pages |
| `JOBWEB_LEGAL_REVIEWED_ON` | the day a lawyer approved those pages, such as `2027-01-15`; without it they say "draft" |
| `JOBWEB_AI_MONTHLY_TOKENS`, `JOBWEB_AI_PERSON_MONTHLY_TOKENS` | optional: the most AI tokens a month, for the site (10,000,000) and per person (500,000) |
| `JOBWEB_SHAHAGENT_URL` | optional: another ShahAgent server than `https://core.simaizeer.org` |
| `JOBWEB_R2_ACCOUNT_ID`, `JOBWEB_R2_BUCKET`, `JOBWEB_R2_ACCESS_KEY_ID`, `JOBWEB_R2_SECRET_ACCESS_KEY` | optional, all or none: keeps uploaded CVs in Cloudflare R2 |
| `JOBWEB_GOOGLE_CLIENT_ID`, `JOBWEB_GOOGLE_CLIENT_SECRET` | optional: shows "Continue with Google" |
| `JOBWEB_RESTORE_DATABASE_URL` | optional: the server where `scripts.backup check` restores a copy |
| `JOBWEB_POSTGRES_BIN` | optional, development: PostgreSQL's `bin` folder |
