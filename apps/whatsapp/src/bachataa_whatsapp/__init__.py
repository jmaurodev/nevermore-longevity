"""Connects the Nevermore agent to WhatsApp and serves its control dashboard."""

import signal
import sys
from pathlib import Path
from types import FrameType


async def _set_password(data_dir: Path, name: str, password: str) -> None:
    from bachataa_whatsapp.audit import open_audit
    from bachataa_whatsapp.auth import open_accounts

    async with open_audit(data_dir) as audit, open_accounts(data_dir) as accounts:
        async with audit.action("command line", "password.set", name):
            await accounts.set_password(name, password)


async def _login_code(data_dir: Path, name: str) -> str:
    from bachataa_whatsapp.audit import open_audit
    from bachataa_whatsapp.auth import open_accounts
    from bachataa_whatsapp.second_factor import open_second_factor

    async def send(number: str, code: str) -> None:
        raise NotImplementedError

    async with (
        open_audit(data_dir) as audit,
        open_accounts(data_dir) as accounts,
        open_second_factor(data_dir, audit.key, send) as factor,
    ):
        user = await accounts.find(name)
        if user is None:
            sys.exit("There is no such user.")
        async with audit.action("command line", "login.code.show", user.name):
            code = await factor.code_for_terminal(user)
    if code is None:
        sys.exit("No login is waiting. Sign in on the page first, until it asks for the code.")
    return code


async def _verify_audit(data_dir: Path) -> None:
    from bachataa_whatsapp.audit import open_audit

    async with open_audit(data_dir) as audit:
        result = await audit.verify()
    if result.broken_at is not None:
        sys.exit(f"The audit trail was changed: entry {result.broken_at} does not fit.")
    print(f"The audit trail is intact: {result.entries} entries.\nLast hash: {result.head}")


def _run_command(data_dir: Path, arguments: list[str]) -> None:
    import asyncio
    from getpass import getpass

    from loguru import logger

    from bachataa_whatsapp.auth import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH

    logger.remove()
    match arguments:
        case ["set-password", name] if 0 < len(name.strip()) <= 100:
            password = getpass("Password: ")
            if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
                sys.exit(f"Use {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters.")
            if getpass("Again: ") != password:
                sys.exit("The passwords are not the same.")
            asyncio.run(_set_password(data_dir, name.strip(), password))
            print("Saved. Any open sessions of this user have ended.")
        case ["login-code", name]:
            print(f"Login code: {asyncio.run(_login_code(data_dir, name.strip()))}")
        case ["verify-audit"]:
            asyncio.run(_verify_audit(data_dir))
        case _:
            sys.exit("Usage: bachataa-whatsapp [set-password NAME | login-code NAME | verify-audit]")


def main() -> None:
    import uvicorn
    from bachataa_agent import AgentConfig
    from loguru import logger
    from pydantic import ValidationError
    from pydantic_settings import SettingsError

    from bachataa_whatsapp.config import WhatsAppConfig
    from bachataa_whatsapp.disputes import KlerosConfig
    from bachataa_whatsapp.google_login import GoogleConfig
    from bachataa_whatsapp.observability import LogConfig, logging_configured
    from bachataa_whatsapp.server import create_app

    try:
        config, agent_config, log_config = WhatsAppConfig(), AgentConfig(), LogConfig()
        google_config, kleros_config = GoogleConfig(), KlerosConfig()
    except (ValidationError, SettingsError) as error:
        sys.exit(f"Invalid configuration. Check .env.\n{error}")

    # The folder also holds the WhatsApp session: create it private, before the log file does.
    data_dir = config.bachataa_data_dir
    data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    if arguments := sys.argv[1:]:
        _run_command(data_dir, arguments)
        return

    class Server(uvicorn.Server):
        def handle_exit(self, sig: int, frame: FrameType | None) -> None:
            # The server waits for open connections, and dashboards keep theirs open.
            app.state.changes.close()
            super().handle_exit(sig, frame)

    with logging_configured(log_config, log_file=data_dir / "bachataa.log"):
        app = create_app(
            config, agent_config, google_config, kleros_config, dashboard_dir=Path("frontend/dist")
        )
        logger.info("Dashboard: {}", config.dashboard_url)
        # Loopback only: it controls a private account, and HTTPS is optional.
        server = Server(
            uvicorn.Config(
                app,
                host="127.0.0.1",
                port=config.bachataa_port,
                ssl_certfile=config.bachataa_tls_cert,
                ssl_keyfile=config.bachataa_tls_key,
                log_config=None,
                access_log=False,
            )
        )
        # After shutting down, uvicorn raises SIGTERM again. By default that would end the
        # process at once, without the last log lines.
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        try:
            server.run()
        except KeyboardInterrupt:
            pass
        if not server.started:
            sys.exit(3)
