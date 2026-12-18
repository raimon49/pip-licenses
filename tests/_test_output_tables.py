# tests._test_output_tables
#
# MIT License
#
# Copyright (c) 2026 Mariano Rama (tests._test_output_tables)
# Copyright (c) 2026-2027 Mr. Walls (pip-licenses)
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
#


"""Unit tests for piplicenses.output.tables.

Tests for `create_licenses_table` field helpers (GHI #474) and
`create_summary_table` column order.

The field helpers are internal (not part of `__all__`), so they are
imported explicitly here for unit testing.
"""

import json
from itertools import permutations
from typing import Any, Union, cast

# now import patch from unittest
from unittest.mock import patch

# now import test fixtures
import piplicenses.output
from piplicenses import FIELDS_TO_METADATA_KEYS, LICENSE_UNKNOWN

# TODO: minor refactor -- should not need create_parser here
from piplicenses.cli import Configuration, create_parser

# from PR 495 -- TODO: eventual apply single responsibility principle
from piplicenses.cli.pseudo_choices import (
    FormatArg,
    FromArg,
    OrderArg,
    get_value_from_enum,
    value_to_enum_key,
)
from piplicenses.output import create_output_string, get_output_fields
from piplicenses.output._html_helpers import wrap_ul
from piplicenses.output.tables import (
    _LICENSE_SOURCE_FIELD_FORMATTERS,
    _format_dynamic_field_value,
    _format_field,
    _format_legacy_license_scalar_field,
    _format_license_classifier_field,
    _format_license_expression_field,
    _format_license_field,
    _format_license_metadata_field,
    _format_mapped_metadata_field,
    _format_package_attribute_field,
    _is_legacy_license_scalar_field,
    _is_package_attribute_field,
)

from . import unittest

# The module whose __version__ decides if the legacy v6.0 branch is active
_TABLES_VERSION = "piplicenses.output.tables.__version__"


class CreateLicensesTableHelperTests(unittest.TestCase):
    """Unit tests for the field helpers of create_licenses_table."""

    @staticmethod
    def _pkg(**overrides: Any) -> dict[str, Any]:
        pkg: dict[str, Any] = {
            "name": "example",
            "version": "1.0.0",
            "summary": "An example package",
            "author": ["john smith"],
            "license_classifier": ["MIT License", "BSD License"],
            "license_metadata": "MIT",
            "license_expression": "MIT OR BSD-3-Clause",
            "license_files": ["LICENSE", "COPYING"],
        }
        pkg.update(overrides)
        return pkg

    def test_format_license_field_joins_sorted_selected_licenses(
        self,
    ) -> None:
        args = create_parser().parse_args(["--from=classifier"])
        self.assertEqual(
            _format_license_field(args, self._pkg()),
            "BSD License; MIT License",
        )

    def test_format_license_field_uses_from_source(self) -> None:
        args = create_parser().parse_args(["--from=meta"])
        pkg = self._pkg(license_expression="")
        self.assertEqual(_format_license_field(args, pkg), "MIT")

    def test_format_license_field_rejects_falsey_inputs(self) -> None:
        args = create_parser().parse_args(["--from=mixed"])
        cases: dict[str, tuple[Configuration, dict[str, Any]]] = {
            "args": (cast(Configuration, None), self._pkg()),
            "pkg": (args, {}),
        }
        for name, (case_args, case_pkg) in cases.items():
            with (
                self.subTest(falsey=name),
                self.assertRaisesRegex(ValueError, "CWE-1287"),
            ):
                _format_license_field(case_args, case_pkg)

    def test_format_license_classifier_field(self) -> None:
        self.assertEqual(
            _format_license_classifier_field(self._pkg()),
            "BSD License; MIT License",
        )
        self.assertEqual(
            _format_license_classifier_field(self._pkg(license_classifier=[])),
            LICENSE_UNKNOWN,
        )

    def test_format_license_expression_field(self) -> None:
        self.assertEqual(
            _format_license_expression_field(self._pkg()),
            "MIT OR BSD-3-Clause",
        )
        self.assertEqual(
            _format_license_expression_field(self._pkg(license_expression="")),
            LICENSE_UNKNOWN,
        )

    def test_format_license_metadata_field(self) -> None:
        self.assertEqual(_format_license_metadata_field(self._pkg()), "MIT")
        self.assertEqual(
            _format_license_metadata_field(self._pkg(license_metadata="")),
            LICENSE_UNKNOWN,
        )

    def test_license_source_field_formatters_cover_license_fields(
        self,
    ) -> None:
        _required_fields = {
            "License-Classifier",
            "License-Expression",
            "License-Metadata",
        }
        self.assertLessEqual(
            _required_fields, set(_LICENSE_SOURCE_FIELD_FORMATTERS.keys())
        )
        for field, formatter in _LICENSE_SOURCE_FIELD_FORMATTERS.items():
            with self.subTest(field=field):
                self.assertTrue(callable(formatter))

    def test_is_package_attribute_field(self) -> None:
        self.assertTrue(_is_package_attribute_field("Name", self._pkg()))
        self.assertFalse(
            _is_package_attribute_field("Description", self._pkg())
        )

    def test_format_package_attribute_field(self) -> None:
        self.assertEqual(
            _format_package_attribute_field("Version", self._pkg()), "1.0.0"
        )
        self.assertEqual(
            _format_package_attribute_field("Author", self._pkg()),
            ["john smith"],
        )

    def test_is_legacy_license_scalar_field(self) -> None:
        for field in ("LicenseFile", "LicenseText"):
            with self.subTest(field=field):
                with patch(_TABLES_VERSION, "6.0.2"):
                    self.assertTrue(_is_legacy_license_scalar_field(field))
                with patch(_TABLES_VERSION, "6.1.0"):
                    self.assertFalse(_is_legacy_license_scalar_field(field))
        with patch(_TABLES_VERSION, "6.0.2"):
            self.assertFalse(_is_legacy_license_scalar_field("LicenseFiles"))
            self.assertFalse(_is_legacy_license_scalar_field("NoticeFile"))

    def test_format_legacy_license_scalar_field(self) -> None:
        pkg = self._pkg(
            license_file="LEGACY_LICENSE",
            license_text="legacy license text",
            license_texts=["first text"],
        )
        self.assertEqual(
            _format_legacy_license_scalar_field("LicenseFile", pkg),
            pkg[FIELDS_TO_METADATA_KEYS["LicenseFile"]],
        )
        self.assertEqual(
            _format_legacy_license_scalar_field("LicenseText", pkg),
            pkg[FIELDS_TO_METADATA_KEYS["LicenseText"]],
        )

    # WILL change to expected failure in v6.1+
    @unittest.skipUnless(
        "6.0." in piplicenses.output.__version__, "legacy v6.0 only"
    )
    def test_format_legacy_license_scalar_field_without_license_file(
        self,
    ) -> None:
        """A package without a license file lists UNKNOWN (GHI #485).

        _get_pkg_info drops unknown legacy values, so the license_file
        and license_text keys can be missing from pkg entirely. That
        used to raise KeyError with --with-license-file.
        """
        pkg = self._pkg(license_files=[])
        for field in ("LicenseFile", "LicenseText"):
            with self.subTest(field=field):
                self.assertNotIn(FIELDS_TO_METADATA_KEYS[field], pkg)
                self.assertEqual(
                    _format_legacy_license_scalar_field(field, pkg),
                    LICENSE_UNKNOWN,
                )

    # WILL change to expected failure in v6.1+
    @unittest.skipUnless(
        "6.0." in piplicenses.output.__version__, "legacy v6.0 only"
    )
    def test_format_legacy_license_scalar_field_empty_value(self) -> None:
        pkg = self._pkg(license_file="", license_text="")
        for field in ("LicenseFile", "LicenseText"):
            with self.subTest(field=field):
                self.assertEqual(
                    _format_legacy_license_scalar_field(field, pkg),
                    LICENSE_UNKNOWN,
                )

    # WILL change to expected failure in v6.1+
    @unittest.skipUnless(
        "6.0." in piplicenses.output.__version__, "legacy v6.0 only"
    )
    def test_format_field_without_license_file(self) -> None:
        """The --with-license-file fields must not raise (GHI #485)."""
        args = create_parser().parse_args(
            ["--format=plain", "--with-license-file"]
        )
        pkg = self._pkg(license_files=[])
        for field in ("LicenseFile", "LicenseText"):
            with (
                self.subTest(field=field),
                patch(_TABLES_VERSION, "6.0.2"),  # legacy branch is active
            ):
                self.assertEqual(
                    _format_field(args, field, pkg), LICENSE_UNKNOWN
                )

    def test_format_dynamic_field_value_by_format(self) -> None:
        value = ["LICENSE", "COPYING"]
        expected_list = ["COPYING", "LICENSE"]
        cases: dict[str, Union[str, list[str]]] = {
            "html": wrap_ul(expected_list),
            "json": expected_list,
            "plain-vertical": expected_list,
            "plain": "COPYING, LICENSE",
        }
        for format_, expected in cases.items():
            with self.subTest(format_=format_):
                args = create_parser().parse_args([f"--format={format_}"])
                self.assertEqual(
                    _format_dynamic_field_value(args, "LicenseFiles", value),
                    expected,
                )

    def test_format_dynamic_field_value_keeps_legacy_string(self) -> None:
        args = create_parser().parse_args(["--format=plain"])
        self.assertEqual(
            _format_dynamic_field_value(args, "LicenseFiles", "LICENSE.txt"),
            "LICENSE.txt",
        )

    def test_format_mapped_metadata_field(self) -> None:
        args = create_parser().parse_args(["--format=plain"])
        pkg = self._pkg(notice_files=None)
        self.assertEqual(
            _format_mapped_metadata_field(args, "Description", pkg),
            "An example package",
        )
        self.assertEqual(
            _format_mapped_metadata_field(args, "LicenseFiles", pkg),
            "COPYING, LICENSE",
        )

    def test_format_mapped_metadata_field_unknown_values(self) -> None:
        args = create_parser().parse_args(["--format=plain"])
        pkg = self._pkg(notice_files=None)
        for field in ("NoticeFiles", "OtherTexts", "Custom-Field"):
            with self.subTest(field=field):
                self.assertEqual(
                    _format_mapped_metadata_field(args, field, pkg),
                    LICENSE_UNKNOWN,
                )

    def test_format_mapped_metadata_field_rejects_falsey_inputs(
        self,
    ) -> None:
        args = create_parser().parse_args(["--format=plain"])
        cases: dict[str, tuple[Configuration, str]] = {
            "args": (cast(Configuration, None), "Description"),
            "field": (args, ""),
        }
        for name, (case_args, case_field) in cases.items():
            with (
                self.subTest(falsey=name),
                self.assertRaisesRegex(ValueError, "CWE-1287"),
            ):
                _format_mapped_metadata_field(
                    case_args, case_field, self._pkg()
                )

    def test_format_field_dispatches_each_kind_of_field(self) -> None:
        args = create_parser().parse_args(
            ["--from=expression", "--format=json"]
        )
        pkg = self._pkg()
        cases: dict[str, Union[str, list[str]]] = {
            "License": "MIT OR BSD-3-Clause",
            "License-Classifier": "BSD License; MIT License",
            "License-Metadata": "MIT",
            "Name": "example",
            "Author": ["john smith"],
            "Description": "An example package",
            "LicenseFiles": ["COPYING", "LICENSE"],
            "Custom-Field": LICENSE_UNKNOWN,
        }
        for field, expected in cases.items():
            with self.subTest(field=field):
                self.assertEqual(_format_field(args, field, pkg), expected)

    def test_format_field_package_attribute_wins_over_legacy_scalar(
        self,
    ) -> None:
        """The generic package attribute branch must win (GHI #474).

        Both branches apply to the same field here, so this fails if the
        legacy v6.0 scalar branch is ever checked first in `_format_field`.
        """
        args = create_parser().parse_args(["--format=json"])
        for field in ("LicenseFile", "LicenseText"):
            pkg = self._pkg(
                **{
                    field.lower(): "from package attribute",
                    FIELDS_TO_METADATA_KEYS[field]: "from legacy scalar",
                }
            )
            with (
                self.subTest(field=field),
                patch(_TABLES_VERSION, "6.0.2"),  # legacy branch is active
            ):
                self.assertTrue(_is_package_attribute_field(field, pkg))
                self.assertTrue(_is_legacy_license_scalar_field(field))
                self.assertEqual(
                    _format_field(args, field, pkg),
                    "from package attribute",
                )


class CreateSummaryTableTests(unittest.TestCase):
    """Unit tests for the column order of the `--summary` output.

    The summary field names are unordered sets, so their iteration order
    depends on `PYTHONHASHSEED`. Each test replaces them with both possible
    orders instead of relying on the seed of the test run.

    The packages are chosen so that sorting by count and sorting by license
    give different row orders, and two licenses share the same count.
    """

    _PACKAGES: tuple[dict[str, Any], ...] = tuple(
        {
            "license_classifier": [],
            "license_metadata": license,
            "license_expression": "",
        }
        for license in (
            "MIT",
            "ISC",
            "BSD-3-Clause",
            "MIT",
            "Apache-2.0",
            "BSD-3-Clause",
            "MIT",
        )
    )

    # rows as (Count, License), in the order each --order is expected to give
    _BY_LICENSE: tuple[tuple[int, str], ...] = (
        (1, "Apache-2.0"),
        (2, "BSD-3-Clause"),
        (1, "ISC"),
        (3, "MIT"),
    )
    _BY_COUNT: tuple[tuple[int, str], ...] = (
        (1, "Apache-2.0"),
        (1, "ISC"),
        (2, "BSD-3-Clause"),
        (3, "MIT"),
    )

    def _summary(
        self,
        format_: str,
        field_names: tuple[str, ...],
        order: str = "license",
    ) -> str:
        """Return the `--summary` output with the field-name sets patched.

        The summary field names are unordered sets, so the order they
        iterate in is not something a test can choose. This helper patches
        them with an explicit tuple (`field_names`), so that each test can
        check every iteration order, independent of `PYTHONHASHSEED`.

        `Configuration` is built directly, rather than parsed from command
        line arguments, so these tests do not depend on argument parsing.
        """
        # Note: mypy (v1.19.1 for Python v3.9) only sees the declared return
        # type of get_value_from_enum, which is the NoValueEnum base class:
        #
        # >>> from piplicenses.cli.pseudo_choices import (
        # ...     FormatArg, get_value_from_enum,
        # ... )
        # >>> get_value_from_enum(FormatArg, "json")
        # <FormatArg.JSON>
        #
        # The value is always a member of the subclass that is passed in
        # (FromArg, FormatArg, OrderArg here), but mypy does not follow that
        # from the enum_cls argument, and Configuration expects the subclass.
        # So we cast each value to the subclass that is passed in:
        args: Configuration = Configuration(
            from_=cast(FromArg, get_value_from_enum(FromArg, "meta")),
            format_=cast(
                FormatArg,
                get_value_from_enum(FormatArg, value_to_enum_key(format_)),
            ),
            order=cast(
                OrderArg,
                get_value_from_enum(OrderArg, value_to_enum_key(order)),
            ),
            summary=True,
        )
        with (
            patch(
                "piplicenses.output.tables.SUMMARY_FIELD_NAMES", field_names
            ),
            patch("piplicenses.output.SUMMARY_OUTPUT_FIELDS", field_names),
            patch(
                "piplicenses.output.tables.get_packages",
                return_value=iter(self._PACKAGES),
            ),
        ):
            self.assertEqual(get_output_fields(args), ["Count", "License"])
            return create_output_string(args)

    def test_summary_values_stay_under_their_field_name(self) -> None:
        for field_names in permutations(("Count", "License")):
            with self.subTest(field_names=field_names):
                self.assertEqual(
                    json.loads(self._summary("json", field_names)),
                    [
                        {"Count": count, "License": license}
                        for count, license in self._BY_LICENSE
                    ],
                )

    def test_summary_columns_are_in_a_stable_order(self) -> None:
        for field_names in permutations(("Count", "License")):
            with self.subTest(field_names=field_names):
                self.assertEqual(
                    self._summary("csv", field_names).splitlines(),
                    ['"Count","License"']
                    + [
                        f'"{count}","{license}"'
                        for count, license in self._BY_LICENSE
                    ],
                )

    def test_summary_order(self) -> None:
        for order, expected in (
            ("count", self._BY_COUNT),
            ("license", self._BY_LICENSE),
            # --order=name has no Name column in the summary, so the rows
            # are sorted by license
            ("name", self._BY_LICENSE),
        ):
            for field_names in permutations(("Count", "License")):
                with self.subTest(order=order, field_names=field_names):
                    self.assertEqual(
                        self._summary("csv", field_names, order).splitlines(),
                        ['"Count","License"']
                        + [
                            f'"{count}","{license}"'
                            for count, license in expected
                        ],
                    )


__all__ = [
    """CreateLicensesTableHelperTests""",
    """CreateSummaryTableTests""",
]
