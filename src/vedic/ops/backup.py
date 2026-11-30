"""Backups and the restore test (task D3.4, ARCHITECTURE 12).

    vedic ops backup          Postgres as one pg_dump file and each Qdrant collection as one
                              snapshot, with a manifest: sizes, hashes, each table's rows and
                              each collection's points. Into ../vedic-local/backups/<stamp>.
    vedic ops restore-check   Restore a backup beside the live data and compare: the dump into
                              a scratch database, each snapshot into a scratch collection. Every
                              table's rows and every collection's points must come back, and a
                              few vectors must be equal. The scratch copies are removed after.

Both run the database's own tools inside its container (`docker exec`), so no password is
needed, and they work the same on a laptop and on the server once it exists (#46). A backup
holds library text, so it lives in ../vedic-local and never in Git. The report holds numbers.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any

import httpx

from vedic.core.config import get_settings

PROJECT = "vedic"  # infra/docker-compose.yml's project name
DATABASE = "vedic"
SCRATCH_DATABASE = "vedic_restore_check"
SCRATCH_PREFIX = "restore_check__"
SCHEMAS = ("lib", "kb", "ops", "qa", "public")
APPEND_ONLY = ("ops.",)  # written while the dump runs: the restore may hold more rows
SAMPLE_POINTS = 5
TIMEOUT_S = 600.0

# One query for every table's rows: query_to_xml runs a count per table inside the server.
COUNT_SQL = (
    "select table_schema || '.' || table_name, "
    "(xpath('/row/c/text()', query_to_xml(format('select count(*) as c from %I.%I', "
    "table_schema, table_name), false, true, '')))[1]::text "
    "from information_schema.tables where table_type = 'BASE TABLE' "
    f"and table_schema in ({', '.join(repr(s) for s in SCHEMAS)}) order by 1"
)


class BackupError(RuntimeError):
    pass


def backups_dir() -> Path:
    return get_settings().local_dir / "backups"


def reports_dir() -> Path:
    return get_settings().local_dir / "reports" / "d" / "restore"


def _run(
    args: Sequence[str], *, stdout: IO[bytes] | None = None, stdin: IO[bytes] | None = None
) -> subprocess.CompletedProcess[bytes]:
    """Run a command; its output comes back, or goes to `stdout` when one is given."""
    done = subprocess.run(
        list(args),
        stdin=stdin,
        stdout=stdout if stdout is not None else subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if done.returncode != 0:
        tail = done.stderr.decode("utf-8", "replace").strip().splitlines()[-1:]
        raise BackupError(f"{' '.join(args[:4])} failed: {tail}")
    return done


def container(service: str = "postgres") -> str:
    """The running container of one compose service, by its labels."""
    done = _run(
        [
            "docker",
            "ps",
            "--filter",
            f"label=com.docker.compose.project={PROJECT}",
            "--filter",
            f"label=com.docker.compose.service={service}",
            "--format",
            "{{.Names}}",
        ]
    )
    names = done.stdout.decode().split()
    if len(names) != 1:
        raise BackupError(f"expected one running {service} container, found {len(names)}")
    return names[0]


def psql(sql: str, database: str = DATABASE) -> str:
    done = _run(
        ["docker", "exec", container(), "psql", "-U", "vedic", "-d", database, "-At", "-c", sql]
    )
    return done.stdout.decode("utf-8")


def table_counts(database: str = DATABASE) -> dict[str, int]:
    rows = [line.split("|") for line in psql(COUNT_SQL, database).splitlines() if line]
    return {name: int(count) for name, count in rows}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _qdrant() -> httpx.Client:
    return httpx.Client(base_url=get_settings().qdrant_url, timeout=TIMEOUT_S)


def collections(client: httpx.Client) -> dict[str, dict[str, Any]]:
    """Each collection's points and vector settings."""
    names = [
        c["name"]
        for c in client.get("/collections").raise_for_status().json()["result"]["collections"]
    ]
    out: dict[str, dict[str, Any]] = {}
    for name in sorted(names):
        if name.startswith(SCRATCH_PREFIX):
            continue
        info = client.get(f"/collections/{name}").raise_for_status().json()["result"]
        out[name] = {"points": info["points_count"], "vectors": info["config"]["params"]["vectors"]}
    return out


def backup(stamp: str | None = None) -> Path:
    """One backup: the dump, the snapshots and the manifest."""
    name = stamp or datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    folder = backups_dir() / name
    (folder / "qdrant").mkdir(parents=True, exist_ok=False)
    started = time.perf_counter()
    counts = table_counts()  # just before the dump: ops tables may grow while it runs
    dump = folder / "postgres.dump"
    with dump.open("wb") as handle:
        _run(
            ["docker", "exec", container(), "pg_dump", "-U", "vedic", "-d", DATABASE, "-Fc"],
            stdout=handle,
        )
    files = {"postgres.dump": {"bytes": dump.stat().st_size, "sha256": sha256(dump)}}
    with _qdrant() as client:
        held = collections(client)
        for collection in held:
            made = client.post(f"/collections/{collection}/snapshots", params={"wait": "true"})
            snapshot = made.raise_for_status().json()["result"]["name"]
            target = folder / "qdrant" / f"{collection}.snapshot"
            url = f"/collections/{collection}/snapshots/{snapshot}"
            with client.stream("GET", url) as reply, target.open("wb") as handle:
                reply.raise_for_status()
                for chunk in reply.iter_bytes():
                    handle.write(chunk)
            client.delete(url).raise_for_status()  # the copy is here; free the server's disk
            files[f"qdrant/{collection}.snapshot"] = {
                "bytes": target.stat().st_size,
                "sha256": sha256(target),
            }
    manifest = {
        "stamp": name,
        "seconds": round(time.perf_counter() - started, 1),
        "tables": counts,
        "collections": held,
        "files": files,
    }
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return folder


def latest() -> Path:
    found = sorted(p for p in backups_dir().glob("*") if (p / "manifest.json").is_file())
    if not found:
        raise BackupError(f"no backup in {backups_dir()}")
    return found[-1]


def prune(keep: int) -> list[str]:
    """Remove all but the newest `keep` backups. Returns the names removed."""
    import shutil

    found = sorted(p for p in backups_dir().glob("*") if (p / "manifest.json").is_file())
    gone = found[:-keep] if keep > 0 else []
    for folder in gone:
        shutil.rmtree(folder)
    return [p.name for p in gone]


def compare_tables(kept: dict[str, int], restored: dict[str, int]) -> list[str]:
    """What did not come back. A table of ops may hold more rows than were counted before the
    dump, never fewer; every other table holds exactly as many."""
    problems = []
    for table, n in sorted(kept.items()):
        got = restored.get(table)
        if got is None:
            problems.append(f"{table}: missing")
        elif table.startswith(APPEND_ONLY) and got < n:
            problems.append(f"{table}: {got} rows, fewer than the {n} counted")
        elif not table.startswith(APPEND_ONLY) and got != n:
            problems.append(f"{table}: {got} rows, not {n}")
    return problems


def _restore_postgres(folder: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    started = time.perf_counter()
    psql(f"drop database if exists {SCRATCH_DATABASE}")
    psql(f"create database {SCRATCH_DATABASE}")
    try:
        with (folder / "postgres.dump").open("rb") as handle:
            _run(
                [
                    "docker",
                    "exec",
                    "-i",
                    container(),
                    "pg_restore",
                    "-U",
                    "vedic",
                    "-d",
                    SCRATCH_DATABASE,
                    "--no-owner",
                ],
                stdin=handle,
            )
        restored = table_counts(SCRATCH_DATABASE)
    finally:
        psql(f"drop database if exists {SCRATCH_DATABASE}")
    return {
        "tables": len(restored),
        "rows": sum(restored.values()),
        "problems": compare_tables(manifest["tables"], restored),
        "seconds": round(time.perf_counter() - started, 1),
    }


def _restore_qdrant(folder: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    started = time.perf_counter()
    problems: list[str] = []
    checked = 0
    with _qdrant() as client:
        for collection, kept in manifest["collections"].items():
            scratch = f"{SCRATCH_PREFIX}{collection}"
            path = folder / "qdrant" / f"{collection}.snapshot"
            try:
                with path.open("rb") as handle:
                    client.post(
                        f"/collections/{scratch}/snapshots/upload",
                        params={"priority": "snapshot", "wait": "true"},
                        files={"snapshot": (path.name, handle)},
                    ).raise_for_status()
                info = client.get(f"/collections/{scratch}").raise_for_status().json()["result"]
                if info["points_count"] != kept["points"]:
                    problems.append(
                        f"{collection}: {info['points_count']} points, not {kept['points']}"
                    )
                if info["config"]["params"]["vectors"] != kept["vectors"]:
                    problems.append(f"{collection}: the vector settings differ")
                body = {"limit": SAMPLE_POINTS, "with_vector": True, "with_payload": False}
                live = client.post(
                    f"/collections/{collection}/points/scroll", json=body
                ).raise_for_status()
                points = live.json()["result"]["points"]
                ids = [p["id"] for p in points]
                again = client.post(
                    f"/collections/{scratch}/points",
                    json={"ids": ids, "with_vector": True, "with_payload": False},
                ).raise_for_status()
                back = {p["id"]: p["vector"] for p in again.json()["result"]}
                for point in points:
                    checked += 1
                    if back.get(point["id"]) != point["vector"]:
                        problems.append(f"{collection}: point {point['id']} came back changed")
            finally:
                client.delete(f"/collections/{scratch}")
    return {
        "collections": len(manifest["collections"]),
        "vectors_compared": checked,
        "problems": problems,
        "seconds": round(time.perf_counter() - started, 1),
    }


def restore_check(folder: Path) -> dict[str, Any]:
    """Restore one backup beside the live data, compare, and remove the copies."""
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    changed = [
        name for name, f in manifest["files"].items() if sha256(folder / name) != f["sha256"]
    ]
    result: dict[str, Any] = {
        "backup": folder.name,
        "checked": datetime.now(UTC).isoformat(timespec="seconds"),
        "files_changed": changed,
        "postgres": _restore_postgres(folder, manifest),
        "qdrant": _restore_qdrant(folder, manifest),
    }
    result["passed"] = (
        not changed and not result["postgres"]["problems"] and not result["qdrant"]["problems"]
    )
    return result


def report(result: dict[str, Any], manifest: dict[str, Any]) -> str:
    pg, qd = result["postgres"], result["qdrant"]
    size = sum(f["bytes"] for f in manifest["files"].values())
    changed = result["files_changed"]
    hashes = "matched" if not changed else "did NOT match: " + ", ".join(changed)
    lines = [
        f"# Restore test, backup {result['backup']}",
        "",
        f"Checked {result['checked']}: **{'passed' if result['passed'] else 'FAILED'}**.",
        "",
        f"- Backup: {len(manifest['files'])} files, {size / 1e6:.1f} MB, "
        f"made in {manifest['seconds']} s. Every file's hash {hashes}.",
        f"- Postgres: {pg['tables']} tables and {pg['rows']:,} rows restored into a scratch "
        f"database in {pg['seconds']} s.",
        f"- Qdrant: {qd['collections']} collections restored into scratch collections, "
        f"{qd['vectors_compared']} vectors compared, in {qd['seconds']} s.",
        "",
        "The scratch database and collections were removed after.",
    ]
    problems = [*pg["problems"], *qd["problems"]]
    if problems:
        lines += ["", "## Problems", ""] + [f"- {p}" for p in problems]
    return "\n".join(lines) + "\n"
