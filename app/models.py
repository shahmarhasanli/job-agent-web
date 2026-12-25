"""Imports every table, so that migrations and the data download see all of them. Add new models here."""

from app.core.ratelimit import RateLimit
from app.features.auth.models import LoginCode, SignIn, User
from app.features.profile.models import JobSearch, ProfileFact, SavedAnswer

__all__ = ["JobSearch", "LoginCode", "ProfileFact", "RateLimit", "SavedAnswer", "SignIn", "User"]
