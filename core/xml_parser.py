# -*- coding: utf-8 -*-
"""Resilient parser for Sky <DATAPACKET> XML scripts and Firebird SQL statement splitter."""
from __future__ import annotations

import html
import pathlib
import re
from typing import Iterable

from core.models import XmlUpdateItem

_ATTR_RE = re.compile(r'([A-Za-z0-9_]+)\s*=\s*"([^"]*)"', re.DOTALL)
_DDL_STARTERS = (
    "CREATE ",
    "ALTER ",
    "DROP ",
    "RECREATE ",
    "GRANT ",
    "REVOKE ",
    "SET GENERATOR ",
    "COMMENT ON ",
)


def format_execorder(major: int, minor: int, release: int, item_id: int) -> str:
    return f"{major:04d}{minor:03d}{release:03d}{item_id:03d}"


def normalize_execorder(
    raw_execorder: str,
    major: int = 0,
    minor: int = 0,
    release: int = 0,
    item_id: int = 0,
) -> str:
    cleaned = re.sub(r"\D", "", raw_execorder or "")
    if not cleaned:
        return format_execorder(major, minor, release, item_id)
    if len(cleaned) == 13:
        return cleaned
    if len(cleaned) == 9 and cleaned == "000000000":
        return "0000000000000"
    if major or minor or release or item_id:
        return format_execorder(major, minor, release, item_id)
    return cleaned.zfill(13)


def parse_target_version(version_str: str) -> str:
    """Convert '2026.11.20', '2026.11.20.2', '2026.11.20 #2' or raw 13-digit string to execorder cutoff."""
    s = (version_str or "").strip()
    if not s:
        return ""
    if re.fullmatch(r"\d{13}", s):
        return s
    parts = [int(p) for p in re.findall(r"\d+", s)]
    if len(parts) == 3:
        return format_execorder(parts[0], parts[1], parts[2], 999)
    if len(parts) >= 4:
        return format_execorder(parts[0], parts[1], parts[2], parts[3])
    raise ValueError(f"Formato de versão alvo inválido: '{version_str}'. Use 'YYYY.M.R' ou 'YYYY.M.R.ID'.")


def _extract_item_tags(text: str) -> Iterable[str]:
    """Scan `<item ... />` tags ignoring `>` or `/>` inside double-quoted attributes."""
    pos = 0
    n = len(text)
    while pos < n:
        start = text.find("<item", pos)
        if start == -1:
            break
        after = start + 5
        if after < n and text[after] not in (" ", "\t", "\r", "\n"):
            pos = after
            continue
        i = after
        in_quotes = False
        end = -1
        while i < n:
            ch = text[i]
            if ch == '"':
                in_quotes = not in_quotes
            elif not in_quotes:
                if ch == "/" and i + 1 < n and text[i + 1] == ">":
                    end = i + 2
                    break
                if ch == ">":
                    end = i + 1
                    break
            i += 1
        if end == -1:
            break
        yield text[start:end]
        pos = end


def parse_sky_xml_text(text: str) -> list[XmlUpdateItem]:
    """Parse legacy Sky DATAPACKET XML text tolerating unescaped `<` and `&` in SQL attributes."""
    items: list[XmlUpdateItem] = []
    for tag in _extract_item_tags(text):
        attrs = {k.upper(): html.unescape(v) for k, v in _ATTR_RE.findall(tag)}
        sql = attrs.get("SQL", "").strip()
        raw_eo = attrs.get("EXECORDER", "").strip()
        maj_s = attrs.get("MAJORVERSION", "").strip()
        min_s = attrs.get("MINORVERSION", "").strip()
        rel_s = attrs.get("RELEASE", "").strip()
        id_s = attrs.get("ID", "").strip()

        if not sql or raw_eo == "000000000":
            continue

        major = int(maj_s) if maj_s.isdigit() else 0
        minor = int(min_s) if min_s.isdigit() else 0
        release = int(rel_s) if rel_s.isdigit() else 0
        item_id = int(id_s) if id_s.isdigit() else 0
        execorder = normalize_execorder(raw_eo, major, minor, release, item_id)
        if execorder == "0000000000000":
            continue

        items.append(
            XmlUpdateItem(
                major=major,
                minor=minor,
                release=release,
                item_id=item_id,
                execorder=execorder,
                sql=sql,
            )
        )

    items.sort(key=lambda it: it.execorder)
    return items


def parse_sky_xml(xml_path: str | pathlib.Path) -> list[XmlUpdateItem]:
    p = pathlib.Path(xml_path)
    raw_bytes = p.read_bytes()
    header = raw_bytes[:200].decode("ascii", errors="ignore").lower()
    encoding = "utf-8" if "utf-8" in header else "cp1252"
    text = raw_bytes.decode(encoding, errors="replace")
    return parse_sky_xml_text(text)


def filter_pending_items(
    items: list[XmlUpdateItem],
    current_execorder: str,
    target_version: str | None = None,
) -> list[XmlUpdateItem]:
    cur = normalize_execorder(current_execorder)
    cutoff = parse_target_version(target_version) if target_version and target_version.strip() else ""
    pending = []
    for it in items:
        if it.execorder <= cur:
            continue
        if cutoff and it.execorder > cutoff:
            continue
        pending.append(it)
    return pending


def split_sql_statements(sql_text: str) -> list[tuple[str, str]]:
    """Split SQL text into `(statement, term)` pairs honoring strings, comments, and SET TERM."""
    text = sql_text.replace("\r\n", "\n").replace("\r", "\n")
    term = ";"
    statements: list[tuple[str, str]] = []
    buf: list[str] = []
    i = 0
    n = len(text)

    while i < n:
        ch = text[i]
        # Line comment
        if ch == "-" and i + 1 < n and text[i + 1] == "-":
            nl = text.find("\n", i)
            end = n if nl == -1 else nl + 1
            buf.append(text[i:end])
            i = end
            continue
        # Block comment
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            close = text.find("*/", i + 2)
            end = n if close == -1 else close + 2
            buf.append(text[i:end])
            i = end
            continue
        # Single-quoted string
        if ch == "'":
            j = i + 1
            while j < n:
                if text[j] == "'":
                    if j + 1 < n and text[j + 1] == "'":
                        j += 2
                        continue
                    j += 1
                    break
                j += 1
            buf.append(text[i:j])
            i = j
            continue

        # Check SET TERM at statement boundary
        cur_buf = "".join(buf).strip()
        if not cur_buf and text[i : i + 8].upper() == "SET TERM":
            after = text[i:]
            m = re.match(r"SET\s+TERM\s+(\S+)\s*" + re.escape(term), after, re.IGNORECASE)
            if m:
                new_term = m.group(1)
                statements.append((after[: m.end()].strip(), ""))
                term = new_term
                i += m.end()
                buf.clear()
                continue

        if text.startswith(term, i):
            stmt = "".join(buf).strip()
            buf.clear()
            i += len(term)
            if stmt:
                statements.append((stmt, term))
            continue

        buf.append(ch)
        i += 1

    tail = "".join(buf).strip()
    if tail:
        statements.append((tail, term))
    return statements


def _strip_leading_comments(stmt: str) -> str:
    s = stmt.lstrip()
    while s:
        if s.startswith("--"):
            nl = s.find("\n")
            s = "" if nl == -1 else s[nl + 1 :].lstrip()
        elif s.startswith("/*"):
            end = s.find("*/")
            s = "" if end == -1 else s[end + 2 :].lstrip()
        else:
            break
    return s


def prepare_isql_script_for_item(sql_text: str) -> str:
    """Wrap an XML SQL block into a Firebird isql script with automatic COMMIT after DDL."""
    stmts = split_sql_statements(sql_text)
    if not stmts:
        return "COMMIT;\nEXIT;\n"

    out: list[str] = []
    cur_term = ";"
    has_pending_ddl = False

    for stmt, term in stmts:
        clean_head = _strip_leading_comments(stmt).upper()
        if not clean_head:
            continue

        if clean_head.startswith("SET TERM "):
            m = re.match(r"SET\s+TERM\s+(\S+)", clean_head)
            if m:
                cur_term = m.group(1)
            out.append(stmt)
            continue

        if clean_head in ("COMMIT", "COMMIT WORK"):
            if cur_term != ";":
                out.append(f"SET TERM ; {cur_term}")
                cur_term = ";"
            out.append("COMMIT;")
            has_pending_ddl = False
            continue

        if has_pending_ddl and not clean_head.startswith(_DDL_STARTERS):
            if cur_term != ";":
                out.append(f"SET TERM ; {cur_term}")
                cur_term = ";"
            out.append("COMMIT;")
            has_pending_ddl = False

        out.append(f"{stmt}{term or cur_term}")

        if clean_head.startswith(_DDL_STARTERS):
            has_pending_ddl = True

    if cur_term != ";":
        out.append(f"SET TERM ; {cur_term}")
    out.append("COMMIT;")
    out.append("EXIT;")
    return "\n".join(out) + "\n"
