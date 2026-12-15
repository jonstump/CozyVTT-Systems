"""Tests for tools/validate.py.

Each test starts from the real P&P package (a known-good file) and breaks one
rule, so a check that silently stopped firing would show here.

Governing: SPEC-0001 REQ "Offline Validation" (its three scenarios are the first
three tests), SPEC-0001 REQ "Error Handling Standards".
"""

import copy
import io
import json
import logging
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

import validate

PACKAGE = Path(__file__).resolve().parent.parent / "packages" / "prowlers-and-paragons.json"


def load() -> dict:
    return json.loads(PACKAGE.read_text(encoding="utf-8"))


def section(pkg: dict, ident: str) -> dict:
    return next(s for s in pkg["sheet"]["sections"] if s["id"] == ident)


def creature_section(pkg: dict, ident: str) -> dict:
    return next(s for s in pkg["creatures"]["sections"] if s["id"] == ident)


def field(pkg: dict, ident: str) -> dict:
    for s in pkg["sheet"]["sections"]:
        for f in s.get("fields", []):
            if f["id"] == ident:
                return f
    raise KeyError(ident)


class ValidatorCase(unittest.TestCase):
    def setUp(self) -> None:
        self.pkg = load()

    def findings(self, pkg: dict | None = None) -> list[validate.Finding]:
        return validate.validate_package(pkg if pkg is not None else self.pkg)

    def assertFinds(self, text: str, kind: type[validate.PackageError] | None = None) -> validate.Finding:  # noqa: N802
        found = self.findings()
        for finding in found:
            if text in finding.render() and (kind is None or finding.kind is kind):
                return finding
        self.fail(f"no finding containing {text!r}; got:\n" + "\n".join(f.render() for f in found))

    def write(self, text: str) -> Path:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "package.json"
        path.write_text(text, encoding="utf-8")
        return path


class SpecScenarios(ValidatorCase):
    """The three scenarios of SPEC-0001 REQ "Offline Validation"."""

    def test_valid_package_passes(self) -> None:
        self.assertEqual(self.findings(), [])
        with redirect_stderr(io.StringIO()):
            self.assertEqual(validate.main(["-q", str(PACKAGE)]), 0)

    def test_duplicate_field_id_names_both_locations(self) -> None:
        field(self.pkg, "dice_mod")["id"] = "difficulty"
        finding = self.assertFinds('The id "difficulty" is used more than once', validate.InvalidPackageError)
        self.assertIn("sheet.sections.3.fields.0", finding.message)
        self.assertIn("sheet.sections.3.fields.1", finding.message)
        path = self.write(json.dumps(self.pkg))
        with redirect_stderr(io.StringIO()):
            self.assertEqual(validate.main(["-q", str(path)]), 1)

    def test_broken_json_reports_line_and_column(self) -> None:
        text = PACKAGE.read_text(encoding="utf-8").replace('"name": "Prowlers', '"name" "Prowlers', 1)
        path = self.write(text)
        with self.assertRaises(validate.UnreadableJSONError) as caught:
            validate.load_package(path)
        message = str(caught.exception)
        self.assertRegex(message, r"line \d+: column \d+")
        self.assertIn(str(path), message)
        self.assertIsInstance(caught.exception.__cause__, json.JSONDecodeError)
        with redirect_stderr(io.StringIO()):
            self.assertEqual(validate.main(["-q", str(path)]), 1)


class FileRules(ValidatorCase):
    def test_duplicate_key_is_unreadable(self) -> None:
        path = self.write('{"id": "a-b-c", "id": "x-y-z"}')
        findings = validate.validate_file(path)
        self.assertEqual(findings[0].kind, validate.UnreadableJSONError)
        self.assertIn('"id" twice', findings[0].message)

    def test_list_is_not_a_package(self) -> None:
        findings = validate.validate_file(self.write("[]"))
        self.assertIn("not one JSON object", findings[0].message)

    def test_non_finite_number(self) -> None:
        findings = validate.validate_file(self.write('{"cozyVttPackage": NaN}'))
        self.assertIs(findings[0].kind, validate.UnreadableJSONError)

    def test_missing_file_is_wrapped_with_context(self) -> None:
        findings = validate.validate_file(Path("no/such/package.json"))
        self.assertIn("failed to read package: no/such/package.json", findings[0].message)

    def test_invisible_character(self) -> None:
        self.pkg["description"] += "\u200b"
        self.assertFinds("invisible or control character (U+200B)")

    def test_forbidden_key(self) -> None:
        self.pkg["licence"]["__proto__"] = 1
        self.assertFinds("This key is never allowed.")


class TopLevel(ValidatorCase):
    def test_unknown_top_level_key(self) -> None:
        self.pkg["notes"] = "x"
        finding = self.assertFinds("notes: The format has no key of this name.", validate.UnknownKeyError)
        self.assertEqual(finding.path, "notes")

    def test_unknown_key_deep(self) -> None:
        field(self.pkg, "difficulty")["Label"] = "oops"
        finding = self.assertFinds("Label: The format has no key of this name.", validate.UnknownKeyError)
        self.assertEqual(finding.path, "sheet.sections.3.fields.1.Label")

    def test_required_keys(self) -> None:
        for key in validate.REQUIRED_TOP_KEYS:
            with self.subTest(key=key):
                pkg = copy.deepcopy(self.pkg)
                del pkg[key]
                self.assertTrue(any(f.path == key and "missing" in f.message for f in self.findings(pkg)))

    def test_package_id_rules(self) -> None:
        for bad in ("ab", "Prowlers", "-pp", "fifth-edition", "horror_d100", "preview"):
            with self.subTest(id=bad):
                pkg = copy.deepcopy(self.pkg)
                pkg["id"] = bad
                self.assertTrue(any(f.path == "id" for f in self.findings(pkg)), bad)

    def test_version(self) -> None:
        self.pkg["version"] = "1.0"
        self.assertFinds("A version is three numbers")


class Ids(ValidatorCase):
    def test_reserved_id(self) -> None:
        field(self.pkg, "difficulty")["id"] = "converted"
        self.assertFinds('"converted" is kept by CozyVTT')

    def test_formula_word_id(self) -> None:
        section(self.pkg, "perks")["id"] = "not"
        self.assertFinds('"not" is a word of the formula language')

    def test_section_and_lookup_collide(self) -> None:
        section(self.pkg, "perks")["id"] = "quick_reference"
        self.assertFinds('The id "quick_reference" is used more than once')

    def test_column_id_equal_to_field(self) -> None:
        section(self.pkg, "gear")["columns"][0]["id"] = "edge"
        self.assertFinds('"edge" is already the id of a section, field or lookup.')

    def test_duplicate_column(self) -> None:
        cols = section(self.pkg, "gear")["columns"]
        cols[1]["id"] = cols[0]["id"]
        self.assertFinds("An earlier column of this table has the id")

    def test_duplicate_fixed_row(self) -> None:
        rows = section(self.pkg, "abilities")["fixedRows"]
        rows[1]["id"] = rows[0]["id"]
        self.assertFinds("An earlier fixed row of this table has the id")

    def test_creature_ids_may_repeat_sheet_ids(self) -> None:
        # The creature's `edge` beside the sheet's `edge` is allowed: the two are kept apart.
        self.assertEqual(self.findings(), [])

    def test_creature_id_may_not_be_a_lookup(self) -> None:
        creature_section(self.pkg, "minions")["id"] = "quick_reference"
        self.assertFinds('The id "quick_reference" is used more than once')


class Limits(ValidatorCase):
    def test_too_many_sections(self) -> None:
        base = section(self.pkg, "perks")
        self.pkg["sheet"]["sections"] += [dict(base, id=f"extra_{i}") for i in range(100)]
        self.assertFinds("This list can hold at most 100 entries.", validate.LimitError)

    def test_row_rolls_bounds(self) -> None:
        gear = section(self.pkg, "gear")
        roll = gear.pop("rowRoll")
        gear["rowRolls"] = [dict(roll, label=f"Roll {i}") for i in range(7)]
        self.assertFinds("This list can hold at most 6 entries.", validate.LimitError)
        gear["rowRolls"] = []
        self.assertFinds("This list needs at least 1 entry.", validate.LimitError)

    def test_formula_length(self) -> None:
        field(self.pkg, "edge")["formula"] = "1 + " * 130 + "1"
        self.assertFinds("A formula is at most 500 characters.", validate.LimitError)

    def test_formula_count(self) -> None:
        group = section(self.pkg, "derived")
        group["fields"] += [{"id": f"c{i}", "label": "C", "type": "computed", "formula": "1"} for i in range(2000)]
        self.assertFinds("A package holds at most 2,000 formulas.", validate.LimitError)

    def test_creature_columns(self) -> None:
        cols = creature_section(self.pkg, "powers")["columns"]
        cols += [{"id": f"x{i}", "label": "X", "type": "text"} for i in range(11 - len(cols))]
        self.assertFinds("This list can hold at most 10 entries.", validate.LimitError)

    def test_creature_fields(self) -> None:
        group = creature_section(self.pkg, "talents")
        group["fields"] += [{"id": f"t{i}", "label": "T", "type": "number"} for i in range(200)]
        self.assertFinds("At most 200 fields over all groups.", validate.LimitError)


class Rolls(ValidatorCase):
    def test_both_row_roll_keys(self) -> None:
        gear = section(self.pkg, "gear")
        gear["rowRolls"] = [dict(gear["rowRoll"], label="Use")]
        self.assertFinds("A table has rowRoll or rowRolls, one of the two.")

    def test_row_rolls_need_unique_labels(self) -> None:
        gear = section(self.pkg, "gear")
        roll = gear.pop("rowRoll")
        gear["rowRolls"] = [dict(roll, label="Use"), dict(roll, label=" use ")]
        self.assertFinds("An earlier roll of this table has this label.")

    def test_malformed_placeholder(self) -> None:
        section(self.pkg, "abilities")["rowRoll"]["dice"] = "{Pool}d6=2,4,6x2"
        self.assertFinds("{Pool} is not a placeholder")

    def test_placeholder_against_d(self) -> None:
        section(self.pkg, "abilities")["rowRoll"]["dice"] = "2{pool}d6"
        self.assertFinds("A placeholder stands for a whole number")

    def test_placeholder_inside_count(self) -> None:
        section(self.pkg, "abilities")["rowRoll"]["dice"] = "{pool}d6>={pool}"
        self.assertFinds("A placeholder stands for a whole number")

    def test_count_with_sheet_die_size(self) -> None:
        section(self.pkg, "abilities")["rowRoll"]["dice"] = "1d{pool}>=5"
        self.assertFinds("A placeholder stands for a whole number")

    def test_count_faces(self) -> None:
        section(self.pkg, "abilities")["rowRoll"]["dice"] = "{pool}d6=2,4,7x2"
        self.assertFinds("faces are whole numbers from 1 to the die's 6 sides")
        section(self.pkg, "abilities")["rowRoll"]["dice"] = "{pool}d6=2,2"
        self.assertFinds("A count lists each face once.")

    def test_count_range_is_refused(self) -> None:
        section(self.pkg, "abilities")["rowRoll"]["dice"] = "{pool}d6=4-6"
        self.assertFinds("a range such as =4-6 is refused")
        section(self.pkg, "abilities")["rowRoll"]["dice"] = "{pool}d6=4,5,6 - 1"
        self.assertEqual(self.findings(), [])

    def test_divide_by_pool(self) -> None:
        section(self.pkg, "abilities")["rowRoll"]["dice"] = "1d20 / {pool}d6"
        self.assertFinds("The dice roller does not take this roll")

    def test_unknown_placeholder(self) -> None:
        section(self.pkg, "abilities")["rowRoll"]["dice"] = "{nope}d6"
        self.assertFinds("{nope} names none of the sheet's number or computed fields")

    def test_creature_placeholder_reads_only_its_own(self) -> None:
        creature_section(self.pkg, "powers")["rowRoll"]["dice"] = "{dice_mod}d6"
        self.assertFinds("{dice_mod} names none of this creature's own")

    def test_zero_pool_needs_sheet_pool(self) -> None:
        roll = section(self.pkg, "abilities")["rowRoll"]
        roll["dice"] = "1d20 + {pool}"
        roll["zeroPool"] = "2d6kl1"
        self.assertFinds("A zeroPool belongs to a roll whose every dice term")

    def test_target_formula_checked(self) -> None:
        section(self.pkg, "abilities")["rowRoll"]["target"] = "difficulty +"
        self.assertFinds("The formula ends too soon.")

    def test_column_passing_on_text_is_no_placeholder(self) -> None:
        abilities = section(self.pkg, "abilities")
        abilities["columns"].append({"id": "txt", "label": "T", "type": "computed", "formula": "qr_thresholds"})
        abilities["rowRoll"]["dice"] = "{txt}d6"
        self.assertFinds("{txt} can come to text")

    def test_column_passing_on_a_text_column(self) -> None:
        abilities = section(self.pkg, "abilities")
        abilities["columns"] += [
            {"id": "txt", "label": "T", "type": "computed", "formula": "lookup(quick_reference, 1)"},
            {"id": "txt2", "label": "T2", "type": "computed", "formula": "if(rating > 0, txt, txt)"},
        ]
        abilities["rowRoll"]["target"] = "txt2"
        self.assertFinds("can come to text, where a number is needed")

    def test_text_columns_stay_in_their_table(self) -> None:
        # A text column named `txt` in Talents says nothing about Abilities' own number column `txt`.
        section(self.pkg, "talents")["columns"].append(
            {"id": "txt", "label": "T", "type": "computed", "formula": "qr_thresholds"}
        )
        abilities = section(self.pkg, "abilities")
        abilities["columns"].append({"id": "txt", "label": "T", "type": "computed", "formula": "rating"})
        abilities["rowRoll"]["dice"] = "{txt}d6"
        self.assertEqual(self.findings(), [])

    def test_target_cannot_be_text(self) -> None:
        section(self.pkg, "abilities")["rowRoll"]["target"] = "qr_thresholds"
        self.assertFinds("can come to text, where a number is needed")


class AfterRoll(ValidatorCase):
    def test_only_reset(self) -> None:
        field(self.pkg, "dice_mod")["afterRoll"] = "keep"
        self.assertFinds("This must be one of: reset.")

    def test_only_on_number_fields(self) -> None:
        field(self.pkg, "edge")["afterRoll"] = "reset"
        self.assertFinds("afterRoll: The format has no key of this name.", validate.UnknownKeyError)

    def test_not_in_creatures(self) -> None:
        creature_section(self.pkg, "minions")["fields"][0]["afterRoll"] = "reset"
        self.assertFinds("afterRoll: The format has no key of this name.", validate.UnknownKeyError)

    def test_needs_default_when_zero_is_out_of_bounds(self) -> None:
        mod = field(self.pkg, "dice_mod")
        del mod["default"]
        mod["min"] = 1
        self.assertFinds("so it needs a default")


class Formulas(ValidatorCase):
    def test_self_reference_through_other_formulas(self) -> None:
        group = section(self.pkg, "derived")
        group["fields"] += [
            {"id": "loop_a", "label": "A", "type": "computed", "formula": "loop_b + 1"},
            {"id": "loop_b", "label": "B", "type": "computed", "formula": "loop_c + 1"},
            {"id": "loop_c", "label": "C", "type": "computed", "formula": "loop_a + 1"},
        ]
        finding = self.assertFinds("A formula reads its own value")
        self.assertIn("loop_a → loop_b → loop_c → loop_a", finding.message)

    def test_column_circle(self) -> None:
        cols = section(self.pkg, "abilities")["columns"]
        cols.append({"id": "echo", "label": "Echo", "type": "computed", "formula": "pool"})
        pool = next(c for c in cols if c["id"] == "pool")
        pool["formula"] = "echo + 1"
        finding = self.assertFinds("A formula reads its own value")
        self.assertIn("abilities.pool", finding.message)
        self.assertIn("abilities.echo", finding.message)

    def test_circle_through_a_resource_maximum(self) -> None:
        section(self.pkg, "derived")["fields"].append(
            {"id": "hp_echo", "label": "E", "type": "computed", "formula": "health.maximum"}
        )
        section(self.pkg, "health")["max"] = {"formula": "hp_echo + 1"}
        finding = self.assertFinds("A formula reads its own value")
        self.assertIn("health.max", finding.message)
        self.assertIn("hp_echo", finding.message)

    def test_reading_a_resource_maximum_is_not_a_circle(self) -> None:
        # Reading `health.maximum` from outside its own formula is fine; Health's
        # real max reads the Abilities, not this field.
        section(self.pkg, "derived")["fields"].append(
            {"id": "half_health", "label": "H", "type": "computed", "formula": "floor(health.maximum / 2)"}
        )
        self.assertEqual(self.findings(), [])

    def test_syntax(self) -> None:
        cases = {
            "perception = 1": "A single = is not part of a formula",
            "1 < perception < 9": "Comparisons do not chain",
            "Perception + 1": "Names are written in lowercase",
            "sqrt(perception)": "is no function",
            "if(1, 2)": "if() takes 3 values",
            "'high'": "A formula holds no text",
        }
        for formula, message in cases.items():
            with self.subTest(formula=formula):
                field(self.pkg, "edge")["formula"] = formula
                self.assertFinds(message)

    def test_unknown_name_and_lookup(self) -> None:
        field(self.pkg, "edge")["formula"] = "grit + lookup(nowhere, 1)"
        self.assertFinds('"grit" names no number')
        self.assertFinds('The package has no lookup "nowhere"')

    def test_creature_formula_cannot_read_sheet(self) -> None:
        self.pkg["creatures"]["hitPoints"]["max"]["formula"] = "dice_mod + 1"
        self.assertFinds('"dice_mod" names no number')


class Reporting(ValidatorCase):
    def test_finding_names_section_field_and_key(self) -> None:
        """SPEC-0001 REQ "Error Handling Standards" scenario: findings name their place."""
        field(self.pkg, "dice_mod")["afterRoll"] = "keep"
        finding = self.assertFinds("This must be one of: reset.")
        first, second = finding.render().splitlines()
        self.assertEqual(
            first, "The roll (the_roll) › Dice modifier (dice_mod) › afterRoll: This must be one of: reset."
        )
        self.assertEqual(second, "Path: sheet.sections.3.fields.0.afterRoll")

    def test_findings_are_logged_with_structured_fields(self) -> None:
        self.pkg["notes"] = "x"
        path = self.write(json.dumps(self.pkg))
        with self.assertLogs("validate", level=logging.ERROR) as logs, redirect_stderr(io.StringIO()):
            self.assertEqual(validate.main(["-q", str(path)]), 1)
        record = logs.records[0]
        self.assertEqual(record.kind, "UnknownKeyError")
        self.assertEqual(record.path, "notes")
        self.assertEqual(record.key, "notes")


if __name__ == "__main__":
    unittest.main()
