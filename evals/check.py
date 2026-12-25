"""Read the made-up CVs with the real AI and report quality, time and use. This costs money.

uv run python -m evals.check --tokens 400000     stops before the total could pass that many

It runs the workflows of the workspace that JOBWEB_SHAHAGENT_KEY belongs to, on the model set there.
"""

import argparse
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

from sqlalchemy import delete, func, select

from app import models  # noqa: F401
from app.core import db, llm
from app.core.config import get_settings
from app.core.llm import LlmUsage
from app.features.auth.models import User
from app.features.guide import cv_reader, wishes
from app.features.guide.extract import read_file, read_text
from app.features.guide.schemas import Search
from app.features.profile.models import FactKind
from evals.cvs import CASES, WISHES, Case

EMAIL = "cv-check@example.com"


def problems(case: Case, facts: list, unclear: list[dict], search: Search) -> list[str]:
    """What is wrong with one answer. Empty means it's right."""
    same = cv_reader._letters
    texts = [same(f.text) for f in facts]
    roles = [(same(f.text), same(f.organization), same(f.start), same(f.end)) for f in facts if f.kind == FactKind.ROLE]
    wrong, confirm = [], []
    for title, company, start, end, done in case.jobs:
        if case.id == "few-sentences" and (same(title), same(company), same(start), "present") in roles:
            confirm.append(same(title))  # right, but not in the person's words, so the site asks them to confirm it
        elif (same(title), same(company), same(start), same(end)) not in roles:
            wrong.append(f"job missing or changed: {title}, {company}, {start} – {end}")
        wrong += [f"missing: {d}" for d in done if same(d) not in texts]
    wrong += [f"missing: {t}" for t in case.finds if not any(same(t) in text for text in texts)]
    if len(roles) > len(case.jobs) + (not case.finds or case.id == "few-sentences"):
        wrong.append(f"{len(roles)} jobs instead of {len(case.jobs)}")
    everything = " ".join([*(f"{f.text} {f.organization} {f.label}" for f in facts), *(u["question"] for u in unclear)])
    everything += " ".join([*search.titles, *search.skills])
    wrong += [f"must not be there: {n}" for n in case.never if n.casefold() in everything.casefold()]
    wrong += [f"not in the CV: {f.text}" for f in facts if not f.in_cv and same(f.text) not in confirm]
    if case.asks and not unclear:
        wrong.append("asked nothing about an unclear CV")
    if not case.asks and len(unclear) > 1:
        wrong.append(f"asked {len(unclear)} questions about a clear CV")
    if not search.titles:
        wrong.append("suggested no job titles")
    return wrong


def read(case: Case):
    kind, content = case.make()
    return read_file(content) if kind == "file" else read_text(content)


def _cv(user_id, case: Case) -> tuple[str, list[str], float]:
    started = time.monotonic()
    try:
        wrong = problems(case, *cv_reader.read(user_id, read(case), "en"))
        if not case.is_cv:
            wrong = ["taken for a CV"]
    except cv_reader.NotACv:
        wrong = ["not taken for a CV"] if case.is_cv else []
    except llm.LlmError as e:
        wrong = [f"no answer: {e.problem}"]
    return case.id, wrong, time.monotonic() - started


def _wish(user_id, wish) -> tuple[str, list[str], float]:
    words, regions, workplaces, salary, kept = wish
    started = time.monotonic()
    try:
        got = wishes.understand(user_id, words, Search(titles=["Developer"]))
    except llm.LlmError as e:
        return words, [f"no answer: {e.problem}"], time.monotonic() - started
    wrong = []
    if set(got.regions) != regions:
        wrong.append(f"regions {got.regions}")
    if workplaces is not None and set(got.workplaces) != workplaces:
        wrong.append(f"workplaces {got.workplaces}")
    if salary not in got.salary.replace(",", "").replace(" ", "") or (got.salary and not salary):
        wrong.append(f"salary {got.salary!r}")
    if kept not in got.wishes.casefold():
        wrong.append(f"kept {got.wishes!r}")
    if got.titles != ["Developer"]:
        wrong.append(f"titles {got.titles}")
    return words, wrong, time.monotonic() - started


@contextmanager
def measured(tokens: int):
    """A made-up user who can use at most this many tokens. Prints the use at the end, and deletes the user."""
    db.check_role()
    with db.session() as s:
        s.execute(delete(User).where(User.email == EMAIL))
        before = llm.spent(s)
        user = User(email=EMAIL)
        s.add(user)
        s.flush()
        user_id = user.id
    settings = get_settings()
    settings.ai_person_monthly_tokens = tokens
    settings.ai_monthly_tokens = min(settings.ai_monthly_tokens, before + tokens)
    try:
        yield user_id
    finally:
        with db.session() as s:
            query = select(LlmUsage.purpose, func.count(), func.avg(LlmUsage.tokens), func.max(LlmUsage.tokens))
            for purpose, count, average, most in s.execute(
                query.where(LlmUsage.user_id == user_id).group_by(LlmUsage.purpose)
            ):
                print(f"{purpose}: {count} runs, {average:,.0f} tokens on average, {most:,} at most")
            print(f"Total: {llm.spent(s, user_id):,} tokens")
            s.execute(delete(User).where(User.id == user_id))  # the usage rows stay


def report(results: list[tuple[str, list[str], float]]) -> None:
    for name, wrong, seconds in results:
        print(f"{'ok   ' if not wrong else 'WRONG'} {seconds:5.1f} s  {name}")
        for line in wrong:
            print(f"               {line}")
    print(f"\n{sum(not w for _, w, _ in results)} of {len(results)} right")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tokens", type=int, required=True, help="AI tokens that this check may use at most")
    parser.add_argument("--only", nargs="*", help="ids of CVs")
    args = parser.parse_args()
    cases = [c for c in CASES if not c.scan and (not args.only or c.id in args.only)]
    with measured(args.tokens) as user_id, ThreadPoolExecutor(4) as pool:
        jobs = [pool.submit(_cv, user_id, c) for c in cases]
        jobs += [pool.submit(_wish, user_id, w) for w in ([] if args.only else WISHES)]
        report([j.result() for j in jobs])


if __name__ == "__main__":
    main()
