# -*- coding: utf-8 -*-
"""Firebird RDB$* metadata snapshot capture and structural diff engine."""
from __future__ import annotations

import pathlib

from core.firebird import FirebirdManager
from core.models import (
    DatabaseTarget,
    DbVersionInfo,
    SchemaCategoryDiff,
    SchemaDiffReport,
    SchemaSnapshot,
)

_FB_TYPE_NAMES = {
    7: "SMALLINT",
    8: "INTEGER",
    9: "QUAD",
    10: "FLOAT",
    11: "D_FLOAT",
    12: "DATE",
    13: "TIME",
    14: "CHAR",
    16: "BIGINT",
    23: "BOOLEAN",
    24: "DECFLOAT(16)",
    25: "DECFLOAT(34)",
    26: "INT128",
    27: "DOUBLE PRECISION",
    28: "TIME WITH TIME ZONE",
    29: "TIMESTAMP WITH TIME ZONE",
    35: "TIMESTAMP",
    37: "VARCHAR",
    40: "CSTRING",
    261: "BLOB",
}


def resolve_column_type(
    field_type: int,
    sub_type: int,
    length: int,
    char_len: int,
    precision: int,
    scale: int,
    null_flag: int,
) -> str:
    abs_scale = abs(scale) if scale else 0
    if field_type in (7, 8, 16) and (sub_type in (1, 2) or scale < 0):
        base_kind = "DECIMAL" if sub_type == 2 else "NUMERIC"
        prec = precision or (4 if field_type == 7 else (9 if field_type == 8 else 18))
        sig = f"{base_kind}({prec},{abs_scale})"
    elif field_type in (14, 37):
        clen = char_len or length
        sig = f"{_FB_TYPE_NAMES[field_type]}({clen})"
    elif field_type == 261:
        sub_label = "TEXT" if sub_type == 1 else f"SUB_TYPE {sub_type}"
        sig = f"BLOB {sub_label}"
    else:
        sig = _FB_TYPE_NAMES.get(field_type, f"TYPE_{field_type}")

    if null_flag == 1:
        sig += " NOT NULL"
    return sig


def capture_schema_snapshot(
    fb_mgr: FirebirdManager,
    db: DatabaseTarget,
    copy_path: str | pathlib.Path,
) -> SchemaSnapshot:
    rel_rows = fb_mgr.query_pipe(
        db,
        copy_path,
        """
        SELECT TRIM(RDB$RELATION_NAME) || '|' ||
               CASE WHEN RDB$VIEW_BLR IS NULL THEN 'T' ELSE 'V' END
        FROM RDB$RELATIONS
        WHERE COALESCE(RDB$SYSTEM_FLAG, 0) = 0
        ORDER BY 1;
        """,
    )
    tables: list[str] = []
    views: list[str] = []
    for r in rel_rows:
        parts = r.split("|", 1)
        if len(parts) == 2:
            if parts[1] == "V":
                views.append(parts[0])
            else:
                tables.append(parts[0])

    col_rows = fb_mgr.query_pipe(
        db,
        copy_path,
        """
        SELECT TRIM(RF.RDB$RELATION_NAME) || '|' ||
               TRIM(RF.RDB$FIELD_NAME) || '|' ||
               COALESCE(F.RDB$FIELD_TYPE, 0) || '|' ||
               COALESCE(F.RDB$FIELD_SUB_TYPE, 0) || '|' ||
               COALESCE(F.RDB$FIELD_LENGTH, 0) || '|' ||
               COALESCE(F.RDB$CHARACTER_LENGTH, 0) || '|' ||
               COALESCE(F.RDB$FIELD_PRECISION, 0) || '|' ||
               COALESCE(F.RDB$FIELD_SCALE, 0) || '|' ||
               COALESCE(RF.RDB$NULL_FLAG, 0)
        FROM RDB$RELATION_FIELDS RF
        JOIN RDB$RELATIONS R ON R.RDB$RELATION_NAME = RF.RDB$RELATION_NAME
        JOIN RDB$FIELDS F ON F.RDB$FIELD_NAME = RF.RDB$FIELD_SOURCE
        WHERE COALESCE(R.RDB$SYSTEM_FLAG, 0) = 0
        ORDER BY RF.RDB$RELATION_NAME, RF.RDB$FIELD_POSITION, RF.RDB$FIELD_NAME;
        """,
    )
    columns: dict[str, str] = {}
    for r in col_rows:
        parts = r.split("|")
        if len(parts) < 9:
            continue
        tname, cname = parts[0], parts[1]
        sig = resolve_column_type(
            int(parts[2]),
            int(parts[3]),
            int(parts[4]),
            int(parts[5]),
            int(parts[6]),
            int(parts[7]),
            int(parts[8]),
        )
        columns[f"{tname}.{cname}"] = sig

    idx_rows = fb_mgr.query_pipe(
        db,
        copy_path,
        """
        SELECT TRIM(I.RDB$INDEX_NAME) || '|' ||
               TRIM(I.RDB$RELATION_NAME) || '|' ||
               COALESCE(I.RDB$UNIQUE_FLAG, 0) || '|' ||
               COALESCE(I.RDB$INDEX_INACTIVE, 0) || '|' ||
               COALESCE(LIST(TRIM(S.RDB$FIELD_NAME), ','), '')
        FROM RDB$INDICES I
        LEFT JOIN RDB$INDEX_SEGMENTS S ON S.RDB$INDEX_NAME = I.RDB$INDEX_NAME
        WHERE COALESCE(I.RDB$SYSTEM_FLAG, 0) = 0
        GROUP BY I.RDB$INDEX_NAME, I.RDB$RELATION_NAME, I.RDB$UNIQUE_FLAG, I.RDB$INDEX_INACTIVE
        ORDER BY 1;
        """,
    )
    indices: dict[str, str] = {}
    for r in idx_rows:
        parts = r.split("|", 4)
        if len(parts) == 5:
            indices[parts[0]] = f"{parts[1]}|uniq={parts[2]}|inact={parts[3]}|cols=({parts[4]})"

    proc_rows = fb_mgr.query_pipe(
        db,
        copy_path,
        """
        SELECT TRIM(P.RDB$PROCEDURE_NAME) || '|' ||
               COALESCE(P.RDB$PROCEDURE_INPUTS, 0) || ':' ||
               COALESCE(P.RDB$PROCEDURE_OUTPUTS, 0) || '|' ||
               CASE
                 WHEN P.RDB$PROCEDURE_SOURCE IS NULL THEN '0:0'
                 ELSE CAST(OCTET_LENGTH(P.RDB$PROCEDURE_SOURCE) AS VARCHAR(20)) || ':' || HASH(P.RDB$PROCEDURE_SOURCE)
               END
        FROM RDB$PROCEDURES P
        WHERE COALESCE(P.RDB$SYSTEM_FLAG, 0) = 0
        ORDER BY 1;
        """,
    )
    procedures: dict[str, str] = {}
    for r in proc_rows:
        parts = r.split("|", 2)
        if len(parts) == 3:
            procedures[parts[0]] = f"io={parts[1]}|src={parts[2]}"

    trg_rows = fb_mgr.query_pipe(
        db,
        copy_path,
        """
        SELECT TRIM(T.RDB$TRIGGER_NAME) || '|' ||
               COALESCE(TRIM(T.RDB$RELATION_NAME), '') || '|' ||
               COALESCE(T.RDB$TRIGGER_TYPE, 0) || '|' ||
               COALESCE(T.RDB$TRIGGER_INACTIVE, 0) || '|' ||
               CASE
                 WHEN T.RDB$TRIGGER_SOURCE IS NULL THEN '0:0'
                 ELSE CAST(OCTET_LENGTH(T.RDB$TRIGGER_SOURCE) AS VARCHAR(20)) || ':' || HASH(T.RDB$TRIGGER_SOURCE)
               END
        FROM RDB$TRIGGERS T
        WHERE COALESCE(T.RDB$SYSTEM_FLAG, 0) = 0
        ORDER BY 1;
        """,
    )
    triggers: dict[str, str] = {}
    for r in trg_rows:
        parts = r.split("|", 4)
        if len(parts) == 5:
            triggers[parts[0]] = f"rel={parts[1]}|type={parts[2]}|inact={parts[3]}|src={parts[4]}"

    gen_rows = fb_mgr.query_pipe(
        db,
        copy_path,
        """
        SELECT TRIM(RDB$GENERATOR_NAME)
        FROM RDB$GENERATORS
        WHERE COALESCE(RDB$SYSTEM_FLAG, 0) = 0
        ORDER BY 1;
        """,
    )

    ctrldb_info = fb_mgr.read_ctrldb_info(db, copy_path)
    return SchemaSnapshot(
        tables=tables,
        views=views,
        columns=columns,
        indices=indices,
        procedures=procedures,
        triggers=triggers,
        generators=gen_rows,
        ctrldb_version=ctrldb_info,
    )


def _diff_lists(before: list[str], after: list[str]) -> SchemaCategoryDiff:
    sb = set(before)
    sa = set(after)
    return SchemaCategoryDiff(
        added=sorted(sa - sb),
        removed=sorted(sb - sa),
        modified=[],
    )


def _diff_dicts(before: dict[str, str], after: dict[str, str]) -> SchemaCategoryDiff:
    kb = set(before.keys())
    ka = set(after.keys())
    modified = []
    for k in sorted(kb & ka):
        if before[k] != after[k]:
            modified.append({"name": k, "before": before[k], "after": after[k]})
    return SchemaCategoryDiff(
        added=sorted(ka - kb),
        removed=sorted(kb - ka),
        modified=modified,
    )


def _scripts_map(ver: DbVersionInfo | None) -> dict[str, str]:
    if not ver:
        return {}
    out: dict[str, str] = {}
    for s in ver.pending_scripts:
        out[s] = "PENDENTE (0)"
    for s in ver.executed_scripts:
        out[s] = "EXECUTADO (1)"
    return out


def compute_schema_diff(before: SchemaSnapshot, after: SchemaSnapshot) -> SchemaDiffReport:
    return SchemaDiffReport(
        tables=_diff_lists(before.tables, after.tables),
        views=_diff_lists(before.views, after.views),
        columns=_diff_dicts(before.columns, after.columns),
        indices=_diff_dicts(before.indices, after.indices),
        procedures=_diff_dicts(before.procedures, after.procedures),
        triggers=_diff_dicts(before.triggers, after.triggers),
        generators=_diff_lists(before.generators, after.generators),
        scripts=_diff_dicts(
            _scripts_map(before.ctrldb_version),
            _scripts_map(after.ctrldb_version),
        ),
    )
