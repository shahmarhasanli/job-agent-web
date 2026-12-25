"""Imports every table, so that migrations and the data download see all of them. Add new models here."""

from app.core.llm import LlmUsage, SiteSetting
from app.core.ratelimit import RateLimit
from app.features.auth.models import LoginCode, SignIn, User
from app.features.guide.models import Guide
from app.features.jobs.models import Feed, Job
from app.features.matching.models import Task, UserJob
from app.features.profile.models import JobSearch, ProfileFact, SavedAnswer

__all__ = [
    "Feed",
    "Guide",
    "Job",
    "JobSearch",
    "LlmUsage",
    "LoginCode",
    "ProfileFact",
    "RateLimit",
    "SavedAnswer",
    "SignIn",
    "SiteSetting",
    "Task",
    "User",
    "UserJob",
]
