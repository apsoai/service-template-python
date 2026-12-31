"""Storage compatibility checks for a generated service (issue #22, features/22.feature)."""

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

ROOT = Path(__file__).resolve().parents[1]
CLI_REPOSITORY = "https://github.com/apsoai/cli.git"
# Branch release/storage. The npm release 2.2.1 does not validate the storage block.
# Replace this commit with the first npm release that does.
CLI_COMMIT = "f8a42f4c4c1ffdea951d5fcd759b170ea39fc323"
INSTALL_TIMEOUT_SECONDS = 300
GENERATE_TIMEOUT_SECONDS = 60
STARTUP_TIMEOUT_SECONDS = 30
SHUTDOWN_TIMEOUT_SECONDS = 10

NOT_COPIED_NAMES = {
    ".git",
    ".env",
    ".venv",
    "venv",
    "node_modules",
    "graphify-out",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
}
# These two files contain the R2 setting names that scenario 22.3 searches for.
NOT_COPIED_FILES = {
    ROOT / "tests" / "test_storage_compatibility.py",
    ROOT / "features" / "22.feature",
}
R2_SETTING_NAMES = (
    b"R2_ACCESS_KEY_ID",
    b"R2_SECRET_ACCESS_KEY",
    b"R2_ACCOUNT_ID",
    b"R2_BUCKET",
)
INVOICE_MODEL = Path("app/autogen/models/invoice.py")
PRIVATE_BUCKET = {"name": "invoices", "public": False}

# Token contract: section "Application tokens (#583)" of docs/storage-api-contract.md
# in apso-platform-server at commit f51a828c.
TOKEN_ALGORITHM = "ES256"
TOKEN_AUDIENCE = "apso-storage"
TOKEN_LIFETIME_SECONDS = 300


def _is_user_project() -> bool:
    try:
        schema = json.loads((ROOT / ".apsorc").read_bytes())
    except (OSError, ValueError):
        # The template .apsorc is always plain JSON, so an unreadable one is a user's.
        return True
    return bool(schema.get("entities"))


# `apso init` copies this file into each new project. A user project must not download the CLI.
template_only = pytest.mark.skipif(
    _is_user_project(), reason="The CLI compatibility checks run in the template only"
)


def _run(
    command: list[str], cwd: Path, env: dict[str, str], timeout: int
) -> subprocess.CompletedProcess[str]:
    """Run a command and return its exit status with stdout and stderr combined."""
    with tempfile.TemporaryFile() as log:
        try:
            process = subprocess.Popen(
                command,
                cwd=cwd,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        except OSError as error:
            pytest.fail(f"Cannot run {command}: {error}")
        try:
            status = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            status = None
        finally:
            if process.poll() is None:
                # npm starts child processes, so stop the full process group.
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
        log.seek(0)
        output = log.read().decode("utf-8", errors="replace")
    if status is None:
        pytest.fail(f"{command} did not finish in {timeout} seconds:\n{output}")
    return subprocess.CompletedProcess(command, status, output)


def _run_checked(command: list[str], cwd: Path, env: dict[str, str], timeout: int) -> str:
    result = _run(command, cwd, env, timeout)
    if result.returncode != 0:
        pytest.fail(f"{command} exited with status {result.returncode}:\n{result.stdout}")
    return result.stdout


def _install_env() -> dict[str, str]:
    # A git hook exports GIT_DIR, which would redirect the clone into this repository.
    # NODE_ENV=production would omit the build tools.
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("GIT_") and key != "NODE_ENV"
    }
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


@pytest.fixture(scope="module")
def cli() -> Iterator[list[str]]:
    """Build the pinned CLI and return the command that runs it."""
    env = _install_env()
    with tempfile.TemporaryDirectory(prefix="apso-cli-", ignore_cleanup_errors=True) as name:
        directory = Path(name)
        for command in (
            ["git", "init", "--quiet"],
            ["git", "fetch", "--quiet", "--depth", "1", CLI_REPOSITORY, CLI_COMMIT],
            ["git", "checkout", "--quiet", "FETCH_HEAD"],
            ["npm", "ci", "--no-audit", "--no-fund"],
            ["npm", "run", "build"],
        ):
            _run_checked(command, directory, env, INSTALL_TIMEOUT_SECONDS)
        # A Node version manager can need the real HOME, so find the real executable once.
        node = _run_checked(
            ["node", "-p", "process.execPath"], directory, env, GENERATE_TIMEOUT_SECONDS
        ).strip()
        yield [node, str(directory / "bin" / "run")]


@pytest.fixture
def home(tmp_path: Path) -> Path:
    directory = tmp_path / "home"
    directory.mkdir()
    return directory


def _ignored(directory: str, names: list[str]) -> set[str]:
    return {
        name
        for name in names
        if name in NOT_COPIED_NAMES or Path(directory, name) in NOT_COPIED_FILES
    }


def _read_schema(project: Path) -> dict[str, Any]:
    schema = json.loads((project / ".apsorc").read_bytes())
    assert isinstance(schema, dict)
    return schema


def _write_schema(project: Path, schema: dict[str, Any]) -> None:
    (project / ".apsorc").write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")


def _create_project(tmp_path: Path, bucket: dict[str, Any] | None = None) -> Path:
    """Copy the template, add the global entity Invoice and, if given, one storage bucket."""
    project = tmp_path / "project"
    shutil.copytree(ROOT, project, ignore=_ignored)
    schema = _read_schema(project)
    schema["entities"].append({"name": "Invoice", "fields": [{"name": "title", "type": "text"}]})
    if bucket is not None:
        schema["storage"] = {"buckets": [bucket]}
    _write_schema(project, schema)
    return project


def _generate(cli: list[str], project: Path, home: Path) -> subprocess.CompletedProcess[str]:
    env = {"PATH": os.environ["PATH"], "HOME": str(home), "DO_NOT_TRACK": "1"}
    return _run([*cli, "generate"], project, env, GENERATE_TIMEOUT_SECONDS)


def _file_bytes(project: Path) -> dict[str, bytes]:
    return {
        path.relative_to(project).as_posix(): path.read_bytes()
        for path in project.rglob("*")
        if path.is_file()
    }


def _free_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port: int = listener.getsockname()[1]
        return port


def _wait_until_ready(
    client: httpx.Client, process: subprocess.Popen[bytes], log_path: Path
) -> None:
    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if process.poll() is not None:
            pytest.fail(
                f"The service exited with status {process.returncode}:\n"
                + log_path.read_text(encoding="utf-8", errors="replace")
            )
        try:
            client.get("/health")
            return
        except httpx.TransportError:
            time.sleep(0.1)
    pytest.fail(
        f"The service did not reply in {STARTUP_TIMEOUT_SECONDS} seconds:\n"
        + log_path.read_text(encoding="utf-8", errors="replace")
    )


@contextmanager
def _running_service(project: Path, home: Path) -> Iterator[httpx.Client]:
    port = _free_port()
    env = {"PATH": os.environ["PATH"], "HOME": str(home), "PYTHONDONTWRITEBYTECODE": "1"}
    command = [sys.executable, "-m", "uvicorn", "app.main:app"]
    command += ["--host", "127.0.0.1", "--port", str(port)]
    log_path = home / "service.log"
    with log_path.open("wb") as log:
        process = subprocess.Popen(
            command,
            cwd=project,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=5
            ) as client:
                _wait_until_ready(client, process, log_path)
                yield client
        finally:
            process.terminate()
            try:
                process.wait(timeout=SHUTDOWN_TIMEOUT_SECONDS)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def _assert_service_starts(project: Path, home: Path) -> None:
    with _running_service(project, home) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok"}

        openapi = client.get("/openapi.json")
        assert openapi.status_code == 200
        # Only the generated project has this path. The installed template does not.
        assert "/api/invoices" in openapi.json()["paths"]


@template_only
def test_22_1_starts_a_service_with_a_storage_bucket(
    cli: list[str], tmp_path: Path, home: Path
) -> None:
    project = _create_project(tmp_path, bucket=PRIVATE_BUCKET)

    result = _generate(cli, project, home)

    assert result.returncode == 0, result.stdout
    _assert_service_starts(project, home)


@template_only
def test_22_2_starts_a_service_without_storage(cli: list[str], tmp_path: Path, home: Path) -> None:
    project = _create_project(tmp_path)

    result = _generate(cli, project, home)

    assert result.returncode == 0, result.stdout
    assert "storage" not in _read_schema(project)
    _assert_service_starts(project, home)


@template_only
def test_22_3_generates_no_r2_setting_name(cli: list[str], tmp_path: Path, home: Path) -> None:
    project = _create_project(tmp_path, bucket=PRIVATE_BUCKET)

    result = _generate(cli, project, home)

    assert result.returncode == 0, result.stdout
    assert (project / INVOICE_MODEL).is_file()
    matches = [
        (path, name.decode())
        for path, content in _file_bytes(project).items()
        for name in R2_SETTING_NAMES
        if name in content
    ]
    assert matches == []


@template_only
def test_22_4_keeps_storage_after_a_second_generation(
    cli: list[str], tmp_path: Path, home: Path
) -> None:
    project = _create_project(tmp_path, bucket=PRIVATE_BUCKET)
    first = _generate(cli, project, home)
    assert first.returncode == 0, first.stdout
    assert b"note:" not in (project / INVOICE_MODEL).read_bytes()

    schema = _read_schema(project)
    schema["entities"][0]["fields"].append({"name": "note", "type": "text"})
    _write_schema(project, schema)
    recorded = (project / ".apsorc").read_bytes()

    second = _generate(cli, project, home)

    assert second.returncode == 0, second.stdout
    assert b"note: Mapped[str]" in (project / INVOICE_MODEL).read_bytes()
    assert (project / ".apsorc").read_bytes() == recorded
    assert _read_schema(project)["storage"] == {"buckets": [{"name": "invoices", "public": False}]}


@template_only
def test_22_5_rejects_a_provider_credential_in_storage(
    cli: list[str], tmp_path: Path, home: Path
) -> None:
    secret = "provider-secret-fixture"
    project = _create_project(tmp_path, bucket={**PRIVATE_BUCKET, "credentials": {"token": secret}})
    recorded = _file_bytes(project)

    result = _generate(cli, project, home)

    assert result.returncode == 1, result.stdout
    assert "storage.buckets[0] has an unknown field" in result.stdout
    assert secret not in result.stdout
    assert _file_bytes(project) == recorded


def _claims(expires_at: int) -> dict[str, Any]:
    return {
        "iss": "apso:service:10:staging",
        "aud": TOKEN_AUDIENCE,
        "serviceId": "10",
        "environmentId": "staging",
        "sub": "u1",
        "tenantId": "tenant-a",
        "exp": expires_at,
    }


def _verify(token: str, public_key: ec.EllipticCurvePublicKey) -> dict[str, Any]:
    return jwt.decode(
        token,
        public_key,
        algorithms=[TOKEN_ALGORITHM],
        issuer="apso:service:10:staging",
        audience=TOKEN_AUDIENCE,
        leeway=0,
        options={"require": ["exp", "sub"]},
    )


def test_22_6_signs_a_token_with_the_contract_fields() -> None:
    private_key = ec.generate_private_key(ec.SECP256R1())
    signed_at = int(time.time())
    token = jwt.encode(
        _claims(signed_at + TOKEN_LIFETIME_SECONDS), private_key, algorithm=TOKEN_ALGORITHM
    )

    claims = _verify(token, private_key.public_key())

    assert jwt.get_unverified_header(token)["alg"] == "ES256"
    assert claims == {
        "iss": "apso:service:10:staging",
        "aud": "apso-storage",
        "serviceId": "10",
        "environmentId": "staging",
        "sub": "u1",
        "tenantId": "tenant-a",
        "exp": signed_at + 300,
    }
    assert type(claims["exp"]) is int


def test_22_7_rejects_a_token_after_its_expiry_time() -> None:
    private_key = ec.generate_private_key(ec.SECP256R1())
    token = jwt.encode(_claims(int(time.time()) - 1), private_key, algorithm=TOKEN_ALGORITHM)

    with pytest.raises(jwt.ExpiredSignatureError):
        _verify(token, private_key.public_key())
