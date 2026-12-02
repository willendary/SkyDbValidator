# -*- coding: utf-8 -*-
"""Safe Firebird execution wrapper operating strictly on disposable copies."""
from __future__ import annotations

import contextlib
import pathlib
import re
import shutil
import subprocess
import time
import uuid
from typing import Iterator

from core.models import DatabaseTarget, DbVersionInfo, FirebirdEngine

_ISQL_ERROR_RE = re.compile(
    r"(Statement failed|SQL error code\s*=|Dynamic SQL Error|Unsuccessful metadata update|"
    r"unsuccessful metadata update|Incompatible column/domain|validation error for column|"
    r"violation of PRIMARY or UNIQUE KEY)",
    re.IGNORECASE,
)


class FirebirdManager:
    """Executes SQL scripts and queries against temporary disposable Firebird copies only."""

    def __init__(self, engines: dict[str, FirebirdEngine], temp_dir: str | pathlib.Path):
        self.engines = engines
        self.temp_dir = pathlib.Path(temp_dir)
        self.temp_dir.mkdir(parents=True, exist_ok=True)

    def get_engine_and_creds(self, db: DatabaseTarget) -> tuple[FirebirdEngine, str, str, str]:
        if db.fb_version not in self.engines:
            raise KeyError(f"Motor Firebird '{db.fb_version}' não encontrado.")
        engine = self.engines[db.fb_version]
        port = db.port or engine.default_port
        user = db.user or engine.user or "SYSDBA"
        password = db.password or engine.password or "masterkey"
        return engine, port, user, password

    def assert_is_disposable_copy(
        self,
        fdb_path: str | pathlib.Path,
        source_fdb: str | pathlib.Path | None = None,
    ) -> pathlib.Path:
        target = pathlib.Path(fdb_path).resolve()
        temp_root = self.temp_dir.resolve()
        if source_fdb:
            src = pathlib.Path(source_fdb).resolve()
            if target == src:
                raise PermissionError(
                    f"Bloqueado por segurança: tentativa de acesso direto ao banco original '{src}'."
                )
        try:
            target.relative_to(temp_root)
        except ValueError as exc:
            raise PermissionError(
                f"Bloqueado por segurança: '{target}' não está dentro do diretório temporário '{temp_root}'."
            ) from exc
        return target

    def create_disposable_copy(self, db: DatabaseTarget, role: str = "work") -> pathlib.Path:
        src = pathlib.Path(db.source_fdb)
        if not src.is_file():
            raise FileNotFoundError(f"Banco de origem não encontrado: {src}")
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", db.id or "db")
        safe_role = re.sub(r"[^A-Za-z0-9_-]", "_", role or "work")
        dst = self.temp_dir / f"skydbval_{uuid.uuid4().hex[:8]}_{safe_id}_{safe_role}.fdb"
        shutil.copy2(src, dst)
        return dst

    def shutdown_and_delete(self, db: DatabaseTarget, copy_path: str | pathlib.Path) -> None:
        target = self.assert_is_disposable_copy(copy_path, db.source_fdb)
        if not target.exists():
            return
        engine, port, user, password = self.get_engine_and_creds(db)
        try:
            subprocess.run(
                [
                    engine.gfix_path,
                    "-user",
                    user,
                    "-password",
                    password,
                    "-shut",
                    "full",
                    "-force",
                    "0",
                    f"localhost/{port}:{target}",
                ],
                capture_output=True,
                timeout=30,
            )
        except Exception:
            pass

        for _ in range(5):
            if not target.exists():
                break
            try:
                target.unlink()
                break
            except OSError:
                time.sleep(0.35)

    @contextlib.contextmanager
    def disposable_copy(self, db: DatabaseTarget, role: str = "work") -> Iterator[pathlib.Path]:
        copy_path = self.create_disposable_copy(db, role=role)
        try:
            yield copy_path
        finally:
            self.shutdown_and_delete(db, copy_path)

    def run_isql(
        self,
        db: DatabaseTarget,
        copy_path: str | pathlib.Path,
        sql_text: str,
        bail: bool = False,
        timeout: int = 300,
    ) -> tuple[int, str, str]:
        target = self.assert_is_disposable_copy(copy_path, db.source_fdb)
        engine, port, user, password = self.get_engine_and_creds(db)
        if not pathlib.Path(engine.isql_path).is_file():
            raise FileNotFoundError(f"Executável isql não encontrado: {engine.isql_path}")

        tmp_sql = self.temp_dir / f"_sql_{uuid.uuid4().hex[:10]}.sql"
        tmp_sql.write_text(sql_text, encoding="cp1252", errors="replace")
        try:
            cmd = [
                engine.isql_path,
                "-q",
                "-u",
                user,
                "-p",
                password,
            ]
            if bail:
                cmd.append("-b")
            cmd.extend([f"localhost/{port}:{target}", "-i", str(tmp_sql)])
            proc = subprocess.run(
                cmd,
                encoding="cp1252",
                errors="replace",
                capture_output=True,
                timeout=timeout,
            )
            return proc.returncode, proc.stdout or "", proc.stderr or ""
        finally:
            if tmp_sql.exists():
                try:
                    tmp_sql.unlink()
                except OSError:
                    pass

    @staticmethod
    def has_isql_error(rc: int, stdout: str, stderr: str) -> bool:
        if rc != 0:
            return True
        combined = f"{stdout}\n{stderr}"
        return bool(_ISQL_ERROR_RE.search(combined))

    def query_pipe(
        self,
        db: DatabaseTarget,
        copy_path: str | pathlib.Path,
        select_sql: str,
        timeout: int = 180,
    ) -> list[str]:
        script = f"SET HEADING OFF;\nSET LIST OFF;\nSET WIDTH 4000;\n{select_sql.strip()}\nCOMMIT;\nEXIT;\n"
        rc, out, err = self.run_isql(db, copy_path, script, bail=True, timeout=timeout)
        if self.has_isql_error(rc, out, err):
            raise RuntimeError(
                f"Erro Firebird isql ({db.id}, rc={rc}):\nSTDOUT:\n{out}\nSTDERR:\n{err}"
            )
        rows: list[str] = []
        for raw_line in out.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if line.startswith("Database:") or line.startswith("SQL>"):
                continue
            rows.append(line)
        return rows

    def read_ctrldb_info(self, db: DatabaseTarget, copy_path: str | pathlib.Path) -> DbVersionInfo:
        has_rows = self.query_pipe(
            db,
            copy_path,
            "SELECT COUNT(*) FROM RDB$RELATIONS WHERE TRIM(RDB$RELATION_NAME) = 'CTRLDB';",
        )
        if not has_rows or int(has_rows[0]) == 0:
            return DbVersionInfo(has_ctrldb=False)

        rows = self.query_pipe(
            db,
            copy_path,
            """
            SELECT UPPER(TRIM(SECAO)) || '|' || TRIM(IDENTIFICADOR) || '|' || COALESCE(TRIM(VALOR), '')
            FROM CTRLDB
            WHERE UPPER(TRIM(SECAO)) IN ('DATABASELASTUPDATE', 'SCRIPTS')
            ORDER BY SECAO, IDENTIFICADOR;
            """,
        )
        major = minor = release = item_id = 0
        pending_scripts: list[str] = []
        executed_scripts: list[str] = []

        for row in rows:
            parts = row.split("|", 2)
            if len(parts) < 3:
                continue
            sec, ident, val = parts[0], parts[1], parts[2]
            if sec == "DATABASELASTUPDATE":
                ident_u = ident.upper()
                if val.isdigit():
                    num = int(val)
                    if ident_u == "MAJORVERSION":
                        major = num
                    elif ident_u == "MINORVERSION":
                        minor = num
                    elif ident_u == "RELEASE":
                        release = num
                    elif ident_u == "ID":
                        item_id = num
            elif sec == "SCRIPTS":
                if val == "0" or val == "":
                    pending_scripts.append(ident)
                else:
                    executed_scripts.append(ident)

        execorder = f"{major:04d}{minor:03d}{release:03d}{item_id:03d}"
        return DbVersionInfo(
            has_ctrldb=True,
            major=major,
            minor=minor,
            release=release,
            item_id=item_id,
            execorder=execorder,
            pending_scripts=pending_scripts,
            executed_scripts=executed_scripts,
        )

    def write_ctrldb_version(
        self,
        db: DatabaseTarget,
        copy_path: str | pathlib.Path,
        major: int,
        minor: int,
        release: int,
        item_id: int,
    ) -> None:
        pairs = [
            ("MajorVersion", major),
            ("MinorVersion", minor),
            ("Release", release),
            ("ID", item_id),
        ]
        blocks: list[str] = ["SET TERM ^ ;", "EXECUTE BLOCK AS", "BEGIN"]
        for key, val in pairs:
            key_u = key.upper()
            blocks.append(
                f"  IF (EXISTS (SELECT 1 FROM CTRLDB WHERE UPPER(TRIM(SECAO)) = 'DATABASELASTUPDATE' "
                f"AND UPPER(TRIM(IDENTIFICADOR)) = '{key_u}')) THEN\n"
                f"    UPDATE CTRLDB SET VALOR = '{val}' "
                f"WHERE UPPER(TRIM(SECAO)) = 'DATABASELASTUPDATE' AND UPPER(TRIM(IDENTIFICADOR)) = '{key_u}';\n"
                f"  ELSE\n"
                f"    INSERT INTO CTRLDB (SECAO, IDENTIFICADOR, VALOR) "
                f"VALUES ('DatabaseLastUpdate', '{key}', '{val}');"
            )
        blocks.extend(["END^", "SET TERM ; ^", "COMMIT;", "EXIT;"])
        rc, out, err = self.run_isql(db, copy_path, "\n".join(blocks) + "\n", bail=True)
        if self.has_isql_error(rc, out, err):
            raise RuntimeError(f"Falha ao atualizar CTRLDB ({db.id}):\n{out}\n{err}")
