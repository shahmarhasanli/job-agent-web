"""Is the site fast enough? Many made-up people use it at once, on this computer and for free.

    uv run python -m scripts.load [people]      50 without a number; takes about a minute

It uses a database of its own (jobweb_load) with 23,000 made-up jobs, and the made-up AI of scripts/serve.py. Halfway a
second site and worker start beside the first ones, as during a release. It fails when a page is too slow, a request
goes wrong or the database would run out of connections. A server is slower than this computer: run it there too.
"""

import asyncio
import hashlib
import os
import random
import statistics
import subprocess
import sys
import threading
import time
import uuid
from collections import defaultdict
from datetime import timedelta

import httpx
import psycopg
from sqlalchemy import insert

from scripts import database

NAME = "jobweb_load"
SERVER = f"127.0.0.1:{database.PORT}"
OWNER = f"postgresql://jobweb_owner:jobweb_owner@{SERVER}/{NAME}"
ENV = {
    "JOBWEB_ENVIRONMENT": "development",
    "JOBWEB_DATABASE_URL": f"postgresql+psycopg://jobweb_app:jobweb_app@{SERVER}/{NAME}",
    "JOBWEB_OWNER_DATABASE_URL": OWNER.replace("postgresql:", "postgresql+psycopg:"),
}
PORTS = (8021, 8022)
SECONDS = 40
SLOW, CONNECTIONS = 1.0, 35  # what 95% of the pages must stay under, and what the server's database takes
JOBS = 23_000
LEVELS = ("", "", "Senior ", "Staff ", "Junior ", "Lead ", "Principal ")
AREAS = "AI,Data,Backend,Frontend,Machine Learning,Platform,Cloud,Security,Mobile,Product,Sales,Support,Payments".split(
    ","
)
ROLES = "Engineer,Developer,Analyst,Manager,Scientist,Architect,Designer,Consultant,Specialist,Director".split(",")
TEAMS = ("", "", ", Growth", ", Core", ", Search", " (Risk)", " - Billing", ", Infrastructure", ", Tools")
CITIES = "Berlin,London,Baku,Paris,Madrid,New York,Singapore,Warsaw,Remote,Dubai,Toronto,Tokyo,Lisbon,Austin".split(",")
SKILLS = "Python,FastAPI,Kubernetes,SQL,React,C#,.NET,AWS,Azure,Kafka,Go,Java,Terraform,Spark,TypeScript".split(",")
WORDS = "we build tools that help teams work better and you will own services with other people every day".split()


# ---------- the site and the worker, each in a process of its own ----------


def site(port: int) -> None:
    import uvicorn

    from app import main
    from app.features.matching import ranking

    main.flood.limit = 10**9  # everyone here has the same address
    ranking.FRESH = 10  # the job list is loaded again far more often than on a server
    uvicorn.run(main.app, host="127.0.0.1", port=port, log_level="warning", access_log=False, timeout_keep_alive=250)


def work() -> None:
    from app import worker
    from scripts import serve

    serve.made_up_ai()
    worker.jobs.sync_companies = lambda: None
    worker._fetch = lambda: False  # no job board is asked
    for thread in worker.start(threading.Event()):
        thread.join()


# ---------- made-up jobs and people ----------


def fill(people: int) -> list[tuple[str, int]]:
    """Returns each person's sign-in and the job they prepare an application for."""
    from app.core import db
    from app.features.auth.models import SignIn, User
    from app.features.guide.models import Guide
    from app.features.jobs.models import Feed, Job
    from app.features.matching.models import UserJob
    from app.features.profile.models import JobSearch, ProfileFact

    pick = random.Random(1).choice
    with psycopg.connect(OWNER, autocommit=True) as c:
        c.execute("DROP SCHEMA public CASCADE")
        c.execute("CREATE SCHEMA public")
        c.execute("GRANT USAGE ON SCHEMA public TO jobweb_app")
    db.migrate()
    now = db.now()
    texts = [" ".join(pick(SKILLS) if n % 40 == 0 else pick(WORDS) for n in range(800)) for _ in range(200)]
    with db.session() as s:
        s.add(feed := Feed(source="lever", board="load", name="Load", tried_at=now))
        s.flush()
        same = {"feed_id": feed.id, "salary": "", "relocation": "unstated", "relocation_quote": "", "content_hash": ""}
        rows = [
            same
            | {
                "external_id": str(n),
                "url": f"https://example.com/{n}",
                "title": pick(LEVELS) + pick(AREAS) + " " + pick(ROLES) + pick(TEAMS),
                "company": f"Company {n % 200}",
                "location": pick(CITIES),
                "workplace": pick(("remote", "hybrid", "onsite", "")),
                "description": pick(texts),
                "posted_at": now - timedelta(days=n % 60),
            }
            for n in range(JOBS)
        ]
        ids = []
        for start in range(0, JOBS, 1000):
            ids += s.scalars(insert(Job).returning(Job.id), rows[start : start + 1000]).all()
    made = []
    for n in range(people):
        me, token, job = uuid.uuid4(), f"load-{n}", pick(ids)
        with db.session() as s:
            s.add(User(id=me, email=f"person{n}@example.com"))
            s.flush()
            hashed = hashlib.sha256(token.encode()).hexdigest()
            s.add(SignIn(token_hash=hashed, user_id=me, expires_at=now + timedelta(days=1)))
        with db.owned_session(me) as s:
            wanted = {
                "titles": [f"{pick(AREAS)} {pick(ROLES)}" for _ in range(3)],
                "skills": random.Random(n).sample(SKILLS, 6),
                "regions": ["home", "europe"],
                "workplaces": ["remote", "hybrid"],
            }
            s.add_all([Guide(unclear=[], suggestion={}, skipped=["questions"]), JobSearch(settings=wanted)])
            role = ProfileFact(kind="role", text="AI Engineer", organization="Nordlys AS", position=3, start="2021")
            s.add(role)
            s.flush()
            lines = [("contact", "name", f"Person {n}"), ("headline", "", "AI Engineer"), ("skills", "", "Python, C#")]
            bullets = ["Built a support assistant used by 40 teams", "Cut answer time from 9 to 2 seconds"]
            bullets += [f"Shipped service number {i}" for i in range(20)]
            facts = [ProfileFact(kind=k, label=label, text=t, position=i) for i, (k, label, t) in enumerate(lines)]
            facts += [
                ProfileFact(kind="bullet", text=t, position=9 + i, parent_id=role.id) for i, t in enumerate(bullets)
            ]
            for fact in [role, *facts]:
                fact.status, fact.english = "confirmed", {}
            s.add_all(facts)
            for seen in random.Random(n).sample(ids, 13):
                s.add(UserJob(job_id=seen, score=pick(range(30, 95)), summary="A made-up reason. " * 5, scored_at=now))
        made.append((token, job))
    return made


# ---------- using it ----------


async def visit(n: int, token: str, job: int, begin: float, times: dict, wrong: list[str]) -> None:
    """One person: opens a page, reads for 1 to 3 seconds, opens the next."""
    chance = random.Random(n)
    pages = {
        "jobs": [("GET", "/account"), ("GET", "/matches"), ("GET", "/matches/more?page=0")],
        "more jobs": [("GET", "/matches/more?page=1")],
        "save a job": [("PUT", f"/matches/{job}/mark")],
        "profile": [("GET", "/account"), ("GET", "/guide")],
        "applications": [("GET", "/account"), ("GET", "/applications")],
        "application": [("GET", f"/applications/{job}")],
    }
    async with httpx.AsyncClient(cookies={"jobweb_session": token}, timeout=30) as web:

        async def ask(method: str, path: str) -> None:
            late = time.monotonic() - begin > SECONDS * 0.6
            url = f"http://127.0.0.1:{PORTS[1] if late and n % 2 else PORTS[0]}/api{path}"
            try:
                answer = await web.request(method, url, json={"mark": "saved"} if method == "PUT" else None)
            except httpx.HTTPError as e:
                wrong.append(f"{method} {path.split('?')[0]}: {type(e).__name__}")
                return
            if answer.is_error:
                wrong.append(f"{method} {path.split('?')[0]}: {answer.status_code} {answer.text[:80]}")

        await asyncio.sleep(chance.uniform(0, 2))
        await asyncio.gather(ask("POST", "/matches/find"), ask("POST", f"/applications/{job}/prepare"))
        while time.monotonic() - begin < SECONDS:
            name = chance.choices(list(pages), (4, 3, 1, 1, 1, 2))[0]
            start = time.monotonic()
            await asyncio.gather(*(ask(*request) for request in pages[name]))
            times[name].append(time.monotonic() - start)
            await asyncio.sleep(chance.uniform(1, 3))


def start(*command: str) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-m", "scripts.load", *command], cwd=database.ROOT)


def ready(port: int) -> None:
    for _ in range(120):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/api/site", timeout=2).is_success:
                return
        except httpx.HTTPError:
            time.sleep(0.25)
    sys.exit(f"The site on port {port} didn't start")


async def use(made: list[tuple[str, int]], running: list[subprocess.Popen]) -> tuple[dict, list[str], int]:
    times, wrong, begin, most = defaultdict(list), [], time.monotonic(), 0
    visits = asyncio.gather(*(visit(n, *person, begin, times, wrong) for n, person in enumerate(made)))
    with psycopg.connect(OWNER, autocommit=True) as c:
        while not visits.done():
            count = (
                "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid()"
            )
            most = max(most, c.execute(count).fetchone()[0])
            c.execute("UPDATE feeds SET tried_at = now()")  # so every check finds new jobs
            if len(running) == 2 and time.monotonic() - begin > SECONDS * 0.4:
                running += [start("site", str(PORTS[1])), start("worker")]
            await asyncio.sleep(0.25)
    await visits
    return times, wrong, most


def most_of(took: list[float]) -> float:
    """95% took this long or less."""
    return sorted(took)[int(len(took) * 0.95)]


def main(people: int) -> None:
    database.start()
    with psycopg.connect(OWNER.replace(NAME, "postgres"), autocommit=True) as c:
        if not c.execute("SELECT 1 FROM pg_database WHERE datname = %s", [NAME]).fetchone():
            c.execute(f"CREATE DATABASE {NAME}")
    made = fill(people)
    running = [start("site", str(PORTS[0])), start("worker")]
    try:
        ready(PORTS[0])
        times, wrong, most = asyncio.run(use(made, running))
    finally:
        for process in running:
            process.kill()
    every = sorted(took for page in times.values() for took in page)
    print(f"{people} people, {len(every)} pages\n\n{'':14}{'half':>7}{'95%':>7}{'worst':>7}  seconds")
    for name, page in [*times.items(), ("all", every)]:
        print(f"{name:14}{statistics.median(page):7.2f}{most_of(page):7.2f}{max(page):7.2f}")
    print(f"\nDatabase connections: {most} at most, of {CONNECTIONS}\nFailed requests: {len(wrong)}")
    print(*sorted(set(wrong))[:10], sep="\n")
    if wrong or most > CONNECTIONS or most_of(every) > SLOW:
        sys.exit("Not good enough")


if __name__ == "__main__":
    os.environ.update(ENV)
    match sys.argv[1:]:
        case ["site", port]:
            site(int(port))
        case ["worker"]:
            work()
        case []:
            main(50)
        case [people] if people.isdigit():
            main(int(people))
        case _:
            sys.exit(__doc__)
