# Architecture

One application, one PostgreSQL database and one worker. It is meant for the first 1,000 people.

```
 Browser (React, EN/AZ)
    | HTTPS
 +--v----------------------- one server ------------------------+
 |  Site: pages + API  ---- adds work ---->  Worker             |
 |  answers fast            (queue in        reads CVs, writes, |
 |                          PostgreSQL)      scores, reads jobs |
 +--|------------------------|--------------------|-------------+
    v                        v                    v
 PostgreSQL             Cloudflare R2      ShahAgent -> AI model
 (people kept apart     (uploaded CVs)     Job boards (public feeds)
  by the database)                         SendGrid (codes, alerts)
```

## Rules

1. **The database is the only memory that matters.** A process can stop at any moment and no work is lost. What a
   process keeps in memory, such as the ranked job list, can be made again from the database.
2. **Slow work goes through the queue.** The exceptions are typed wishes, because the person waits for them, and pasted
   text, because it is never stored.
3. **Every outside service may fail.** Each has a time limit, and the site has a way to go on without it.
4. **PostgreSQL keeps people's data apart**, not only our code: row-level security, and a login that can't switch it off.
5. **One file talks to the AI.** `app/core/shahagent.py` knows ShahAgent. `app/core/llm.py` holds the limits, the
   counting and the outage pause, and stays the same with another provider.
6. **A feature uses only features below it.** `tests/test_borders.py` checks rules 5 and 6.

## Features, the lowest first

| Feature | What it owns | Uses |
|---|---|---|
| `auth` | accounts and sign-in | |
| `jobs` | job boards, jobs, places, visa sentences | |
| `profile` | facts about a person, their English version, saved answers | `auth` |
| `guide` | the first steps: CV, wishes, questions | `auth`, `jobs`, `profile` |
| `matching` | ranking, scores, and what a person has with a job | all above |
| `applications` | CV, letter, form questions, reminders | all above |
| `account` | data download, deletion, clean-up | all above |
| `admin` | the owner's counts | all above |

`app/core/` is below all of them and knows none. `app/main.py`, `app/worker.py` and `app/models.py` put them together.

When a lower feature has to tell a higher one something, the higher one adds itself to a list in the lower one. An
example is `on_change` in `profile/english.py`: applications correct their texts when a line's English version changes.

The table of applications is in `matching/models.py`, because the job list shows which jobs a person already applied for.

## Decisions

| Decision | Why | What it costs |
|---|---|---|
| One application instead of many services | One person can run it, and a change is one release | Site and worker share one server's memory |
| Queue in PostgreSQL, not a message broker | A task is saved together with the data it belongs to, and there is nothing more to run | Not made for thousands of tasks a second |
| Ranking in memory, not a search server | About 23,000 roles fit easily, and it is free | Each process keeps its own copy |
| AI as ShahAgent workflows, with the instructions in this code | The model can change without a release, and the site runs a pinned revision | An outage there stops the AI steps, which then finish by themselves later |
| The usage row's id is the run's key | An interrupted run is continued, and never paid for twice | A run can be continued for only about a day |
| Limits in tokens, reserved at the highest possible cost | Many requests at once can't pass the limit | A run without an answer may count for more than it cost |
| At most 8 database connections for each process | An old and a new version fit side by side during a release | At a peak, a request can be told that the site is busy |

## When to grow

| Sign | Next step |
|---|---|
| Memory over 80%, or slow pages while the worker is busy | A larger server |
| Tasks wait over 5 minutes every day | The worker on its own server; the code already allows it |
| Database busy over 60%, or connections run out | A larger database |
| Over 5,000 people, or downtime isn't acceptable | Two servers, and a database with a standby |
| Over 200,000 open jobs, or people want free text search | PostgreSQL's own search, before any search server |

The owner's page and the alert emails (`app/core/watch.py`) show the waiting times. Memory and database load are on the
hosting provider's pages. `scripts/load.py` tries many people at once on a developer's computer.
