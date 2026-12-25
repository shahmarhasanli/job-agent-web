# The server

An App Service app and a managed PostgreSQL 17 on Azure, in a resource group of their own named `jobweb`. Nothing else
in the subscription is touched. No Docker. About $33 a month.

```
visitor -> App Service (HTTPS) -> the site: pages and API -> PostgreSQL (private network)
                                  the worker beside it   -> job boards, ShahAgent
                                  both                   -> SendGrid, Cloudflare R2
```

| File | What it does |
|---|---|
| `deploy/azure.json` | everything on Azure |
| `deploy/settings.template` | the site's settings; the real ones are only in the app's settings on Azure |
| `deploy/start.sh` | runs at every start: updates the database, then starts the worker and the site |
| `scripts/server.py` | the commands below |

Azure checked `azure.json` on 2026-12-25 without creating anything. No version has run on App Service yet.

## Create it

1. Copy `deploy/site.example.json` to `deploy/site.json` and fill it in. Git ignores this file.
2. `uv run python -m scripts.server preview` shows what would be made. It changes nothing.
3. `uv run python -m scripts.server create` shows it again, asks, and makes it. This starts the monthly cost.
4. In the Azure portal, open the app in the group `jobweb` > Settings > Environment variables, and fill in the empty
   ones. Never put keys anywhere else.
   - SendGrid: verify the site's domain (Settings > Sender Authentication), then make an API key that may only send
     mail. It goes into `JOBWEB_SMTP_PASSWORD`. `JOBWEB_SMTP_USER` stays the word `apikey`.
   - Cloudflare R2: a private bucket with the EU jurisdiction, and a key for only this bucket. All four or none.
   - ShahAgent: see "AI" in `README.md`.
5. `uv run python -m scripts.server release`
6. `uv run python -m scripts.server domain` shows four DNS records, waits until you added them, then connects the
   domain and its `www` with free certificates. Azure renews them.

Until step 6 the site only answers under `/api/health`: every page leads to the domain.

## Put a new version live

Commit, then `uv run python -m scripts.server release`. It builds the pages, sends the committed files, and waits until
the new version answers. To go back, undo the change with `git revert` and release again. The database keeps its new
structure, and the old version runs until the new one has started, so a migration must also work with the version
before it.

After a change in `deploy/azure.json` or `deploy/settings.template`, run `create` again. It keeps the settings you
filled in, gives the database new passwords and restarts the site.

## Look and repair

`uv run python -m scripts.server logs` shows what the site writes. Azure keeps it for 30 days. It has no access log.

- **The worker stops:** it starts again after 5 seconds. After 5 silent minutes `/api/health` fails, and after an hour
  of that Azure replaces the server.
- **A setting is wrong:** the site doesn't start, and the log names the setting without its value.
- **Restore:** in the portal, restore the database to a moment in the last 14 days. That makes a second server beside
  the first. Change the server's name in `JOBWEB_DATABASE_URL` and `JOBWEB_OWNER_DATABASE_URL`. The start updates its
  structure and sets the site's password. Then follow "After a real restore" in `launch.md`. A later `create` would
  point the site back to the first server, so change `azure.json` first.

The database is locked against deletion, because its backups would be deleted with it. Remove the lock
`keep-peoples-data` first if you really want that.

## Good to know

- The database owner's password is a setting of the app, because the start needs it. `start.sh` removes it before the
  site and the worker start. Someone who fully controls the app could still find it.
- `JOBWEB_SECRET` signs people in. Changing it signs everyone out.
- App Service adds the visitor's address to the end of `X-Forwarded-For`. `ratelimit.py` reads only that last one.
