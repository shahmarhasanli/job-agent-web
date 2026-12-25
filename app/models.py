"""Imports every table, so that migrations and the data download see all of them. Add new models here."""

from app.core.files import FileDeletion
from app.core.llm import LlmUsage, SiteSetting
from app.core.queue import Task
from app.core.ratelimit import RateLimit
from app.features.applications.models import Application
from app.features.auth.models import LoginCode, SignIn, User
from app.features.guide.models import CvFile, Guide
from app.features.jobs.models import Feed, Job
from app.features.matching.models import UserJob
from app.features.profile.models import JobSearch, ProfileFact, SavedAnswer

__all__ = [
    "Application",
    "CvFile",
    "Feed",
    "FileDeletion",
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
