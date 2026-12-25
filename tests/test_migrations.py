from alembic import command
from alembic.config import Config

from app.core.config import ROOT


def test_migrations_match_the_models(owner_engine):
    config = Config()
    config.set_main_option("script_location", (ROOT / "migrations").as_posix())
    command.check(config)
