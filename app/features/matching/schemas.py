from datetime import datetime

from pydantic import BaseModel


class JobCard(BaseModel):
    """What people see of a job. The advert itself stays on the employer's site."""

    id: int
    title: str
    company: str
    locations: list[str]
    workplace: str
    salary: str
    url: str
    relocation: str
    relocation_quote: str
    posted_at: datetime | None
    mark: str
    application: str  # nothing, "prepared", or what happened since they applied


class ScoredJob(JobCard):
    score: int
    can_apply: str
    summary: str
    strengths: list[str]
    gaps: list[str]
    concerns: list[str]
    closed: bool
    outdated: bool  # the profile or search has changed since


class Matches(BaseModel):
    jobs: list[ScoredJob]
    working: bool  # the best jobs are being judged now
    waiting: list[int]  # single jobs being judged
    left_today: int
    problem: str
    has_profile: bool
    first_time: bool


class MoreJobs(BaseModel):
    jobs: list[JobCard]
    total: int
