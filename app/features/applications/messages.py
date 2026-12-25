"""Short messages the person can copy and send. In English, because employers read them."""

from datetime import datetime

from app.features.jobs.models import Job
from app.features.profile.models import FactKind, ProfileFact


def _first(facts: list[ProfileFact], kind: FactKind, label: str = "") -> str:
    return next((f.text for f in facts if f.kind == kind and (not label or f.label == label)), "")


def visa_question(job: Job, facts: list[ProfileFact]) -> str:
    headline = _first(facts, FactKind.HEADLINE) or _first(facts, FactKind.ROLE)
    home = _first(facts, FactKind.CONTACT, "location")
    place = f" in {job.location}" if job.location and job.workplace != "remote" and ";" not in job.location else ""
    lines = [f"Hi, I'm interested in the {job.title} role at {job.company}{place}."]
    if headline and home:
        article = "an" if headline[0].lower() in "aeiou" else "a"
        lines.append(f"I'm {article} {headline} based in {home}.")
    elif home:
        lines.append(f"I'm based in {home}.")
    if job.workplace == "remote":
        lines.append(
            "Can this role be done remotely from there, or do you offer visa sponsorship and relocation support?"
        )
    else:
        lines.append("Do you offer visa sponsorship and relocation support for this role?")
    return " ".join([*lines, "I'm happy to share my CV."])


def follow_up(job: Job, facts: list[ProfileFact], applied_at: datetime) -> str:
    name = _first(facts, FactKind.CONTACT, "name")
    return (
        f"Hello,\n\nI applied for the {job.title} role at {job.company} on {applied_at.day} {applied_at:%B} "
        "and am still very interested. Is there any news about my application? "
        "I'm happy to send anything else that would help.\n\nKind regards" + (f",\n{name}" if name else "")
    )
