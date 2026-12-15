#!/usr/bin/env python3
"""Offline validator for CozyVTT game-system packages.

Checks a package JSON against the rule families of CozyVTT's documented package
format (GAME_SYSTEM_PACKAGES.md, CozyVTT 1.9.0) before it ever reaches an
instance's Preview. It is deliberately stdlib-only, so the repository carries no
dependencies, and it checks the guide's rules directly instead of through a JSON
Schema, which would drift from the guide.

Usage:
    python3 tools/validate.py packages/*.json

Exit status: 0 when every file is clean, 1 when any file has findings, 2 on a
usage error. Findings are printed in the spirit of CozyVTT's Preview output:

    Abilities (abilities) › Might (might) › rowRoll.dice: <message>
    Path: sheet.sections.4.rowRoll.dice

What this does NOT do: it is not CozyVTT's Preview. It checks the families the
spec names (file, identity, ids, limits, unknown keys, roll syntax, afterRoll,
formula syntax, names and circles) and stops short of evaluating formulas or
judging whether a formula can only come to true or false. Preview on a
throwaway instance stays the final word; see docs/testing/.
"""

# Governing: ADR-0001 (pool-native P&P package; the package is CozyVTT's JSON
# format), SPEC-0001 REQ "Offline Validation", SPEC-0001 REQ "Error Handling Standards"

from __future__ import annotations

import argparse
import dataclasses
import json
import logging
import re
import sys
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

log = logging.getLogger("validate")

# ---------------------------------------------------------------------------
# Sentinel errors
# ---------------------------------------------------------------------------
# Governing: SPEC-0001 REQ "Error Handling Standards" — sentinel errors for the
# failure modes a caller needs to tell apart. Each finding carries one of these
# classes as its `kind`, so a caller (or a test) can filter by family without
# parsing message text. UnreadableJSONError is also *raised* by load_package,
# because nothing else can be checked in a file that does not parse.


class PackageError(Exception):
    """Base class of every validation failure."""


class UnreadableJSONError(PackageError):
    """The file is not one readable JSON object (syntax, encoding, size, duplicate keys)."""


class UnknownKeyError(PackageError):
    """An object holds a key the format does not name (at the top level or deeper)."""


class LimitError(PackageError):
    """A documented format limit is exceeded."""


class InvalidPackageError(PackageError):
    """Any other broken format rule: ids, rolls, formulas, afterRoll, references."""


@dataclass(frozen=True)
class Finding:
    """One broken rule, located the way CozyVTT's Preview locates a refusal."""

    kind: type[PackageError]
    crumbs: tuple[str, ...]  # "Title (id)" for each part from the outside in
    path: str  # dotted path, positions from 0, e.g. sheet.sections.1.fields.0.default
    key: str  # the key the finding concerns, as the crumb line names it
    message: str

    def render(self) -> str:
        head = " › ".join([*self.crumbs, f"{self.key}: {self.message}"])
        return f"{head}\nPath: {self.path}"


# ---------------------------------------------------------------------------
# Format constants (GAME_SYSTEM_PACKAGES.md: Keys, Ids, Limits)
# ---------------------------------------------------------------------------

MAX_FILE_BYTES = 1_000_000
MAX_DEPTH = 32
MAX_VALUES = 200_000
MAX_LIST_ENTRIES = 1_000
MAX_OBJECT_KEYS = 1_100
MAX_SECTIONS = 100
MAX_FIELDS = 1_000
MAX_GROUP_COLUMNS = 4
MAX_OPTIONS = 200
MAX_OPTIONS_TOTAL = 5_000
MAX_TABLE_COLUMNS = 50
MAX_FIXED_ROWS = 500
MAX_ROW_ROLLS = 6
MAX_FORMULAS = 2_000
MAX_FORMULA_CHARS = 500
MAX_FORMULA_TOKENS = 100
MAX_FORMULA_DEPTH = 20
MAX_DICE_CHARS = 200
MAX_DICE = 100
MAX_DIE_SIDES = 1_000
MAX_PLAIN_NUMBER = 9_999
MAX_PACKAGE_NUMBER = 999_999_999
MAX_COUNT_FACES = 20
MAX_CONDITIONS = 100
MAX_LOOKUPS = 50
MAX_LOOKUP_ROWS = 200
MAX_PRESETS = 20
MAX_AUTHORS = 20
MAX_NAME_CHARS = 200
MAX_DESCRIPTION_CHARS = 1_000
MAX_NOTICE_CHARS = 5_000
CREATURE_MAX_SECTIONS = 20
CREATURE_MAX_FIELDS = 200
CREATURE_MAX_COLUMNS = 10
CREATURE_MAX_FIXED_ROWS = 100
CREATURE_MAX_HP = 99_999
CREATURE_MAX_TEXTS = 5

PACKAGE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{2,39}$")
PART_ID_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
VERSION_RE = re.compile(r"^\d{1,5}\.\d{1,5}\.\d{1,5}$")
COLOUR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

# The names CozyVTT stores for its built-in systems (frontend/src/utils/rules/
# systemRules.ts in 1.9.0-rc.1), compared with case, hyphens and underscores
# taken out, as the guide's `id` rule says.
BUILT_IN_SYSTEMS = ("FIFTH_EDITION", "FANTASY_D20", "HORROR_D100")
PACKAGE_ID_WORDS = {"null", "undefined", "none", "flexible", "preview", "true", "false", "constructor", "prototype"}
RESERVED_IDS = {"retired", "converted", "sections", "id", "constructor", "prototype"}
FORMULA_WORDS = {"and", "or", "not"}
FORBIDDEN_KEYS = {"__proto__", "constructor", "prototype"}
FUNCTIONS = {"if", "min", "max", "floor", "ceil", "round", "abs", "clamp", "lookup"}
RESOURCE_PARTS = {"current", "maximum", "temporary"}
TINTS = {"red", "blue", "green", "amber", "purple"}
CHECKS = {"d20-high", "d100-under"}
TEXT_LISTS = {"traits", "actions", "bonusActions", "reactions", "legendaryActions"}

TOP_KEYS = {
    "cozyVttPackage",
    "id",
    "name",
    "version",
    "licence",
    "sheet",
    "authors",
    "description",
    "tint",
    "dice",
    "table",
    "lookups",
    "presets",
    "creatures",
}
REQUIRED_TOP_KEYS = ("cozyVttPackage", "id", "name", "version", "licence", "sheet")

SECTION_KEYS = {
    "group": {"id", "title", "type", "fields", "columns"},
    "table": {"id", "title", "type", "rows", "columns", "fixedRows", "rowRoll", "rowRolls", "gmOnly"},
    "list": {"id", "title", "type", "checkable", "gmOnly"},
    "longtext": {"id", "title", "type", "gmOnly"},
    "resource": {"id", "title", "type", "max", "temporary", "belowZero", "starts", "gmOnly"},
}
FIELD_KEYS = {
    "text": {"id", "label", "type", "gmOnly"},
    "longtext": {"id", "label", "type", "gmOnly"},
    "boolean": {"id", "label", "type", "gmOnly"},
    "number": {"id", "label", "type", "min", "max", "default", "integer", "roll", "afterRoll", "gmOnly"},
    "select": {"id", "label", "type", "options", "gmOnly"},
    "computed": {"id", "label", "type", "formula", "roll", "gmOnly"},
    "resource": {"id", "label", "type", "max", "temporary", "belowZero", "starts", "gmOnly"},
}
CREATURE_FIELD_TYPES = {"text", "number", "boolean", "select", "computed"}
COLUMN_KEYS = {
    "label": {"id", "label", "type"},
    "text": {"id", "label", "type"},
    "boolean": {"id", "label", "type"},
    "number": {"id", "label", "type", "min", "max", "integer"},
    "select": {"id", "label", "type", "options"},
    "computed": {"id", "label", "type", "formula"},
}
ROLL_KEYS = {"dice", "zeroPool", "target", "label"}

# A roll placeholder: {grit}, {stamina.current}, {stamina.maximum}, {stamina.temporary}.
PLACEHOLDER = r"\{[a-z][a-z0-9_]*(?:\.(?:current|maximum|temporary))?\}"
PLACEHOLDER_RE = re.compile(PLACEHOLDER)
ANY_BRACES_RE = re.compile(r"\{[^{}]*\}")
# One term of a dice text. A dice term is [count]d<sides> with at most one of: a
# keep/drop (kh3, kl1, dh1, dl1) or a count (>=5, <=2, =2,4,6x2). Placeholders may
# stand only for the count or the sides, never inside the modifier.
DICE_TERM_RE = re.compile(
    rf"(?P<count>\d+|{PLACEHOLDER})?d(?P<sides>\d+|{PLACEHOLDER})"
    r"(?:(?P<keep>[kd][hl])(?P<keepn>\d+)|(?P<cmp>>=|<=)(?P<cmpn>\d+)|=(?P<faces>\d+(?:x2)?(?:,\d+(?:x2)?)*))?"
)
NUMBER_TERM_RE = re.compile(rf"(?P<num>\d+)|(?P<ph>{PLACEHOLDER})")
OPERATOR_RE = re.compile(r"\s*([-+*/])\s*")
APOSTROPHES = str.maketrans({"’": "'"})


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------


def _reject_constant(name: str) -> float:
    raise ValueError(f"{name} is not an ordinary number")


def _pairs_without_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    seen: dict[str, Any] = {}
    for key, value in pairs:
        if key in seen:
            raise UnreadableJSONError(f'an object writes the key "{key}" twice')
        seen[key] = value
    return seen


def load_package(path: Path) -> dict[str, Any]:
    """Read and parse one package file, or raise UnreadableJSONError with context.

    Governing: SPEC-0001 REQ "Offline Validation" (unreadable JSON is reported with
    the line and column of the first mistake) and REQ "Error Handling Standards"
    (each layer wraps the error with its own context: path, then line and column).
    """
    try:
        raw = path.read_bytes()
    except OSError as err:
        raise UnreadableJSONError(f"failed to read package: {path}: {err.strerror}") from err
    if len(raw) > MAX_FILE_BYTES:
        raise UnreadableJSONError(f"failed to read package: {path}: {len(raw):,} bytes, more than 1 MB")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as err:
        raise UnreadableJSONError(f"failed to read package: {path}: not UTF-8 at byte {err.start}") from err
    try:
        data = json.loads(text, object_pairs_hook=_pairs_without_duplicates, parse_constant=_reject_constant)
    except json.JSONDecodeError as err:
        line_text = text.splitlines()[err.lineno - 1] if text.splitlines() else ""
        near = line_text[max(0, err.colno - 6) : err.colno + 5].strip()
        raise UnreadableJSONError(
            f"failed to read package: {path}: line {err.lineno}: column {err.colno}: {err.msg} (near {near!r})"
        ) from err
    except UnreadableJSONError as err:
        raise UnreadableJSONError(f"failed to read package: {path}: {err}") from err
    except ValueError as err:  # parse_constant: NaN, Infinity
        raise UnreadableJSONError(f"failed to read package: {path}: {err}") from err
    if not isinstance(data, dict):
        raise UnreadableJSONError(f"failed to read package: {path}: the file is not one JSON object")
    return data


# ---------------------------------------------------------------------------
# Context: where a finding is
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Where:
    """A location in the package: Preview-style crumbs and a dotted path."""

    crumbs: tuple[str, ...] = ()
    path: tuple[str, ...] = ()

    def at(self, *keys: object) -> Where:
        return Where(self.crumbs, self.path + tuple(str(k) for k in keys))

    def into(self, part: dict[str, Any], *keys: object, title_key: str = "title") -> Where:
        title = part.get(title_key) or part.get("label") or part.get("name") or ""
        ident = part.get("id") or part.get("name") or "?"
        crumb = f"{title} ({ident})" if title else f"({ident})"
        return Where((*self.crumbs, crumb), self.path + tuple(str(k) for k in keys))

    def dotted(self, key: str | None = None) -> str:
        parts = list(self.path) + ([key] if key else [])
        return ".".join(parts)


@dataclass
class Scope:
    """The names one formula or roll may read: a sheet, a creature, or a table row."""

    numbers: dict[str, str] = field(default_factory=dict)  # field id -> "number" | "computed" | "boolean"
    resources: dict[str, bool] = field(default_factory=dict)  # resource id -> has temporary
    fixed_cells: dict[str, dict[str, str]] = field(default_factory=dict)  # table id -> {row.col: col type}
    row_columns: dict[str, str] = field(default_factory=dict)  # column id -> type, inside a table
    text_valued: set[str] = field(default_factory=set)  # computed parts that can come to text ("@col" in a row)
    formula_max: set[str] = field(default_factory=set)  # resources whose `max` is a formula

    def with_row(self, columns: dict[str, str], text_columns: set[str]) -> Scope:
        """This scope, inside one row of a table: its columns readable by bare id, as "@col" in reads."""
        return dataclasses.replace(
            self, row_columns=columns, text_valued=self.text_valued | {f"@{c}" for c in text_columns}
        )


class Validator:
    """Collects findings for one parsed package."""

    def __init__(self, package: dict[str, Any]) -> None:
        self.pkg = package
        self.findings: list[Finding] = []
        self.formula_count = 0
        self.option_count = 0
        self.lookups: dict[str, bool] = {}  # lookup id -> has a text result

    # -- reporting ---------------------------------------------------------

    def add(self, kind: type[PackageError], where: Where, key: str, message: str) -> None:
        self.findings.append(Finding(kind, where.crumbs, where.dotted(key), key, message))

    def bad(self, where: Where, key: str, message: str) -> None:
        self.add(InvalidPackageError, where, key, message)

    # -- generic checks ----------------------------------------------------

    def keys(self, obj: dict[str, Any], allowed: set[str], where: Where) -> None:
        for key in obj:
            if key not in allowed:
                self.add(UnknownKeyError, where, key, "The format has no key of this name.")

    def required(self, obj: dict[str, Any], keys: tuple[str, ...], where: Where) -> bool:
        ok = True
        for key in keys:
            if key not in obj:
                self.bad(where, key, "This key is missing.")
                ok = False
        return ok

    def text(self, obj: dict[str, Any], key: str, where: Where, limit: int, *, required: bool = False) -> None:
        value = obj.get(key)
        if value is None:
            if required:
                self.bad(where, key, "This key is missing.")
            return
        if not isinstance(value, str):
            self.bad(where, key, "This must be text.")
        elif len(value) > limit:
            self.add(LimitError, where, key, f"This text can hold at most {limit:,} characters.")
        elif required and not value.strip():
            self.bad(where, key, "This text cannot be blank.")

    def part_id(self, obj: dict[str, Any], where: Where, *, formula_word_ok: bool = False) -> str | None:
        ident = obj.get("id")
        if ident is None:
            self.bad(where, "id", "This key is missing.")
            return None
        if not isinstance(ident, str) or not PART_ID_RE.match(ident):
            self.bad(where, "id", "An id is 1 to 40 lowercase letters, digits and underscores, starting with a letter.")
            return None
        if ident in RESERVED_IDS:
            self.bad(where, "id", f'"{ident}" is kept by CozyVTT for its own use.')
        if ident in FORMULA_WORDS and not formula_word_ok:
            self.bad(where, "id", f'"{ident}" is a word of the formula language and cannot be an id.')
        return ident

    def walk_file(self) -> None:
        """File-wide rules: depth, list and object sizes, forbidden keys, control characters, numbers."""
        values = 0
        stack: list[tuple[Any, tuple[str, ...], int]] = [(self.pkg, (), 1)]
        while stack:
            node, path, depth = stack.pop()
            values += 1
            where = Where((), path[:-1]) if path else Where()
            last = path[-1] if path else "(file)"
            if isinstance(node, dict | list) and depth > MAX_DEPTH:
                self.add(LimitError, where, last, f"Objects and lists sit at most {MAX_DEPTH} levels deep.")
                continue
            if isinstance(node, dict):
                if len(node) > MAX_OBJECT_KEYS:
                    self.add(LimitError, where, last, f"An object can hold at most {MAX_OBJECT_KEYS:,} keys.")
                for key, value in node.items():
                    if key in FORBIDDEN_KEYS or "\\" in key:
                        self.bad(Where((), path), key, "This key is never allowed.")
                    stack.append((value, (*path, key), depth + 1))
            elif isinstance(node, list):
                if len(node) > MAX_LIST_ENTRIES:
                    self.add(LimitError, where, last, f"A list can hold at most {MAX_LIST_ENTRIES:,} entries.")
                stack.extend((value, (*path, str(i)), depth + 1) for i, value in enumerate(node))
            elif isinstance(node, str):
                bad = _invisible(node)
                if bad:
                    self.bad(where, last, f"This text holds an invisible or control character (U+{ord(bad):04X}).")
            elif isinstance(node, int | float) and not isinstance(node, bool) and abs(node) > MAX_PACKAGE_NUMBER:
                self.add(LimitError, where, last, f"A number the package writes is at most {MAX_PACKAGE_NUMBER:,}.")
        if values > MAX_VALUES:
            self.add(LimitError, Where(), "(file)", f"A package holds at most {MAX_VALUES:,} values.")

    # -- top level ---------------------------------------------------------

    def run(self) -> list[Finding]:
        pkg = self.pkg
        top = Where()
        self.walk_file()
        self.keys(pkg, TOP_KEYS, top)
        self.required(pkg, REQUIRED_TOP_KEYS, top)
        if "cozyVttPackage" in pkg and pkg["cozyVttPackage"] != 1:
            self.bad(top, "cozyVttPackage", "This must be 1.")
        self.package_id(pkg.get("id"), top)
        self.text(pkg, "name", top, MAX_NAME_CHARS, required="name" in pkg)
        version = pkg.get("version")
        if version is not None and not (isinstance(version, str) and VERSION_RE.match(version)):
            self.bad(top, "version", "A version is three numbers of up to 5 digits, such as 1.0.0.")
        self.text(pkg, "description", top, MAX_DESCRIPTION_CHARS)
        if "tint" in pkg and pkg["tint"] not in TINTS:
            self.bad(top, "tint", "This must be one of: " + ", ".join(sorted(TINTS)) + ".")
        self.authors(pkg.get("authors"), top.at("authors"))
        self.licence(pkg.get("licence"), top)
        self.dice(pkg.get("dice"), top)
        self.read_lookups(pkg.get("lookups"), top)

        sheet = pkg.get("sheet")
        sheet_scope = Scope()
        sheet_sections: list[dict[str, Any]] = []
        if isinstance(sheet, dict):
            sw = top.at("sheet")
            self.keys(sheet, {"nameField", "sections"}, sw)
            self.required(sheet, ("nameField", "sections"), sw)
            sections = sheet.get("sections")
            if isinstance(sections, list):
                sheet_sections = [s for s in sections if isinstance(s, dict)]
                self.count(sections, 1, MAX_SECTIONS, sw, "sections")
                sheet_scope = self.parts(sections, sw.at("sections"), creature=False)
                self.name_field(sheet.get("nameField"), sheet_sections, sw)
        elif sheet is not None:
            self.bad(top, "sheet", "This must be an object.")

        self.table(pkg.get("table"), sheet_sections, sheet_scope, top)
        self.presets(pkg.get("presets"), sheet_sections, top)
        self.creatures(pkg.get("creatures"), top)

        if self.formula_count > MAX_FORMULAS:
            self.add(LimitError, top, "(package)", f"A package holds at most {MAX_FORMULAS:,} formulas.")
        if self.option_count > MAX_OPTIONS_TOTAL:
            self.add(LimitError, top, "(package)", f"A package holds at most {MAX_OPTIONS_TOTAL:,} options.")
        return self.findings

    def package_id(self, ident: Any, where: Where) -> None:
        if ident is None:
            return
        if not isinstance(ident, str) or not PACKAGE_ID_RE.match(ident):
            self.bad(
                where,
                "id",
                "A package id is 3 to 40 lowercase letters, digits and hyphens, starting with a letter or digit.",
            )
            return
        squashed = ident.replace("-", "").replace("_", "").lower()
        if squashed in {b.replace("_", "").lower() for b in BUILT_IN_SYSTEMS}:
            self.bad(where, "id", "This is the name of a built-in game system.")
        if ident in PACKAGE_ID_WORDS:
            self.bad(where, "id", f'"{ident}" is a word CozyVTT uses for other things.')

    def authors(self, authors: Any, where: Where) -> None:
        if authors is None:
            return
        if not isinstance(authors, list):
            self.bad(Where(), "authors", "This must be a list.")
            return
        if len(authors) > MAX_AUTHORS:
            self.add(LimitError, Where(), "authors", f"This list can hold at most {MAX_AUTHORS} entries.")
        for i, author in enumerate(authors):
            if not isinstance(author, str) or len(author) > MAX_NAME_CHARS:
                self.bad(where, str(i), f"An author is text of at most {MAX_NAME_CHARS} characters.")

    def licence(self, licence: Any, where: Where) -> None:
        if licence is None:
            return
        if not isinstance(licence, dict):
            self.bad(where, "licence", "This must be an object.")
            return
        lw = where.at("licence")
        self.keys(licence, {"name", "notice"}, lw)
        self.text(licence, "name", lw, MAX_NAME_CHARS, required=True)
        self.text(licence, "notice", lw, MAX_NOTICE_CHARS)

    def dice(self, dice: Any, where: Where) -> None:
        if dice is None:
            return
        if not isinstance(dice, dict):
            self.bad(where, "dice", "This must be an object.")
            return
        dw = where.at("dice")
        self.keys(dice, {"check", "advantage"}, dw)
        if "check" in dice and dice["check"] not in CHECKS:
            self.bad(dw, "check", "This must be one of: d100-under, d20-high.")
        if "advantage" in dice and not isinstance(dice["advantage"], bool):
            self.bad(dw, "advantage", "This must be true or false.")

    def read_lookups(self, lookups: Any, where: Where) -> None:
        if lookups is None:
            return
        if not isinstance(lookups, dict):
            self.bad(where, "lookups", "This must be an object.")
            return
        lw = where.at("lookups")
        if len(lookups) > MAX_LOOKUPS:
            self.add(LimitError, where, "lookups", f"A package holds at most {MAX_LOOKUPS} lookups.")
        for ident, entries in lookups.items():
            if not PART_ID_RE.match(ident) or ident in RESERVED_IDS or ident in FORMULA_WORDS:
                self.bad(lw, ident, "This lookup id is not allowed.")
            has_text = False
            if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_LOOKUP_ROWS:
                self.add(LimitError, lw, ident, f"A lookup has 1 to {MAX_LOOKUP_ROWS} rows.")
            rows = entries if isinstance(entries, list) else []
            for i, row in enumerate(rows):
                ok = (
                    isinstance(row, list)
                    and len(row) == 3
                    and all(_is_number(v) for v in row[:2])
                    and (_is_number(row[2]) or isinstance(row[2], str))
                )
                if not ok:
                    self.bad(lw.at(ident), str(i), "A lookup row is [lowest, highest, result].")
                    continue
                if row[0] > row[1]:
                    self.bad(lw.at(ident), str(i), "The lowest number is above the highest.")
                if isinstance(row[2], str):
                    has_text = True
                    if len(row[2]) > MAX_NAME_CHARS:
                        self.add(LimitError, lw.at(ident), str(i), "A lookup's text is at most 200 characters.")
            self.lookups[ident] = has_text

    def count(self, items: list[Any], low: int, high: int, where: Where, key: str) -> None:
        if len(items) < low:
            self.add(LimitError, where, key, f"This list needs at least {low} entr{'y' if low == 1 else 'ies'}.")
        elif len(items) > high:
            self.add(LimitError, where, key, f"This list can hold at most {high:,} entries.")

    # -- sections and fields -------------------------------------------------

    def parts(self, sections: list[Any], where: Where, *, creature: bool) -> Scope:
        """Check a sheet's or a creature's sections and return the names they offer formulas.

        Governing: SPEC-0001 REQ "Offline Validation" — ids unique across sections,
        fields and lookups (both locations named), columns and fixed rows unique per
        table, no column id equal to a part id.
        """
        owners: dict[str, list[tuple[Where, str]]] = {}  # id -> (where, key) of each part that has it
        for ident in self.lookups:
            owners.setdefault(ident, []).append((Where((), ("lookups",)), ident))
        scope = Scope()
        field_total = 0
        tables: list[tuple[dict[str, Any], Where]] = []
        computed: list[tuple[str, str, Where]] = []  # id, formula, where
        resource_max: list[tuple[str, str, Where]] = []  # resource id, formula, where
        rolls: list[tuple[dict[str, Any], Where, str]] = []  # roll, where, key

        for si, section in enumerate(sections):
            sw = where.at(si)
            if not isinstance(section, dict):
                self.bad(sw, "(section)", "A section is an object.")
                continue
            sw = where.into(section, si)
            stype = section.get("type")
            allowed_types = {"group", "table"} if creature else set(SECTION_KEYS)
            if stype not in allowed_types:
                self.bad(sw, "type", "This must be one of: " + ", ".join(sorted(allowed_types)) + ".")
                continue
            allowed = set(SECTION_KEYS[stype]) - ({"gmOnly"} if creature else set())
            self.keys(section, allowed, sw)
            sid = self.part_id(section, sw)
            self.text(section, "title", sw, MAX_NAME_CHARS, required=True)
            if sid:
                owners.setdefault(sid, []).append((sw, "id"))
            if stype == "group":
                fields_ = section.get("fields")
                cols = section.get("columns")
                if cols is not None and (not isinstance(cols, int) or not 1 <= cols <= MAX_GROUP_COLUMNS):
                    self.add(LimitError, sw, "columns", f"A group is laid out in 1 to {MAX_GROUP_COLUMNS} columns.")
                if not isinstance(fields_, list):
                    self.bad(sw, "fields", "This key is missing.")
                    continue
                self.count(fields_, 1, MAX_FIELDS, sw, "fields")
                field_total += len(fields_)
                for fi, fld in enumerate(fields_):
                    if not isinstance(fld, dict):
                        self.bad(sw.at("fields", fi), "(field)", "A field is an object.")
                        continue
                    fw = sw.into(fld, "fields", fi, title_key="label")
                    fid = self.field(fld, fw, creature=creature)
                    if not fid:
                        continue
                    owners.setdefault(fid, []).append((fw, "id"))
                    ftype = fld.get("type")
                    if ftype in {"number", "computed", "boolean"}:
                        scope.numbers[fid] = ftype
                    if ftype == "computed" and isinstance(fld.get("formula"), str):
                        computed.append((fid, fld["formula"], fw))
                    if ftype == "resource":
                        scope.resources[fid] = bool(fld.get("temporary"))
                        if isinstance(fld.get("max"), dict):
                            scope.formula_max.add(fid)
                            resource_max.append((fid, fld["max"].get("formula", ""), fw.at("max")))
                    if isinstance(fld.get("roll"), dict):
                        rolls.append((fld["roll"], fw, "roll"))
            elif stype == "resource":
                scope.resources[sid or "?"] = bool(section.get("temporary"))
                self.resource_keys(section, sw, is_field=False)
                if isinstance(section.get("max"), dict) and sid:
                    scope.formula_max.add(sid)
                    resource_max.append((sid, section["max"].get("formula", ""), sw.at("max")))
            elif stype == "table":
                tables.append((section, sw))
            elif stype == "list" and "checkable" in section and not isinstance(section["checkable"], bool):
                self.bad(sw, "checkable", "This must be true or false.")

        limit = CREATURE_MAX_FIELDS if creature else MAX_FIELDS
        if field_total > limit:
            self.add(LimitError, where, "(fields)", f"At most {limit:,} fields over all groups.")
        if creature and len(sections) > CREATURE_MAX_SECTIONS:
            self.add(LimitError, where, "(sections)", f"A creature has at most {CREATURE_MAX_SECTIONS} sections.")

        for ident, places in owners.items():
            for later_where, later_key in places[1:]:
                first = places[0][0].dotted(places[0][1])
                self.bad(
                    later_where,
                    later_key,
                    f'The id "{ident}" is used more than once: at {first} and at {later_where.dotted(later_key)}.',
                )

        # Table columns need the part ids first, then each table's own checks.
        table_columns: dict[str, tuple[dict[str, str], set[str], Where]] = {}
        for section, sw in tables:
            cols = self.table_section(section, sw, set(owners), creature=creature)
            table_columns[section.get("id", "?")] = (cols, set(), sw)
            if section.get("rows") == "fixed":
                cells: dict[str, str] = {}
                for row in section.get("fixedRows") or []:
                    if isinstance(row, dict):
                        for col_id, col_type in cols.items():
                            cells[f"{row.get('id')}.{col_id}"] = col_type
                scope.fixed_cells[section.get("id", "?")] = cells

        # Formulas: syntax, names, then circles.
        # Text first: fields, then each table's columns, which may pass a field's text on.
        scope.text_valued = self.text_valued(computed)
        for section, _sw in tables:
            tid = section.get("id", "?")
            if tid in table_columns:
                cols, _, tw = table_columns[tid]
                table_columns[tid] = (cols, self.text_columns(section, scope.text_valued), tw)
        # Governing: SPEC-0001 REQ "Offline Validation" — no circles through other formulas.
        # The graph holds computed fields (by id), computed columns ("table@col") and
        # resource maximums given by a formula ("resource#max"), since a formula that
        # reads `resource.maximum` reads that formula.
        graph: dict[str, set[str]] = {}
        for fid, formula, fw in computed:
            graph[fid] = self.formula(formula, fw, "formula", scope)
        for rid, formula, mw in resource_max:
            graph[f"{rid}#max"] = self.formula(formula, mw, "formula", scope, number_needed=True)
        for section, sw in tables:
            tid = section.get("id", "?")
            cols, text_cols, _ = table_columns.get(tid, ({}, set(), sw))
            row_scope = scope.with_row(cols, text_cols)
            for ci, col in enumerate(section.get("columns") or []):
                if isinstance(col, dict) and col.get("type") == "computed" and isinstance(col.get("formula"), str):
                    cw = sw.into(col, "columns", ci, title_key="label")
                    reads = self.formula(col["formula"], cw, "formula", row_scope)
                    graph[f"{tid}@{col.get('id')}"] = {f"{tid}@{r[1:]}" if r.startswith("@") else r for r in reads}
            for key in ("rowRoll", "rowRolls"):
                value = section.get(key)
                entries = [value] if key == "rowRoll" else (value if isinstance(value, list) else [])
                for ri, roll in enumerate(entries):
                    if isinstance(roll, dict):
                        rw = sw.at(key) if key == "rowRoll" else sw.at(key, ri)
                        self.roll(roll, rw, row_scope, creature=creature)
        for roll, fw, key in rolls:
            self.roll(roll, fw.at(key), scope, creature=creature)
        self.circles(graph, where)
        return scope

    def field(self, fld: dict[str, Any], fw: Where, *, creature: bool) -> str | None:
        ftype = fld.get("type")
        allowed_types = CREATURE_FIELD_TYPES if creature else set(FIELD_KEYS)
        if ftype not in allowed_types:
            self.bad(fw, "type", "This must be one of: " + ", ".join(sorted(allowed_types)) + ".")
            return None
        allowed = set(FIELD_KEYS[ftype])
        if creature:
            allowed -= {"gmOnly", "afterRoll"}
        self.keys(fld, allowed, fw)
        fid = self.part_id(fld, fw)
        self.text(fld, "label", fw, MAX_NAME_CHARS, required=True)
        if ftype == "number":
            self.number_bounds(fld, fw)
            self.after_roll(fld, fw, creature=creature)
        elif ftype == "select":
            self.options(fld, fw)
        elif ftype == "computed":
            if not isinstance(fld.get("formula"), str):
                self.bad(fw, "formula", "This key is missing.")
        elif ftype == "resource":
            self.resource_keys(fld, fw, is_field=True)
        return fid

    def after_roll(self, fld: dict[str, Any], fw: Where, *, creature: bool) -> None:
        """Governing: SPEC-0001 REQ "Offline Validation" (afterRoll), REQ "Per-Roll Dice Modifier"."""
        if "afterRoll" not in fld or creature:
            return  # on creatures the key is already an unknown key
        if fld["afterRoll"] != "reset":
            self.bad(fw, "afterRoll", "This must be one of: reset.")
            return
        low, high = fld.get("min"), fld.get("max")
        if "default" not in fld and ((_is_number(low) and low > 0) or (_is_number(high) and high < 0)):
            self.bad(
                fw,
                "afterRoll",
                "This number goes back to 0 after a roll, which is outside its min and max, so it needs a default.",
            )

    def number_bounds(self, obj: dict[str, Any], where: Where) -> None:
        for key in ("min", "max", "default"):
            if key in obj and not _is_number(obj[key]):
                self.bad(where, key, "This must be a number.")
        if "integer" in obj and not isinstance(obj["integer"], bool):
            self.bad(where, "integer", "This must be true or false.")
        low, high, default = obj.get("min"), obj.get("max"), obj.get("default")
        if _is_number(low) and _is_number(high) and low > high:
            self.bad(where, "min", "min is above max.")
        if _is_number(default):
            if (_is_number(low) and default < low) or (_is_number(high) and default > high):
                self.bad(where, "default", "The default is outside min and max.")
            if obj.get("integer", True) and default != int(default):
                self.bad(where, "default", "The default must be a whole number.")

    def options(self, obj: dict[str, Any], where: Where) -> None:
        options = obj.get("options")
        if not isinstance(options, list):
            self.bad(where, "options", "This key is missing.")
            return
        self.count(options, 1, MAX_OPTIONS, where, "options")
        self.option_count += len(options)
        seen: set[str] = set()
        for oi, option in enumerate(options):
            ow = where.at("options", oi)
            if not isinstance(option, dict):
                self.bad(ow, "(option)", "An option is an object with id and label.")
                continue
            self.keys(option, {"id", "label"}, ow)
            oid = self.part_id(option, ow, formula_word_ok=True)
            self.text(option, "label", ow, MAX_NAME_CHARS, required=True)
            if oid in seen:
                self.bad(ow, "id", f'An earlier option of this select has the id "{oid}".')
            if oid:
                seen.add(oid)

    def resource_keys(self, obj: dict[str, Any], where: Where, *, is_field: bool) -> None:
        maximum = obj.get("max")
        if maximum is not None:
            if isinstance(maximum, dict):
                self.keys(maximum, {"formula"}, where.at("max"))
                if not isinstance(maximum.get("formula"), str):
                    self.bad(where.at("max"), "formula", "This key is missing.")
            elif not (isinstance(maximum, int) and not isinstance(maximum, bool) and maximum >= 0):
                self.bad(where, "max", "A maximum is a whole number from 0, or { formula }.")
        for key in ("temporary", "belowZero", "gmOnly"):
            if key in obj and not isinstance(obj[key], bool):
                self.bad(where, key, "This must be true or false.")
        if "starts" in obj and obj["starts"] not in {"full", "empty"}:
            self.bad(where, "starts", "This must be one of: empty, full.")

    def table_section(
        self, section: dict[str, Any], sw: Where, part_ids: set[str], *, creature: bool
    ) -> dict[str, str]:
        """A table's columns, fixed rows and roll keys. Returns column id -> type."""
        rows = section.get("rows")
        if rows not in {"fixed", "free"}:
            self.bad(sw, "rows", "This must be one of: fixed, free.")
        columns = section.get("columns")
        if not isinstance(columns, list):
            self.bad(sw, "columns", "This key is missing.")
            return {}
        max_cols = CREATURE_MAX_COLUMNS if creature else MAX_TABLE_COLUMNS
        self.count(columns, 1, max_cols, sw, "columns")
        cols: dict[str, str] = {}
        label_cols: list[str] = []
        for ci, col in enumerate(columns):
            if not isinstance(col, dict):
                self.bad(sw.at("columns", ci), "(column)", "A column is an object.")
                continue
            cw = sw.into(col, "columns", ci, title_key="label")
            ctype = col.get("type")
            if ctype not in COLUMN_KEYS:
                self.bad(cw, "type", "This must be one of: " + ", ".join(sorted(COLUMN_KEYS)) + ".")
                continue
            self.keys(col, COLUMN_KEYS[ctype], cw)
            cid = self.part_id(col, cw)
            self.text(col, "label", cw, MAX_NAME_CHARS, required=True)
            if not cid:
                continue
            if cid in cols:
                self.bad(cw, "id", f'An earlier column of this table has the id "{cid}".')
            if cid in part_ids:
                self.bad(cw, "id", f'"{cid}" is already the id of a section, field or lookup.')
            cols[cid] = ctype
            if ctype == "label":
                label_cols.append(cid)
            elif ctype == "number":
                self.number_bounds(col, cw)
            elif ctype == "select":
                self.options(col, cw)
            elif ctype == "computed" and not isinstance(col.get("formula"), str):
                self.bad(cw, "formula", "This key is missing.")
        fixed = section.get("fixedRows")
        if rows == "fixed":
            if not label_cols:
                self.bad(sw, "columns", "A table with fixed rows needs at least one label column.")
            if not isinstance(fixed, list):
                self.bad(sw, "fixedRows", "This key is missing.")
                fixed = []
            max_rows = CREATURE_MAX_FIXED_ROWS if creature else MAX_FIXED_ROWS
            self.count(fixed, 1, max_rows, sw, "fixedRows")
            seen: set[str] = set()
            for ri, row in enumerate(fixed):
                rw = sw.at("fixedRows", ri)
                if not isinstance(row, dict):
                    self.bad(rw, "(row)", "A fixed row is an object with id and labels.")
                    continue
                self.keys(row, {"id", "labels"}, rw)
                rid = self.part_id(row, rw)
                if rid in seen:
                    self.bad(rw, "id", f'An earlier fixed row of this table has the id "{rid}".')
                if rid:
                    seen.add(rid)
                labels = row.get("labels")
                if not isinstance(labels, dict) or set(labels) != set(label_cols):
                    self.bad(rw, "labels", "labels holds one text for each label column, and nothing else.")
        elif rows == "free":
            if fixed is not None:
                self.bad(sw, "fixedRows", "A table with free rows has no fixedRows.")
            if label_cols:
                self.bad(sw, "columns", "A table with free rows has no label column.")
        if "rowRoll" in section and "rowRolls" in section:
            self.bad(sw, "rowRolls", "A table has rowRoll or rowRolls, one of the two.")
        roll_list = section.get("rowRolls")
        if roll_list is not None:
            if not isinstance(roll_list, list):
                self.bad(sw, "rowRolls", "This must be a list.")
            else:
                self.count(roll_list, 1, MAX_ROW_ROLLS, sw, "rowRolls")
                labels_seen: set[str] = set()
                for ri, roll in enumerate(roll_list):
                    rw = sw.at("rowRolls", ri)
                    label = roll.get("label") if isinstance(roll, dict) else None
                    if not isinstance(label, str):
                        self.bad(rw, "label", "This key is missing.")
                        continue
                    norm = label.strip().casefold().translate(APOSTROPHES)
                    if norm in labels_seen:
                        self.bad(rw, "label", "An earlier roll of this table has this label.")
                    labels_seen.add(norm)
        return cols

    def text_columns(self, section: dict[str, Any], text_fields: set[str]) -> set[str]:
        """A table's computed columns that can come to text.

        A column can when its formula calls a lookup with text rows, or names a text-valued
        field, or another text-valued column of the same table, passed on (as by `if`).
        """
        formulas = {
            col["id"]: col["formula"]
            for col in section.get("columns") or []
            if isinstance(col, dict)
            and col.get("type") == "computed"
            and isinstance(col.get("id"), str)
            and isinstance(col.get("formula"), str)
        }
        result: set[str] = set()
        changed = True
        while changed:
            changed = False
            for cid, formula in formulas.items():
                if cid in result:
                    continue
                names = _names(formula)
                if any(self.lookups.get(n) for n in _lookup_names(formula)) or names & (text_fields | result):
                    result.add(cid)
                    changed = True
        return result

    def text_valued(self, computed: list[tuple[str, str, Where]]) -> set[str]:
        """Computed fields whose formula can come to text: a lookup with text rows, or such a field, passed on."""
        result: set[str] = set()
        changed = True
        while changed:
            changed = False
            for fid, formula, _ in computed:
                if fid in result:
                    continue
                if any(self.lookups.get(n) for n in _lookup_names(formula)) or (_names(formula) & result):
                    result.add(fid)
                    changed = True
        return result

    # -- rolls ---------------------------------------------------------------

    def roll(self, roll: dict[str, Any], rw: Where, scope: Scope, *, creature: bool) -> None:
        """Governing: SPEC-0001 REQ "Offline Validation" (roll syntax), REQ "Challenge Roll Pools"."""
        self.keys(roll, ROLL_KEYS, rw)
        self.text(roll, "label", rw, MAX_NAME_CHARS)
        dice = roll.get("dice")
        if not isinstance(dice, str):
            self.bad(rw, "dice", "This key is missing.")
            return
        pools = self.dice_text(dice, rw, "dice", scope, creature=creature, sheet_dice_ok=True)
        zero = roll.get("zeroPool")
        if zero is not None:
            if not isinstance(zero, str):
                self.bad(rw, "zeroPool", "This must be text.")
            elif pools is not True:
                self.bad(
                    rw,
                    "zeroPool",
                    "A zeroPool belongs to a roll whose every dice term takes its number of dice from the sheet.",
                )
            else:
                self.dice_text(zero, rw, "zeroPool", scope, creature=creature, sheet_dice_ok=False)
        target = roll.get("target")
        if target is not None:
            if not isinstance(target, str):
                self.bad(rw, "target", "A target is a formula, written as text.")
            else:
                self.formula(target, rw, "target", scope, number_needed=True)

    def dice_text(
        self, text: str, where: Where, key: str, scope: Scope, *, creature: bool, sheet_dice_ok: bool
    ) -> bool | None:
        """Check one dice text. Returns True when every dice term's count comes from the sheet."""
        if len(text) > MAX_DICE_CHARS:
            self.add(LimitError, where, key, f"A dice text is at most {MAX_DICE_CHARS} characters.")
            return None
        for braces in ANY_BRACES_RE.findall(text):
            if not PLACEHOLDER_RE.fullmatch(braces):
                self.bad(where, key, f"{braces} is not a placeholder: write {{id}} or {{id.current}}.")
                return None
        terms: list[tuple[str, re.Match[str]]] = []
        pos, op = 0, ""
        while True:
            m = DICE_TERM_RE.match(text, pos)
            kind = "dice"
            if not m:
                m = NUMBER_TERM_RE.match(text, pos)
                kind = "number"
            if pos == 0:
                lead = re.match(r"\s*", text)
                if lead and lead.end():
                    pos = lead.end()
                    continue
            if not m:
                self.bad(
                    where,
                    key,
                    "A placeholder stands for a whole number: it has an operator or nothing on each side, "
                    "or stands beside the d of a dice term." + f" (at character {pos + 1})",
                )
                return None
            terms.append((op, m))
            self.dice_term(kind, m, op, where, key, scope, creature=creature, sheet_dice_ok=sheet_dice_ok)
            pos = m.end()
            if pos >= len(text.rstrip()):
                break
            if m.re is DICE_TERM_RE and m.group("faces") and text.startswith("-", pos):
                self.bad(
                    where,
                    key,
                    "Faces are listed one by one: a range such as =4-6 is refused. "
                    "To take a number off a count, put spaces around the minus.",
                )
                return None
            o = OPERATOR_RE.match(text, pos)
            if not o:
                if text[pos - 1] == "}" or re.match(r"[^\s+*/-]*\{", text[pos:]):
                    self.bad(
                        where,
                        key,
                        "A placeholder stands for a whole number: it has an operator or nothing on each side, "
                        f"or stands beside the d of a dice term. (at character {pos + 1})",
                    )
                else:
                    self.bad(where, key, f"The dice roller does not read this dice text at character {pos + 1}.")
                return None
            op, pos = o.group(1), o.end()
        fixed_dice = sum(
            int(m.group("count") or 1)
            for _, m in terms
            if m.re is DICE_TERM_RE and not (m.group("count") or "").startswith("{")
        )
        if fixed_dice > MAX_DICE:
            self.add(LimitError, where, key, f"The roller takes at most {MAX_DICE} dice in one roll.")
        dice_terms = [m for _, m in terms if m.re is DICE_TERM_RE]
        return bool(dice_terms) and all((m.group("count") or "").startswith("{") for m in dice_terms)

    def dice_term(
        self,
        kind: str,
        m: re.Match[str],
        op: str,
        where: Where,
        key: str,
        scope: Scope,
        *,
        creature: bool,
        sheet_dice_ok: bool,
    ) -> None:
        divide_msg = (
            "The dice roller does not take this roll with each number of dice at 0 or at 1, "
            "each die size at 1 and every other placeholder at 0."
        )
        if kind == "number":
            if m.group("ph"):
                self.placeholder(m.group("ph"), where, key, scope, creature=creature)
                if op == "/":
                    self.bad(where, key, divide_msg)
            elif int(m.group("num")) > MAX_PLAIN_NUMBER:
                self.add(LimitError, where, key, f"A plain number in a roll is at most {MAX_PLAIN_NUMBER:,}.")
            elif op == "/" and int(m.group("num")) == 0:
                self.bad(where, key, divide_msg)
            return
        count, sides = m.group("count") or "", m.group("sides")
        for part in (count, sides):
            if part.startswith("{"):
                if not sheet_dice_ok:
                    self.bad(where, key, "A zeroPool writes its dice out: no placeholder beside a d.")
                self.placeholder(part, where, key, scope, creature=creature)
        if not sides.startswith("{") and not 1 <= int(sides) <= MAX_DIE_SIDES:
            self.add(LimitError, where, key, f"A die has 1 to {MAX_DIE_SIDES:,} sides.")
        counts = m.group("cmp") or m.group("faces")
        if counts and sides.startswith("{"):
            self.bad(
                where,
                key,
                "A placeholder stands for a whole number: it has an operator or nothing on each side, "
                "or stands beside the d of a dice term.",
            )
        if op == "/" and (counts or count.startswith("{")):
            self.bad(where, key, divide_msg)
        if sides.startswith("{"):
            return
        size = int(sides)
        if m.group("cmp") and not 1 <= int(m.group("cmpn")) <= size:
            self.bad(where, key, f"A count's number is a whole number from 1 to the die's {size} sides.")
        if m.group("faces"):
            faces = [int(f.removesuffix("x2")) for f in m.group("faces").split(",")]
            if len(faces) > MAX_COUNT_FACES:
                self.add(LimitError, where, key, f"A count lists at most {MAX_COUNT_FACES} faces.")
            if len(set(faces)) != len(faces):
                self.bad(where, key, "A count lists each face once.")
            if any(not 1 <= f <= size for f in faces):
                self.bad(where, key, f"A count's faces are whole numbers from 1 to the die's {size} sides.")
        if m.group("keep") and int(m.group("keepn")) < 1:
            self.bad(where, key, "A keep or drop names at least 1 die.")

    def placeholder(self, ph: str, where: Where, key: str, scope: Scope, *, creature: bool) -> None:
        name = ph[1:-1]
        base, _, part = name.partition(".")
        if part:
            if creature or base not in scope.resources:
                self.bad(where, key, f"{ph} names no resource {'of this creature' if creature else 'of the sheet'}.")
            elif part == "temporary" and not scope.resources[base]:
                self.bad(where, key, f'{ph}: the resource "{base}" has no "temporary": true.')
            return
        if scope.row_columns.get(base) in {"number", "computed"}:
            if f"@{base}" in scope.text_valued:
                self.bad(where, key, f"{ph} can come to text; a placeholder needs a number.")
            return
        if scope.numbers.get(base) in {"number", "computed"}:
            if base in scope.text_valued:
                self.bad(where, key, f"{ph} can come to text; a placeholder needs a number.")
            return
        owner = "this creature's own" if creature else "the sheet's"
        self.bad(where, key, f"{ph} names none of {owner} number or computed fields, or a number column of the row.")

    # -- formulas ------------------------------------------------------------

    def formula(self, text: str, where: Where, key: str, scope: Scope, *, number_needed: bool = False) -> set[str]:
        """Check one formula; return the computed parts it reads (for the circle check).

        Governing: SPEC-0001 REQ "Offline Validation" (formulas read no circle) and
        the guide's Formulas section (syntax, names, limits).
        """
        self.formula_count += 1
        if len(text) > MAX_FORMULA_CHARS:
            self.add(LimitError, where, key, f"A formula is at most {MAX_FORMULA_CHARS} characters.")
            return set()
        try:
            tokens = _tokenize(text)
            if len(tokens) > MAX_FORMULA_TOKENS:
                raise FormulaSyntax(f"A formula holds at most {MAX_FORMULA_TOKENS} numbers, names and signs.", 0)
            names, lookups = _Parser(tokens).parse()
        except FormulaSyntax as err:
            self.bad(where, key, f"{err.message} (at character {err.at + 1})")
            return set()
        reads: set[str] = set()
        for lookup in lookups:
            if lookup not in self.lookups:
                self.bad(where, key, f'The package has no lookup "{lookup}".')
        for name in names:
            parts = name.split(".")
            if len(parts) == 1:
                if name in scope.row_columns:
                    ctype = scope.row_columns[name]
                    if ctype not in {"number", "boolean", "computed"}:
                        self.bad(where, key, f'A formula cannot read the {ctype} column "{name}".')
                    elif ctype == "computed":
                        reads.add(f"@{name}")
                elif name in scope.numbers:
                    if scope.numbers[name] == "computed":
                        reads.add(name)
                else:
                    self.bad(where, key, f'"{name}" names no number, checkbox or computed field it can read.')
            elif len(parts) == 2:
                if parts[0] not in scope.resources or parts[1] not in RESOURCE_PARTS:
                    self.bad(where, key, f'"{name}" names no part of a resource.')
                elif parts[1] == "temporary" and not scope.resources[parts[0]]:
                    self.bad(where, key, f'"{name}": the resource has no "temporary": true.')
                elif parts[1] == "maximum" and parts[0] in scope.formula_max:
                    reads.add(f"{parts[0]}#max")
            else:
                cells = scope.fixed_cells.get(parts[0])
                ctype = None if cells is None else cells.get(f"{parts[1]}.{parts[2]}")
                if ctype not in {"number", "boolean"}:
                    self.bad(where, key, f'"{name}" names no number or checkbox cell of a table with fixed rows.')
        if number_needed and (reads & scope.text_valued or any(self.lookups.get(n) for n in lookups)):
            self.bad(where, key, "This formula can come to text, where a number is needed.")
        return reads

    def circles(self, graph: dict[str, set[str]], where: Where) -> None:
        """Report every circle of computed parts reading each other, once."""
        state: dict[str, int] = {}
        reported: set[frozenset[str]] = set()

        def visit(node: str, trail: list[str]) -> None:
            state[node] = 1
            trail.append(node)
            for nxt in sorted(graph.get(node, ())):
                if nxt not in graph:
                    continue
                if state.get(nxt) == 1:
                    loop = trail[trail.index(nxt) :] + [nxt]
                    if frozenset(loop) not in reported:
                        reported.add(frozenset(loop))
                        pretty = " → ".join(n.replace("@", ".").replace("#", ".") for n in loop)
                        self.bad(where, "(formulas)", f"A formula reads its own value: {pretty}.")
                elif state.get(nxt) is None:
                    visit(nxt, trail)
            trail.pop()
            state[node] = 2

        for node in sorted(graph):
            if node not in state:
                visit(node, [])

    # -- table, presets, creatures -------------------------------------------

    def name_field(self, ident: Any, sections: list[dict[str, Any]], where: Where) -> None:
        if ident is None:
            return
        for fld in _all_fields(sections):
            if fld.get("id") == ident:
                if fld.get("type") != "text":
                    self.bad(where, "nameField", "The name field is a text field.")
                if fld.get("gmOnly"):
                    self.bad(where, "nameField", "The name field cannot be gmOnly.")
                return
        self.bad(where, "nameField", f'The sheet has no field "{ident}".')

    def table(self, table: Any, sections: list[dict[str, Any]], scope: Scope, where: Where) -> None:
        if table is None:
            return
        if not isinstance(table, dict):
            self.bad(where, "table", "This must be an object.")
            return
        tw = where.at("table")
        self.keys(table, {"hitPoints", "initiative", "conditions"}, tw)
        hp = table.get("hitPoints")
        if hp is not None and hp not in scope.resources:
            self.bad(tw, "hitPoints", f'The sheet has no resource "{hp}".')
        self.initiative(table.get("initiative"), tw, scope, creature=False)
        conditions = table.get("conditions")
        if conditions is not None:
            if not isinstance(conditions, list):
                self.bad(tw, "conditions", "This must be a list.")
                return
            self.count(conditions, 0, MAX_CONDITIONS, tw, "conditions")
            names: set[str] = set()
            for ci, cond in enumerate(conditions):
                cw = tw.at("conditions", ci)
                if not isinstance(cond, dict):
                    self.bad(cw, "(condition)", "A condition is an object with name and abbreviation.")
                    continue
                self.keys(cond, {"name", "abbreviation"}, cw)
                self.text(cond, "name", cw, 60, required=True)
                self.text(cond, "abbreviation", cw, 4, required=True)
                norm = str(cond.get("name", "")).strip().casefold().translate(APOSTROPHES)
                if norm in names:
                    self.bad(cw, "name", "An earlier condition has this name.")
                names.add(norm)

    def initiative(self, init: Any, where: Where, scope: Scope, *, creature: bool) -> None:
        if init is None:
            return
        iw = where.at("initiative")
        if not isinstance(init, dict) or init.get("kind") not in {"roll", "field", "none"}:
            self.bad(where, "initiative", "initiative is { kind: roll | field | none }.")
            return
        kind = init["kind"]
        self.keys(init, {"kind", {"roll": "expression", "field": "field", "none": "kind"}[kind]}, iw)
        if kind == "roll":
            expression = init.get("expression")
            if not isinstance(expression, str):
                self.bad(iw, "expression", "This key is missing.")
            else:
                self.dice_text(expression, iw, "expression", scope, creature=creature, sheet_dice_ok=True)
        elif kind == "field":
            ident = init.get("field")
            if scope.numbers.get(ident) not in {"number", "computed"}:
                self.bad(iw, "field", f'"{ident}" is no number or computed field.')
            elif ident in scope.text_valued:
                self.bad(iw, "field", f'"{ident}" can come to text; initiative needs a number.')

    def presets(self, presets: Any, sections: list[dict[str, Any]], where: Where) -> None:
        if presets is None:
            return
        if not isinstance(presets, list):
            self.bad(where, "presets", "This must be a list.")
            return
        self.count(presets, 0, MAX_PRESETS, where, "presets")
        parts = {s.get("id"): s for s in sections}
        parts.update({f.get("id"): f for f in _all_fields(sections)})
        seen: set[str] = set()
        for pi, preset in enumerate(presets):
            pw = where.at("presets", pi)
            if not isinstance(preset, dict):
                self.bad(pw, "(preset)", "A preset is an object.")
                continue
            pw = where.into(preset, "presets", pi, title_key="label")
            self.keys(preset, {"name", "label", "description", "data"}, pw)
            name = preset.get("name")
            if not isinstance(name, str) or not PART_ID_RE.match(name) or name in RESERVED_IDS:
                self.bad(pw, "name", "A preset's name is written like any other id.")
            elif name in seen:
                self.bad(pw, "name", f'An earlier preset is named "{name}".')
            else:
                seen.add(name)
            self.text(preset, "label", pw, MAX_NAME_CHARS, required=True)
            self.text(preset, "description", pw, MAX_DESCRIPTION_CHARS)
            data = preset.get("data")
            if not isinstance(data, dict):
                self.bad(pw, "data", "This key is missing.")
                continue
            dw = pw.at("data")
            for key, value in data.items():
                if key == "themeColor":
                    if not (isinstance(value, str) and COLOUR_RE.match(value)):
                        self.bad(dw, key, "A colour is written like #336699.")
                    continue
                part = parts.get(key)
                if part is None or part.get("type") == "group":
                    self.bad(dw, key, "This is no part of the sheet.")
                elif part.get("type") == "computed":
                    self.bad(dw, key, "A computed field is worked out, and a preset cannot give it a value.")
                elif part.get("gmOnly"):
                    self.bad(dw, key, "A preset cannot set a part marked gmOnly.")
                elif part.get("type") == "number" and not _number_fits(part, value):
                    self.bad(dw, key, "This is not a number the field takes.")
                elif part.get("type") == "select" and value not in _option_ids(part):
                    self.bad(dw, key, "This is not one of the select's option ids.")

    def creatures(self, creatures: Any, where: Where) -> None:
        if creatures is None:
            return
        if not isinstance(creatures, dict):
            self.bad(where, "creatures", "This must be an object.")
            return
        cw = where.at("creatures")
        self.keys(creatures, {"sections", "hitPoints", "initiative", "texts"}, cw)
        sections = creatures.get("sections")
        if not isinstance(sections, list):
            self.bad(cw, "sections", "This key is missing.")
            return
        self.count(sections, 1, CREATURE_MAX_SECTIONS, cw, "sections")
        scope = self.parts(sections, cw.at("sections"), creature=True)
        hp = creatures.get("hitPoints")
        if hp is not None:
            hw = cw.at("hitPoints")
            if not isinstance(hp, dict):
                self.bad(cw, "hitPoints", "This must be an object.")
            else:
                self.keys(hp, {"label", "max"}, hw)
                self.text(hp, "label", hw, MAX_NAME_CHARS)
                maximum = hp.get("max")
                if isinstance(maximum, dict):
                    self.keys(maximum, {"formula"}, hw.at("max"))
                    if isinstance(maximum.get("formula"), str):
                        self.formula(maximum["formula"], hw.at("max"), "formula", scope, number_needed=True)
                elif maximum is not None and not (
                    isinstance(maximum, int) and not isinstance(maximum, bool) and 1 <= maximum <= CREATURE_MAX_HP
                ):
                    self.bad(hw, "max", f"A creature's maximum is a whole number from 1 to {CREATURE_MAX_HP:,}.")
        self.initiative(creatures.get("initiative"), cw, scope, creature=True)
        texts = creatures.get("texts")
        if texts is not None:
            if not isinstance(texts, list):
                self.bad(cw, "texts", "This must be a list.")
                return
            self.count(texts, 0, CREATURE_MAX_TEXTS, cw, "texts")
            named: set[str] = set()
            for ti, entry in enumerate(texts):
                tw = cw.at("texts", ti)
                if not isinstance(entry, dict):
                    self.bad(tw, "(text)", "Each entry is { list, title }.")
                    continue
                self.keys(entry, {"list", "title"}, tw)
                self.text(entry, "title", tw, MAX_NAME_CHARS, required=True)
                lst = entry.get("list")
                if lst not in TEXT_LISTS:
                    self.bad(tw, "list", "This must be one of: " + ", ".join(sorted(TEXT_LISTS)) + ".")
                elif lst in named:
                    self.bad(tw, "list", "Each list is named once.")
                else:
                    named.add(lst)


# ---------------------------------------------------------------------------
# Formula language
# ---------------------------------------------------------------------------


class FormulaSyntax(Exception):  # noqa: N818 - internal control flow, always converted to a Finding
    def __init__(self, message: str, at: int) -> None:
        super().__init__(message)
        self.message = message
        self.at = at


TOKEN_RE = re.compile(
    r"\s*(?:(?P<num>\d+(?:\.\d+)?)|(?P<name>[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)*)"
    r"|(?P<op><=|>=|==|!=|[-+*/%<>(),])|(?P<bad>\S))"
)
COMPARISONS = {"<", "<=", ">", ">=", "==", "!="}


def _tokenize(text: str) -> list[tuple[str, str, int]]:
    tokens: list[tuple[str, str, int]] = []
    pos = 0
    while pos < len(text):
        m = TOKEN_RE.match(text, pos)
        if not m or m.end() == pos:
            break
        kind = m.lastgroup or "bad"
        value = m.group(kind)
        at = m.start(kind)
        if kind == "bad":
            if value == "=":
                raise FormulaSyntax("A single = is not part of a formula; == compares.", at)
            if value in "\"'":
                raise FormulaSyntax("A formula holds no text; text comes only from a lookup.", at)
            raise FormulaSyntax(f"A formula cannot hold {value!r}.", at)
        if kind == "name" and value != value.lower():
            raise FormulaSyntax(f'Names are written in lowercase, exactly as the ids are: "{value}".', at)
        tokens.append((kind, value, at))
        pos = m.end()
    return tokens


class _Parser:
    """Recursive-descent parser for the guide's formula grammar; collects the names a formula reads."""

    def __init__(self, tokens: list[tuple[str, str, int]]) -> None:
        self.tokens = tokens
        self.i = 0
        self.depth = 0
        self.names: set[str] = set()
        self.lookups: set[str] = set()

    def parse(self) -> tuple[set[str], set[str]]:
        if not self.tokens:
            raise FormulaSyntax("The formula is empty.", 0)
        self.expr_or()
        if self.i < len(self.tokens):
            raise FormulaSyntax(f"Unexpected {self.tokens[self.i][1]!r}.", self.tokens[self.i][2])
        return self.names, self.lookups

    def peek(self) -> tuple[str, str, int] | None:
        return self.tokens[self.i] if self.i < len(self.tokens) else None

    def at(self) -> int:
        tok = self.peek()
        return tok[2] if tok else (self.tokens[-1][2] + len(self.tokens[-1][1]) if self.tokens else 0)

    def take(self, value: str) -> bool:
        tok = self.peek()
        if tok and tok[1] == value and tok[0] in {"op", "name"}:
            self.i += 1
            return True
        return False

    def expect(self, value: str) -> None:
        if not self.take(value):
            raise FormulaSyntax(f"Expected {value!r}.", self.at())

    def nest(self) -> None:
        self.depth += 1
        if self.depth > MAX_FORMULA_DEPTH:
            raise FormulaSyntax(f"A formula nests at most {MAX_FORMULA_DEPTH} deep.", self.at())

    def expr_or(self) -> None:
        self.expr_and()
        while self.take("or"):
            self.expr_and()

    def expr_and(self) -> None:
        self.expr_not()
        while self.take("and"):
            self.expr_not()

    def expr_not(self) -> None:
        if self.take("not"):
            self.nest()
            self.expr_not()
            self.depth -= 1
            return
        self.comparison()

    def comparison(self) -> None:
        self.additive()
        tok = self.peek()
        if tok and tok[1] in COMPARISONS:
            self.i += 1
            self.additive()
            tok = self.peek()
            if tok and tok[1] in COMPARISONS:
                raise FormulaSyntax("Comparisons do not chain: write a < b and b < c.", tok[2])

    def additive(self) -> None:
        self.term()
        while (tok := self.peek()) and tok[1] in {"+", "-"}:
            self.i += 1
            self.term()

    def term(self) -> None:
        self.unary()
        while (tok := self.peek()) and tok[1] in {"*", "/", "%"}:
            self.i += 1
            self.unary()

    def unary(self) -> None:
        if self.take("-"):
            self.nest()
            self.unary()
            self.depth -= 1
            return
        self.primary()

    def primary(self) -> None:
        tok = self.peek()
        if tok is None:
            raise FormulaSyntax("The formula ends too soon.", self.at())
        kind, value, at = tok
        if kind == "num":
            self.i += 1
            return
        if value == "(":
            self.i += 1
            self.nest()
            self.expr_or()
            self.expect(")")
            self.depth -= 1
            return
        if kind == "name" and value not in FORMULA_WORDS:
            self.i += 1
            nxt = self.peek()
            if nxt and nxt[1] == "(" and value in FUNCTIONS:
                self.call(value, at)
            elif nxt and nxt[1] == "(":
                raise FormulaSyntax(f'"{value}" is no function of the formula language.', at)
            else:
                self.names.add(value)
            return
        raise FormulaSyntax(f"Unexpected {value!r}.", at)

    def call(self, name: str, at: int) -> None:
        self.expect("(")
        self.nest()
        args = 0
        if name == "lookup":
            tok = self.peek()
            if not tok or tok[0] != "name" or "." in tok[1]:
                raise FormulaSyntax("lookup(table, a) names a lookup first.", self.at())
            self.lookups.add(tok[1])
            self.i += 1
            args = 1
            self.expect(",")
        if not self.take(")"):
            while True:
                self.expr_or()
                args += 1
                if self.take(")"):
                    break
                self.expect(",")
        self.depth -= 1
        wanted = {"if": (3, 3), "floor": (1, 1), "ceil": (1, 1), "round": (1, 1), "abs": (1, 1)}
        wanted |= {"clamp": (3, 3), "lookup": (2, 2), "min": (2, 99), "max": (2, 99)}
        low, high = wanted[name]
        if not low <= args <= high:
            raise FormulaSyntax(f"{name}() takes {low if low == high else f'{low} or more'} values.", at)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _number_fits(part: dict[str, Any], value: Any) -> bool:
    low, high = part.get("min"), part.get("max")
    if not _is_number(value):
        return False
    return not ((_is_number(low) and value < low) or (_is_number(high) and value > high))


def _option_ids(part: dict[str, Any]) -> set[Any]:
    return {o.get("id") for o in part.get("options") or [] if isinstance(o, dict)}


def _invisible(text: str) -> str | None:
    """The first control or invisible character the guide refuses, if any."""
    for ch in text:
        if ch in "\n\t" or ch in "‌‍":  # line breaks, tabs and the two joiners are allowed
            continue
        cat = unicodedata.category(ch)
        if cat in {"Cc", "Cf", "Zl", "Zp"}:
            return ch
    return None


def _all_fields(sections: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    for section in sections:
        if section.get("type") == "group":
            yield from (f for f in section.get("fields") or [] if isinstance(f, dict))


def _lookup_names(formula: str) -> set[str]:
    return set(re.findall(r"\blookup\(\s*([a-z][a-z0-9_]*)", formula or ""))


def _names(formula: str) -> set[str]:
    try:
        return _Parser(_tokenize(formula)).parse()[0]
    except FormulaSyntax:
        return set()


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------


def validate_package(package: dict[str, Any]) -> list[Finding]:
    """Every finding for one parsed package, in the order the checks meet them."""
    return Validator(package).run()


def validate_file(path: Path) -> list[Finding]:
    """Load and check one file. An unreadable file is a single finding, never an exception to the caller."""
    try:
        package = load_package(path)
    except UnreadableJSONError as err:
        return [Finding(UnreadableJSONError, (), "(file)", "(file)", str(err))]
    return validate_package(package)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check CozyVTT game-system packages offline.")
    parser.add_argument("files", nargs="+", type=Path, help="package JSON files")
    parser.add_argument("-q", "--quiet", action="store_true", help="print findings only, no per-file summary")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING if args.quiet else logging.INFO, format="%(message)s", stream=sys.stderr)

    failed = 0
    for path in args.files:
        findings = validate_file(path)
        for finding in findings:
            # Governing: SPEC-0001 REQ "Error Handling Standards" — structured logging:
            # the finding's fields travel as key-value `extra`, not interpolated text.
            log.error(
                "%s: %s",
                path,
                finding.render(),
                extra={
                    "package": str(path),
                    "kind": finding.kind.__name__,
                    "path": finding.path,
                    "key": finding.key,
                },
            )
        if findings:
            failed += 1
            log.info("%s: %d finding%s", path, len(findings), "" if len(findings) == 1 else "s")
        else:
            log.info("%s: ok", path)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
