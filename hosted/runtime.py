"""Run the whole back end inside one container, for hosts that only start Streamlit.

The services are the same ones that Docker Compose runs: PostgreSQL, Redis, the shop, the
bank, the API and the worker. The database starts empty each time the container starts, so
the public demo resets itself. Every secret is new on every start.
"""

import asyncio
import contextlib
import os
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Coroutine
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, TypeVar

import httpx
from sqlalchemy.dialects.postgresql import insert

from core import prices
from core.config import Settings, get_settings
from core.db import Database
from core.models import Merchant

T = TypeVar("T")
ROOT = Path(__file__).parent.parent
HOME = Path(os.environ.get("PAYREKHA_HOSTED_DIR", "/tmp/payrekha-hosted"))  # noqa: S108
PG_PORT, REDIS_PORT, API_PORT, SHOP_PORT, BANK_PORT = 55432, 56379, 58000, 58002, 58003


def url(port: int) -> str:
    return f"http://127.0.0.1:{port}"


def postgres_tool(name: str) -> str:
    """Debian keeps initdb and pg_ctl outside PATH, in a folder for each version."""
    found = sorted(Path("/usr/lib/postgresql").glob(f"*/bin/{name}"))
    tool = str(found[-1]) if found else shutil.which(name)
    if not tool:
        raise RuntimeError(f"{name} is missing. Is postgresql listed in packages.txt?")
    return tool


def run(*command: str, **options: Any) -> None:
    done = subprocess.run(  # noqa: S603
        command, cwd=ROOT, capture_output=True, text=True, timeout=120, check=False, **options)
    if done.returncode:
        raise RuntimeError(f"{Path(command[0]).name} failed: {done.stderr[-1500:]}")


@dataclass
class Runtime:
    settings: Settings
    db: Database
    loop: asyncio.AbstractEventLoop
    processes: dict[str, subprocess.Popen[bytes]] = field(default_factory=dict)
    commands: dict[str, list[str]] = field(default_factory=dict)
    env: dict[str, str] = field(default_factory=dict)

    def wait_for(self, work: Coroutine[Any, Any, T], seconds: float = 120) -> T:
        """Run async code on the shared loop from any Streamlit thread."""
        return asyncio.run_coroutine_threadsafe(work, self.loop).result(seconds)

    def keep_alive(self) -> None:
        """Start a service again if it stopped. Jobs and payments are safe in the database."""
        for name, command in self.commands.items():
            process = self.processes.get(name)
            if process is None or process.poll() is not None:
                log = open(HOME / f"{name}.log", "ab")  # noqa: SIM115
                self.processes[name] = subprocess.Popen(  # noqa: S603
                    command, cwd=ROOT, env=self.env, stdout=log, stderr=log)
                (HOME / f"{name}.pid").write_text(str(self.processes[name].pid))


def stop_previous() -> None:
    """A code update restarts this module but not the processes it started before."""
    for file in HOME.glob("*.pid"):
        with contextlib.suppress(ProcessLookupError, ValueError, PermissionError):
            os.kill(int(file.read_text()), signal.SIGTERM)
    if (HOME / "pg" / "postmaster.pid").exists():
        subprocess.run([postgres_tool("pg_ctl"), "-D", str(HOME / "pg"), "-m", "immediate",  # noqa: S603
                        "-w", "stop"], capture_output=True, check=False)
    shutil.rmtree(HOME, ignore_errors=True)


def start_postgres() -> None:
    data = str(HOME / "pg")
    run(postgres_tool("initdb"), "-D", data, "-U", "postgres", "-A", "trust", "-E", "UTF8",
        "--locale", "C.UTF-8")
    options = (f"-p {PG_PORT} -k {HOME} -c listen_addresses=127.0.0.1 -c max_connections=100 "
               "-c shared_buffers=64MB")
    # The server keeps running, so its output must not go to a pipe that we wait for.
    with open(HOME / "pg.log", "wb") as log:
        subprocess.run([postgres_tool("pg_ctl"), "-D", data, "-w", "-o", options, "start"],  # noqa: S603
                       stdout=log, stderr=log, check=True, timeout=60)
    run(postgres_tool("psql"), "-h", "127.0.0.1", "-p", str(PG_PORT), "-U", "postgres",
        "-v", "ON_ERROR_STOP=1", "-f", str(ROOT / "scripts" / "init_db.sql"))


def wait_until_ready(address: str, seconds: float = 60) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            if httpx.get(address, timeout=2).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    raise RuntimeError(f"{address} did not start in time")


async def register_merchants(db: Database) -> None:
    async with httpx.AsyncClient() as client:
        rows = (await client.get(f"{url(SHOP_PORT)}/merchant-keys")).json()
        products = (await client.get(f"{url(SHOP_PORT)}/products")).json()
    async with db.sessions() as session, session.begin():
        await session.execute(insert(Merchant), rows)
        await prices.remember_list(session, products)


def start() -> Runtime:
    stop_previous()
    HOME.mkdir(parents=True, mode=0o700)
    start_postgres()
    app_url = f"postgresql+asyncpg://payrekha_app:payrekha_app@127.0.0.1:{PG_PORT}/payrekha"
    owner = f"postgresql+asyncpg://payrekha_owner:payrekha_owner@127.0.0.1:{PG_PORT}/payrekha"
    env = os.environ | {
        "PYTHONPATH": str(ROOT), "DATABASE_URL": app_url, "MIGRATION_DATABASE_URL": owner,
        "REDIS_URL": f"redis://127.0.0.1:{REDIS_PORT}/0", "SHOP_URL": url(SHOP_PORT),
        "BANK_URL": url(BANK_PORT), "BANK_DB_PATH": str(HOME / "bank.db"),
        "BANK_WEBHOOK_URL": f"{url(API_PORT)}/v1/webhooks/bank",
        "BANK_WEBHOOK_SECRET": secrets.token_hex(32), "SHOP_KEY_SEED": secrets.token_hex(32),
        # Every visitor reaches the API from this one address.
        "LOGIN_RATE_LIMIT_PER_MINUTE": "600", "DEMO_CONTROLS": "true",
    }
    run(sys.executable, "-m", "alembic", "upgrade", "head", env=env)

    def service(target: str, port: int) -> list[str]:
        return [sys.executable, "-m", "uvicorn", target, "--factory", "--host", "127.0.0.1",
                "--port", str(port), "--no-access-log"]

    commands = {
        "shop": service("apps.mock_shop.main:create_app", SHOP_PORT),
        "bank": service("apps.mock_bank.main:create_app", BANK_PORT),
        "api": service("apps.api.main:production_app", API_PORT),
        "worker": [sys.executable, "-m", "apps.worker.main"],
    }
    if redis := shutil.which("redis-server"):
        commands["redis"] = [redis, "--port", str(REDIS_PORT), "--bind", "127.0.0.1",
                             "--save", "", "--dir", str(HOME)]
    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, daemon=True, name="payrekha-loop").start()
    settings = replace(get_settings(), database_url=app_url, redis_url=env["REDIS_URL"],
                       risk_model_path=str(ROOT / "ml" / "artifacts" / "model.json"))
    runtime = Runtime(settings, Database(app_url, pool_size=5), loop, {}, commands, env)
    runtime.keep_alive()
    for port, path in ((SHOP_PORT, "/healthz"), (BANK_PORT, "/healthz"), (API_PORT, "/readyz")):
        wait_until_ready(url(port) + path)
    runtime.wait_for(register_merchants(runtime.db))
    return runtime
