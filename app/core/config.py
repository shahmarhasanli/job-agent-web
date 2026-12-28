"""Settings, from JOBWEB_* environment variables."""

from datetime import date
from functools import cache
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent.parent
DEV_SECRET = "development-only-secret-not-for-production"


class Settings(BaseSettings):
    # hide_input_in_errors: a wrong setting must not print the secrets beside it.
    model_config = SettingsConfigDict(env_prefix="JOBWEB_", env_ignore_empty=True, hide_input_in_errors=True)

    environment: Literal["development", "production"] = "development"
    secret: SecretStr = SecretStr(DEV_SECRET)
    public_url: str = "http://localhost:5174"  # where people open the site
    database_url: SecretStr = SecretStr("postgresql+psycopg://jobweb_app:jobweb_app@127.0.0.1:5434/jobweb")
    # Only for migrations. The running app never needs it in production.
    owner_database_url: SecretStr = SecretStr("postgresql+psycopg://jobweb_owner:jobweb_owner@127.0.0.1:5434/jobweb")
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: SecretStr = SecretStr("")
    email_from: str = ""
    # Uploaded CVs, in a private Cloudflare R2 bucket with the EU jurisdiction. Without these, production keeps no files.
    r2_account_id: str = ""
    r2_bucket: str = ""
    r2_access_key_id: str = ""
    r2_secret_access_key: SecretStr = SecretStr("")
    # AI answers come from workflows in the site's own ShahAgent workspace. The key says which workspace that is.
    shahagent_url: str = "https://core.simaizeer.org"
    shahagent_key: SecretStr = SecretStr("")
    ai_monthly_tokens: int = 10_000_000  # for the whole site; nothing can go over it
    ai_person_monthly_tokens: int = 500_000
    ai_parallel: int = Field(default=2, ge=1)  # runs at once in one process: what ShahAgent does for a workspace
    admin_email: str = ""  # hears about trouble and AI cost, and sees the admin page
    # Shown on the privacy and terms pages.
    operator_name: str = ""
    operator_address: str = ""
    contact_email: str = ""
    legal_reviewed_on: date | None = None  # the day a lawyer approved those pages; without it they say "draft"
    google_client_id: str = ""
    google_client_secret: SecretStr = SecretStr("")

    @property
    def production(self) -> bool:
        return self.environment == "production"

    @property
    def _r2_values(self) -> list[bool]:
        secret = self.r2_secret_access_key.get_secret_value()
        return [bool(v) for v in (self.r2_account_id, self.r2_bucket, self.r2_access_key_id, secret)]

    @property
    def r2(self) -> bool:
        return all(self._r2_values)

    @property
    def google(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret.get_secret_value())

    @model_validator(mode="after")
    def _safe_in_production(self) -> Self:
        if self.production:
            secret = self.secret.get_secret_value()
            missing = {
                "JOBWEB_SECRET (32 or more characters)": secret == DEV_SECRET or len(secret) < 32,
                "JOBWEB_PUBLIC_URL (https)": not self.public_url.startswith("https://"),
                "JOBWEB_SMTP_HOST": not self.smtp_host,
                "JOBWEB_EMAIL_FROM": not self.email_from,
                "JOBWEB_ADMIN_EMAIL": not self.admin_email,
                "JOBWEB_SHAHAGENT_KEY": not self.shahagent_key.get_secret_value(),
                "JOBWEB_SHAHAGENT_URL (https)": not self.shahagent_url.startswith("https://"),
                "JOBWEB_OPERATOR_NAME": not self.operator_name,
                "JOBWEB_OPERATOR_ADDRESS": not self.operator_address,
                "JOBWEB_CONTACT_EMAIL": not self.contact_email,
                "JOBWEB_LEGAL_REVIEWED_ON": self.legal_reviewed_on is None,
                "all JOBWEB_R2_* settings or none": any(self._r2_values) and not self.r2,
                "JOBWEB_DATABASE_URL": "database_url" not in self.model_fields_set,
            }
            if any(missing.values()):
                raise ValueError("Production needs " + ", ".join(k for k, v in missing.items() if v))
        return self


@cache
def get_settings() -> Settings:
    return Settings()
