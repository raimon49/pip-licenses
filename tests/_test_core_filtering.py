# tests._test_core_filtering
#
# MIT License
#
# Copyright (c) 2026 Mariano Rama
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


"""Unit tests for the filtering helpers of `get_packages` (GHI #511, #417).

These are the helpers that identify a package and decide if it is filtered
out of the result. They are internal (not part of `__all__`), and are
imported here explicitly only for unit testing. As they are part of
`piplicenses.core`, they are tested with a `Configuration` (not with parsed
CLI arguments).

Order-independent assertions are used for the sets of values, as the helpers
do not promise an order for them.
"""

import os
from importlib.metadata import Distribution
from pathlib import Path
from typing import Any, Union

from piplicenses.cli import Configuration
from piplicenses.core import (
    SYSTEM_PACKAGES,
    _can_skip_excluded_system_package,
    _can_skip_unselected_package,
    _extract_ignored_set,
    _extract_selected_set,
    _identify_package,
    _is_ignored_package,
    _should_skip_package,
)

from . import unittest

_NORMAL_PACKAGE = "some-normal-package"
_SYSTEM_PACKAGE = SYSTEM_PACKAGES[0]


class _FakeDistribution(Distribution):
    """A Distribution made only of METADATA (no files on disk)."""

    def __init__(self, name: str, version: str) -> None:
        self._metadata_text = (
            f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n"
        )

    def read_text(self, filename: str) -> Union[str, None]:
        """Only the METADATA file exists."""
        if filename == "METADATA":
            return self._metadata_text
        return None

    def locate_file(self, path: Union[str, os.PathLike[str]]) -> Path:
        """There are no files on disk."""
        raise FileNotFoundError(path)


class IdentifyPackageTests(unittest.TestCase):
    """Unit tests for `_identify_package`."""

    def test_returns_normalized_name_and_name_and_version(self) -> None:
        """The name and the `name:version` are normalized."""
        cases = [
            ("example", "1.0.0", "example", "example:1.0.0"),
            ("Foo_Bar", "2.0", "foo-bar", "foo-bar:2.0"),
            ("Baz.Qux", "1.0.0rc1", "baz-qux", "baz-qux:1.0.0rc1"),
            ("A--B__C", "3.1.4", "a-b-c", "a-b-c:3.1.4"),
        ]
        for name, version, expected_name, expected_both in cases:
            with self.subTest(name=name, version=version):
                self.assertEqual(
                    _identify_package(_FakeDistribution(name, version)),
                    (expected_name, expected_both),
                )

    def test_falsey_package_is_rejected(self) -> None:
        """A falsey `pkg` raises `ValueError` (CWE-1287)."""
        falsey_values: list[Any] = [None, "", 0, [], {}]
        for value in falsey_values:
            with self.subTest(value=value), self.assertRaises(ValueError):
                _identify_package(value)


class ExtractIgnoredSetTests(unittest.TestCase):
    """Unit tests for `_extract_ignored_set`."""

    def test_override_wins_over_conf(self) -> None:
        """The `ignore_packages` keyword wins over `conf.ignore_packages`."""
        conf = Configuration(ignore_packages={"from-conf"})
        result = _extract_ignored_set(conf, ignore_packages=["From-Override"])
        self.assertEqual(result, ["from-override"])

    def test_empty_override_still_wins_over_conf(self) -> None:
        """An empty override is still an override (not a fallback to conf)."""
        conf = Configuration(ignore_packages={"from-conf"})
        empties: list[Any] = [[], set(), ()]
        for empty in empties:
            with self.subTest(empty=empty):
                self.assertEqual(
                    _extract_ignored_set(conf, ignore_packages=empty), []
                )

    def test_conf_is_used_without_override(self) -> None:
        """Without override the values come from the conf, normalized."""
        conf = Configuration(ignore_packages={"Foo_Bar", "Baz.Qux:1.0"})
        for result in (
            _extract_ignored_set(conf),
            _extract_ignored_set(conf=conf),
            _extract_ignored_set(conf, ignore_packages=None),
        ):
            with self.subTest(result=sorted(result)):
                self.assertEqual(len(result), 2)
                self.assertEqual(set(result), {"foo-bar", "baz-qux:1.0"})

    def test_without_conf_and_override_is_empty(self) -> None:
        """Nothing to read from means nothing to ignore."""
        self.assertEqual(_extract_ignored_set(), [])
        self.assertEqual(_extract_ignored_set(None, ignore_packages=None), [])
        self.assertEqual(_extract_ignored_set(Configuration()), [])

    def test_override_is_normalized(self) -> None:
        """Override values are normalized (case, delimiters, version)."""
        result = _extract_ignored_set(
            ignore_packages=["Foo_Bar", "Baz.Qux:1.0.0rc1", "plain"]
        )
        self.assertEqual(len(result), 3)
        self.assertEqual(set(result), {"foo-bar", "baz-qux:1.0.0rc1", "plain"})


class ExtractSelectedSetTests(unittest.TestCase):
    """Unit tests for `_extract_selected_set`."""

    def test_override_wins_over_conf(self) -> None:
        """The `packages` keyword wins over `conf.packages`."""
        conf = Configuration(packages={"from-conf"})
        result = _extract_selected_set(conf, packages=["From_Override"])
        self.assertEqual(result, ["from-override"])

    def test_empty_override_still_wins_over_conf(self) -> None:
        """An empty override is still an override (not a fallback to conf)."""
        conf = Configuration(packages={"from-conf"})
        empties: list[Any] = [[], set(), ()]
        for empty in empties:
            with self.subTest(empty=empty):
                self.assertEqual(
                    _extract_selected_set(conf, packages=empty), []
                )

    def test_conf_is_used_without_override(self) -> None:
        """Without override the values come from the conf, normalized."""
        conf = Configuration(packages={"Foo_Bar", "baz"})
        for result in (
            _extract_selected_set(conf),
            _extract_selected_set(conf=conf),
            _extract_selected_set(conf, packages=None),
        ):
            with self.subTest(result=sorted(result)):
                self.assertEqual(len(result), 2)
                self.assertEqual(set(result), {"foo-bar", "baz"})

    def test_without_conf_and_override_is_empty(self) -> None:
        """Nothing selected means no filter."""
        self.assertEqual(_extract_selected_set(), [])
        self.assertEqual(_extract_selected_set(None, packages=None), [])
        self.assertEqual(_extract_selected_set(Configuration()), [])

    def test_override_is_normalized_and_deduplicated(self) -> None:
        """Names that normalize the same appear once, in first-seen order."""
        result = _extract_selected_set(
            packages=["Foo_Bar", "foo-bar", "FOO.BAR", "baz", "Baz"]
        )
        self.assertEqual(result, ["foo-bar", "baz"])


class IsIgnoredPackageTests(unittest.TestCase):
    """Unit tests for `_is_ignored_package`."""

    def test_matches_by_name(self) -> None:
        """A name in the ignored values matches every version."""
        self.assertTrue(
            _is_ignored_package(
                "foo", "foo:1.0", ignore_pkgs_as_normalize=["foo"]
            )
        )
        self.assertTrue(
            _is_ignored_package(
                "foo", "foo:2.0", ignore_pkgs_as_normalize=["foo"]
            )
        )

    def test_matches_by_name_and_version(self) -> None:
        """A `name:version` value matches only that version."""
        ignored = ["foo:1.0"]
        self.assertTrue(
            _is_ignored_package(
                "foo", "foo:1.0", ignore_pkgs_as_normalize=ignored
            )
        )
        self.assertFalse(
            _is_ignored_package(
                "foo", "foo:2.0", ignore_pkgs_as_normalize=ignored
            )
        )

    def test_no_match_is_not_ignored(self) -> None:
        """A package that is not in the ignored values is kept."""
        self.assertFalse(
            _is_ignored_package(
                "bar", "bar:1.0", ignore_pkgs_as_normalize=["foo", "baz:1.0"]
            )
        )

    def test_match_is_case_insensitive_on_the_package(self) -> None:
        """The package side is lowercased before the comparison."""
        ignored = ["foo", "bar:1.0"]
        self.assertTrue(
            _is_ignored_package(
                "FOO", "FOO:1.0", ignore_pkgs_as_normalize=ignored
            )
        )
        self.assertTrue(
            _is_ignored_package(
                "Bar", "Bar:1.0", ignore_pkgs_as_normalize=ignored
            )
        )

    def test_defensive_check_of_names(self) -> None:
        """An empty or non-string name or `name:version` is never ignored."""
        ignored = ["foo", "foo:1.0", "", "None"]
        cases: list[tuple[Any, Any]] = [
            ("", "foo:1.0"),
            ("foo", ""),
            (None, "foo:1.0"),
            ("foo", None),
            (123, "foo:1.0"),
            ("foo", 123),
            (["foo"], "foo:1.0"),
            ("foo", ("foo:1.0",)),
        ]
        for name, name_and_version in cases:
            with self.subTest(name=name, name_and_version=name_and_version):
                self.assertFalse(
                    _is_ignored_package(
                        name,
                        name_and_version,
                        ignore_pkgs_as_normalize=ignored,
                    )
                )

    def test_precalculated_list_wins_over_conf(self) -> None:
        """The precalculated list is used instead of the conf values."""
        conf = Configuration(ignore_packages={"foo"})
        self.assertFalse(
            _is_ignored_package(
                "foo", "foo:1.0", conf=conf, ignore_pkgs_as_normalize=["bar"]
            )
        )
        self.assertTrue(
            _is_ignored_package(
                "bar", "bar:1.0", conf=conf, ignore_pkgs_as_normalize=["bar"]
            )
        )

    def test_empty_precalculated_list_is_still_used(self) -> None:
        """An empty precalculated list is not a fallback to the conf."""
        conf = Configuration(ignore_packages={"foo"})
        self.assertFalse(
            _is_ignored_package(
                "foo", "foo:1.0", conf=conf, ignore_pkgs_as_normalize=[]
            )
        )

    def test_values_are_extracted_from_conf(self) -> None:
        """Without a precalculated list, the conf values are normalized."""
        conf = Configuration(ignore_packages={"Foo_Bar", "Baz:1.0"})
        self.assertTrue(
            _is_ignored_package("foo-bar", "foo-bar:3.0", conf=conf)
        )
        self.assertTrue(_is_ignored_package("baz", "baz:1.0", conf=conf))
        self.assertFalse(_is_ignored_package("baz", "baz:2.0", conf=conf))
        self.assertFalse(_is_ignored_package("other", "other:1.0", conf=conf))

    def test_nothing_is_ignored_without_conf_and_list(self) -> None:
        """Without any source of ignored values nothing is ignored."""
        self.assertFalse(_is_ignored_package("foo", "foo:1.0"))
        self.assertFalse(_is_ignored_package("foo", "foo:1.0", conf=None))


class CanSkipUnselectedPackageTests(unittest.TestCase):
    """Unit tests for `_can_skip_unselected_package`."""

    def test_no_selection_does_not_skip(self) -> None:
        """Without `--packages` nothing is skipped for not being selected."""
        self.assertFalse(_can_skip_unselected_package("foo", []))

    def test_selected_package_does_not_skip(self) -> None:
        """A selected package is kept."""
        self.assertFalse(_can_skip_unselected_package("foo", ["foo", "bar"]))

    def test_unselected_package_skips(self) -> None:
        """A package that is not selected is skipped."""
        self.assertTrue(_can_skip_unselected_package("baz", ["foo", "bar"]))


class CanSkipExcludedSystemPackageTests(unittest.TestCase):
    """Unit tests for `_can_skip_excluded_system_package`."""

    def test_system_package_is_skipped_by_default(self) -> None:
        """A system package is skipped without `--include-system`."""
        for name in SYSTEM_PACKAGES:
            with self.subTest(name=name):
                self.assertTrue(_can_skip_excluded_system_package(name, False))

    def test_system_package_is_kept_when_included(self) -> None:
        """A system package is kept with `--include-system`."""
        for name in SYSTEM_PACKAGES:
            with self.subTest(name=name):
                self.assertFalse(_can_skip_excluded_system_package(name, True))

    def test_normal_package_is_never_skipped(self) -> None:
        """A package that is not a system package is kept either way."""
        for include_from_system in (True, False):
            with self.subTest(include_from_system=include_from_system):
                self.assertFalse(
                    _can_skip_excluded_system_package(
                        _NORMAL_PACKAGE, include_from_system
                    )
                )


class ShouldSkipPackageTests(unittest.TestCase):
    """Unit tests for the branches and the precedence of the filter."""

    def test_defaults_keep_a_normal_package(self) -> None:
        """No filter at all keeps a normal package."""
        self.assertFalse(
            _should_skip_package(_NORMAL_PACKAGE, f"{_NORMAL_PACKAGE}:1.0")
        )
        self.assertFalse(
            _should_skip_package(
                _NORMAL_PACKAGE, f"{_NORMAL_PACKAGE}:1.0", Configuration()
            )
        )

    def test_defaults_skip_a_system_package(self) -> None:
        """System packages are excluded by default."""
        self.assertTrue(
            _should_skip_package(_SYSTEM_PACKAGE, f"{_SYSTEM_PACKAGE}:1.0")
        )

    def test_ignored_package_is_skipped(self) -> None:
        """An ignored package is skipped, by name or by `name:version`."""
        conf = Configuration(ignore_packages={"foo", "bar:1.0"})
        self.assertTrue(_should_skip_package("foo", "foo:9.9", conf))
        self.assertTrue(_should_skip_package("bar", "bar:1.0", conf))
        self.assertFalse(_should_skip_package("bar", "bar:2.0", conf))

    def test_unselected_package_is_skipped(self) -> None:
        """With `--packages`, the others are skipped."""
        conf = Configuration(packages={"foo"})
        self.assertFalse(_should_skip_package("foo", "foo:1.0", conf))
        self.assertTrue(_should_skip_package("bar", "bar:1.0", conf))

    def test_system_package_filter_follows_include_from_system(self) -> None:
        """System packages are kept only with `include_from_system`."""
        name_and_version = f"{_SYSTEM_PACKAGE}:1.0"
        for include_from_system, expected in ((False, True), (True, False)):
            with self.subTest(include_from_system=include_from_system):
                conf = Configuration(include_from_system=include_from_system)
                self.assertEqual(
                    _should_skip_package(
                        _SYSTEM_PACKAGE, name_and_version, conf
                    ),
                    expected,
                )

    def test_ignored_wins_over_selected(self) -> None:
        """A package that is both selected and ignored is skipped."""
        conf = Configuration(packages={"foo"}, ignore_packages={"foo"})
        self.assertTrue(_should_skip_package("foo", "foo:1.0", conf))

    def test_ignored_wins_over_included_system_package(self) -> None:
        """An ignored system package is skipped even if system is included."""
        conf = Configuration(
            include_from_system=True, ignore_packages={_SYSTEM_PACKAGE}
        )
        self.assertTrue(
            _should_skip_package(
                _SYSTEM_PACKAGE, f"{_SYSTEM_PACKAGE}:1.0", conf
            )
        )

    def test_selected_system_package_still_needs_include_from_system(
        self,
    ) -> None:
        """Selecting a system package does not bring it back by itself."""
        name_and_version = f"{_SYSTEM_PACKAGE}:1.0"
        excluded = Configuration(packages={_SYSTEM_PACKAGE})
        included = Configuration(
            packages={_SYSTEM_PACKAGE}, include_from_system=True
        )
        self.assertTrue(
            _should_skip_package(_SYSTEM_PACKAGE, name_and_version, excluded)
        )
        self.assertFalse(
            _should_skip_package(_SYSTEM_PACKAGE, name_and_version, included)
        )

    def test_unselected_system_package_is_skipped_even_if_included(
        self,
    ) -> None:
        """With a selection, an unselected system package is skipped."""
        conf = Configuration(packages={"foo"}, include_from_system=True)
        self.assertTrue(
            _should_skip_package(
                _SYSTEM_PACKAGE, f"{_SYSTEM_PACKAGE}:1.0", conf
            )
        )

    def test_overrides_win_over_conf(self) -> None:
        """The keyword values win over the values of the conf."""
        conf = Configuration(
            ignore_packages={"foo"},
            packages={"foo", "bar"},
            include_from_system=False,
        )
        # the conf would ignore foo; the empty override keeps it
        self.assertFalse(
            _should_skip_package(
                "foo", "foo:1.0", conf, ignore_pkgs_as_normalize=[]
            )
        )
        # the conf would select foo; the empty override selects everything
        self.assertFalse(
            _should_skip_package("baz", "baz:1.0", conf, pkgs_as_normalize=[])
        )
        # the conf would skip system packages; the override keeps them
        self.assertFalse(
            _should_skip_package(
                _SYSTEM_PACKAGE,
                f"{_SYSTEM_PACKAGE}:1.0",
                conf,
                include_from_system=True,
                pkgs_as_normalize=[],
            )
        )
        # the conf would keep foo; the override ignores it
        self.assertTrue(
            _should_skip_package(
                "foo",
                "foo:1.0",
                Configuration(),
                ignore_pkgs_as_normalize=["foo"],
            )
        )
        # the conf would keep baz; the override does not select it
        self.assertTrue(
            _should_skip_package(
                "baz",
                "baz:1.0",
                Configuration(),
                pkgs_as_normalize=["foo"],
            )
        )

    def test_false_override_beats_true_conf(self) -> None:
        """`include_from_system=False` is an override (not a fallback)."""
        conf = Configuration(include_from_system=True)
        self.assertTrue(
            _should_skip_package(
                _SYSTEM_PACKAGE,
                f"{_SYSTEM_PACKAGE}:1.0",
                conf,
                include_from_system=False,
            )
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
