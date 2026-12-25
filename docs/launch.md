# Launch checklist

`[x]` is done and tested on a development computer. Everything else must be done before strangers use the site.

## Decisions and help from outside

- [ ] Product name and domain
- [ ] Who runs the site: legal name, address and contact email. They appear on the privacy and terms pages.
- [ ] Hosting price approved
- [ ] A lawyer reviewed the texts in `web/src/legal/`, in English and Azerbaijani. Then set `JOBWEB_LEGAL_REVIEWED_ON`.
      Without that date the site doesn't start in production. `for-the-lawyer.md` has what to review and to ask.
- [ ] Contracts about personal data with Simaizeer, Microsoft, Cloudflare and Twilio (same document)
- [ ] Where the site's ShahAgent workspace keeps its data. Today new workspaces share a database in the United Arab
      Emirates. A database in the EU for this workspace would be simpler to explain; then change the privacy page.
- [ ] Greenhouse and Ashby answered whether the site may use their public feeds
- [ ] How to keep out countries that OpenAI doesn't support (terms only, or also a block by country)

## Server

`docs/server.md` says how. The files are written, but have not run on a real server yet.

- [x] Azure accepts the template, checked without creating anything
- [ ] App and database created, every setting filled in, first version live
- [ ] Domain and `www` connected with certificates
- [ ] SendGrid: domain verified (SPF, DKIM, DMARC), a key that may only send mail, and a code arrives in Gmail and
      Outlook. The links in it aren't rewritten.
- [ ] SendGrid's plan allows enough emails a day for the visitors expected
- [ ] Cloudflare R2: private bucket with the EU jurisdiction, a key for only this bucket, and the four `JOBWEB_R2_*`
      settings. A CV is stored, downloaded and gone after its account is deleted.
- [ ] A visitor's real address reaches the limits, and an invented `X-Forwarded-For` header doesn't change it
- [ ] The log on the server has no visitors' addresses, CVs or emails
- [ ] The worker restarts after it is stopped on the server
- [ ] A monitor outside the server asks `/api/health` every few minutes and tells the owner. An alert email can't be
      sent when the server itself is down.
- [ ] ShahAgent workspace: model set, "Help improve the AI model" off, the five workflows saved, a key with a monthly
      token limit, and `uv run python -m scripts.workflows check` says ok for each
- [ ] The privacy page names the AI provider that the workspace really uses

## Built and tested

- [x] Limits: request size, requests a minute, sign-in codes, new accounts per address, AI per person and for the site
- [x] Uploaded files are read in a separate process with time and unpacking limits (the memory limit works on Linux only)
- [x] Security headers, and a policy that allows scripts only from the site itself
- [x] Every address except sign-in, health and site information needs a sign-in
- [x] Emails about errors, without personal data
- [x] Owner's page with counts and AI use only
- [x] Unused accounts get an email and are deleted after two years
- [x] Backup and restore test on the development database
- [x] No known security problem in the libraries that can reach the site (`uvx pip-audit`, `npm audit`). On 2026-12-25
      Pillow had one without a fix (CVE-2026-137940), in calculations with images. The site never opens an image.

## On the server, before opening

- [ ] The whole start on a real phone, in both languages, with the real AI
- [ ] `uv run python -m evals.check --tokens 400000` and `uv run python -m evals.applying --tokens 250000` pass
- [ ] Restore test against the real database service: restore it to a second server, point the site there for a moment,
      then delete the second one
- [ ] Break something on purpose and check that the alert arrives

# Backups

Azure keeps 14 days of backups of the real database by itself; `server.md` says how to restore one. The commands below
make a copy of a database this computer can reach, such as the one for development.

```powershell
uv run python -m scripts.backup make backups
uv run python -m scripts.backup check backups/jobweb-20270115-030000.dump
```

`make` writes the copy and the number of rows in each table. `check` restores it into a new temporary database, compares
the rows, checks that people's data is still kept apart, and removes that database. A copy contains people's data: keep
it encrypted, and delete it after 14 days.

After a real restore:

1. Run `uv run alembic upgrade head`. The server does this at its start.
2. Accounts deleted after the copy was made are back. Delete them again before the site opens.
3. Run `check` on a new copy.
