"""The site's own server on Azure. Values come from deploy/site.json; copy deploy/site.example.json to make it.

    uv run python -m scripts.server preview    show what would be created or changed. Changes nothing.
    uv run python -m scripts.server create     create or change it. Costs money.
    uv run python -m scripts.server domain     connect the domain, with free certificates
    uv run python -m scripts.server release    send the committed version and put it live
    uv run python -m scripts.server logs       show what the site writes, until you press Ctrl+C

`create` sets new database passwords each time. They are only in the settings on Azure.
"""

import io
import json
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from datetime import date
from pathlib import Path

import httpx

from app.core.config import ROOT

DEPLOY = ROOT / "deploy"
NAME = "jobweb"  # of the resource group and the deployment
SENT = ("app", "migrations", "scripts", "deploy/start.sh")
START_MINUTES = 15  # building and starting a version, at most


def run(*command: str, **options) -> subprocess.CompletedProcess:
    program = shutil.which(command[0]) or sys.exit(f"{command[0]} is not installed")
    done = subprocess.run([program, *command[1:]], cwd=ROOT, **options)
    if done.returncode:
        sys.exit(f"{command[0]} failed")
    return done


def read(*command: str) -> str:
    return run(*command, stdout=subprocess.PIPE, text=True, encoding="utf8").stdout.strip()


def site(file: Path = DEPLOY / "site.json") -> dict[str, str]:
    if not file.exists():
        sys.exit("Copy deploy/site.example.json to deploy/site.json and fill it in first.")
    values = json.loads(file.read_text(encoding="utf8"))
    if missing := json.loads((DEPLOY / "site.example.json").read_text(encoding="utf8")).keys() - values.keys():
        sys.exit(f"deploy/site.json needs {', '.join(sorted(missing))}")
    return values


def new_password() -> str:
    return "Pg1" + secrets.token_hex(32)  # Azure wants capitals, small letters and digits


def parameters(values: dict[str, str], password: str) -> dict:
    found = {
        "region": values["region"],
        "ownerEmail": values["owner_email"],
        "databasePassword": password,
        "budgetStart": f"{date.today():%Y-%m}-01",
    }
    return {
        "$schema": "https://schema.management.azure.com/schemas/2019-04-01/deploymentParameters.json#",
        "contentVersion": "1.0.0.0",
        "parameters": {name: {"value": value} for name, value in found.items()},
    }


def azure(action: str, values: dict[str, str], password: str, *more: str) -> None:
    with tempfile.TemporaryDirectory() as folder:  # not in the command, where other programs could see the password
        file = Path(folder) / "parameters.json"
        file.write_text(json.dumps(parameters(values, password)), encoding="utf8")
        command = ["az", "deployment", "sub", action, "--name", NAME, "--location", values["region"]]
        run(*command, "--template-file", str(DEPLOY / "azure.json"), "--parameters", f"@{file}", *more)


def output(name: str) -> str:
    query = f"properties.outputs.{name}.value"
    return read("az", "deployment", "sub", "show", "--name", NAME, "--query", query, "--output", "tsv")


def app(*command: str) -> list[str]:
    """An `az webapp` command about our app."""
    return ["az", "webapp", *command, "--resource-group", NAME, "--name", output("app")]


def settings(domain: str, database: str, owner_password: str, existing: set[str]) -> dict[str, str]:
    """What `create` writes: the values it knows, and the missing ones for the owner to fill in."""

    def url(role: str, password: str) -> str:
        return f"postgresql+psycopg://{role}:{password}@{database}/jobweb?sslmode=verify-full"

    lines = (DEPLOY / "settings.template").read_text(encoding="utf8").splitlines()
    template = dict(line.split("=", 1) for line in lines if "=" in line and not line.startswith("#"))
    template["JOBWEB_SECRET"] = secrets.token_hex(32)  # stays the same, or everyone would be signed out
    return {k: v for k, v in template.items() if k not in existing} | {
        "JOBWEB_ENVIRONMENT": "production",
        "JOBWEB_PUBLIC_URL": f"https://{domain}",
        "JOBWEB_DATABASE_URL": url("jobweb_app", new_password()),
        "JOBWEB_OWNER_DATABASE_URL": url("jobweb_owner", owner_password),
        "SCM_DO_BUILD_DURING_DEPLOYMENT": "true",  # install the libraries on the server
        "WEBSITES_CONTAINER_START_TIME_LIMIT": "900",  # seconds; a database update may take a while
    }


def create(values: dict[str, str]) -> None:
    password = new_password()
    azure("create", values, password, "--confirm-with-what-if", "--output", "none")
    names = set(json.loads(read(*app("config", "appsettings", "list"), "--query", "[].name", "--output", "json")))
    found = settings(values["domain"], output("database"), password, names)
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "settings.json"
        file.write_text(json.dumps(found), encoding="utf8")
        run(*app("config", "appsettings", "set"), "--settings", f"@{file}", "--output", "none")
    print(f"\nReady: {output('app')}. Now fill in its empty settings in the Azure portal (docs/server.md).")


def domain(values: dict[str, str]) -> None:
    query = "{host: defaultHostName, address: inboundIpAddress, code: customDomainVerificationId}"
    found = json.loads(read(*app("show"), "--query", query, "--output", "json"))
    main, www = values["domain"], f"www.{values['domain']}"
    print("Add these where you manage the domain. In Cloudflare, choose 'DNS only' for each.\n")
    for kind, name, value in (
        ("A", main, found["address"]),
        ("CNAME", www, found["host"]),
        ("TXT", f"asuid.{main}", found["code"]),
        ("TXT", f"asuid.{www}", found["code"]),
    ):
        print(f"  {kind:<6} {name:<40} {value}")
    if input("\nAre all four there? Type yes: ").strip().lower() != "yes":
        sys.exit("Nothing was changed.")
    group = ["--resource-group", NAME]
    for name in (main, www):
        run("az", "webapp", "config", "hostname", "add", *group, "--webapp-name", output("app"), "--hostname", name)
        made = app("config", "ssl", "create")
        thumbprint = read(*made, "--hostname", name, "--query", "thumbprint", "--output", "tsv")
        if not thumbprint:
            sys.exit(f"The certificate for {name} isn't ready yet. Run this again in ten minutes.")
        bind = app("config", "ssl", "bind")
        run(*bind, "--certificate-thumbprint", thumbprint, "--ssl-type", "SNI", "--output", "none")
        print(f"https://{name} works")


def release_files() -> dict[str, Path]:
    listed = read("git", "ls-files", *SENT).splitlines()
    pages = [p for p in (ROOT / "web" / "dist").rglob("*") if p.is_file()]
    return {name: ROOT / name for name in listed} | {p.relative_to(ROOT).as_posix(): p for p in pages}


def packed(files: dict[str, Path], made: dict[str, str]) -> bytes:
    """A zip file. Text always gets Linux line ends, whatever Git did to it on Windows."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zip_file:
        for name, path in files.items():
            data = path.read_bytes()
            zip_file.writestr(name, data if b"\0" in data else data.replace(b"\r\n", b"\n"))
        for name, text in made.items():
            zip_file.writestr(name, text)
    return out.getvalue()


def is_live(host: str, version: str) -> bool:
    try:
        response = httpx.get(f"https://{host}/api/health", timeout=20)
        return response.status_code == 200 and response.json().get("version") == version
    except (httpx.HTTPError, ValueError):
        return False


def release() -> None:
    if read("git", "status", "--porcelain"):
        sys.exit("Commit your changes first, so the live version is one you can find again.")
    version = read("git", "rev-parse", "--short", "HEAD")
    run("npm", "--prefix", "web", "run", "build")
    libraries = read("uv", "export", "--quiet", "--frozen", "--no-dev", "--format", "requirements-txt")
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "release.zip"
        file.write_bytes(packed(release_files(), {"requirements.txt": libraries, "version.txt": version}))
        run(*app("deploy"), "--type", "zip", "--clean", "true", "--src-path", str(file), "--output", "none")
    host, end = output("host"), time.monotonic() + START_MINUTES * 60
    while time.monotonic() < end:
        if is_live(host, version):
            print(f"Live: {version}")
            return
        time.sleep(10)
    sys.exit(f"{version} isn't live. See why with: uv run python -m scripts.server logs")


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["preview"]:
            azure("what-if", site(), new_password())
        case ["create"]:
            create(site())
        case ["domain"]:
            domain(site())
        case ["release"]:
            release()
        case ["logs"]:
            run(*app("log", "tail"))
        case _:
            sys.exit(__doc__)
