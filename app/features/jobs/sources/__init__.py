"""Public job feeds. Each one has `fetch(board, name)`."""

from app.features.jobs.sources import ashby, greenhouse, lever
from app.features.jobs.sources.base import FetchedJob, Problem, SourceError

FETCHERS = {"greenhouse": greenhouse.fetch, "ashby": ashby.fetch, "lever": lever.fetch}


def fetch(source: str, board: str, name: str) -> list[FetchedJob]:
    try:
        return FETCHERS[source](board, name)
    except (KeyError, TypeError, AttributeError, ValueError) as e:  # the feed's format changed
        raise SourceError(Problem.INVALID) from e
