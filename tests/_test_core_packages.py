# tests._test_core_packages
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


"""Unit tests for the get_packages helpers of piplicenses.core (GHI #417).

These helpers are internal (not part of `__all__`), and are imported here
explicitly only for unit testing.
"""

import io
import os
from collections.abc import Callable
from importlib.metadata import Distribution
from pathlib import Path
from typing import Any, Union, cast

# now import patch from unittest
from unittest.mock import patch

# now import test fixtures
from piplicenses.cli import Configuration, create_parser
from piplicenses.constants import LEGACY_TOKEN
from piplicenses.core import (
    SYSTEM_PACKAGES,
    _check_allow_only,
    _check_fail_on,
    _check_warn_on,
    _extract_allow_list,
    _extract_fail_list,
    _extract_ignore_list,
    _extract_packages_list,
    _extract_warn_list,
    _is_excluded_system_package,
    _is_ignored_package,
    _is_unselected_package,
    _process_package,
    get_packages,
)

from . import unittest

# The objects patched to simulate installed packages
_CORE_DISTRIBUTIONS = "piplicenses.core.importlib_metadata.distributions"
_CORE_GET_PKG_INFO = "piplicenses.core._get_pkg_info"


class _FakeDistribution(Distribution):
    """A Distribution made only of METADATA (no files on disk)."""

    def __init__(self, name: str, version: str, *classifiers: str) -> None:
        lines = [
            "Metadata-Version: 2.1",
            f"Name: {name}",
            f"Version: {version}",
        ]
        lines.extend(
            f"Classifier: License :: OSI Approved :: {classifier}"
            for classifier in classifiers
        )
        self._metadata_text = "\n".join(lines) + "\n"

    def read_text(self, filename: str) -> Union[str, None]:
        if filename == "METADATA":
            return self._metadata_text
        return None

    def locate_file(self, path: Union[str, os.PathLike[str]]) -> Path:
        raise FileNotFoundError(path)


def _args(*argv: str) -> Configuration:
    """Parse the given CLI arguments (licenses always from classifiers)."""
    return create_parser().parse_args(["--from=classifier", *argv])


def _pkg_info(**overrides: Any) -> dict[str, Any]:
    pkg_info: dict[str, Any] = {
        "name": "example",
        "version": "1.0.0",
        "license_classifier": ["MIT License"],
        "license_metadata": "MIT",
        "license_expression": "MIT",
    }
    pkg_info.update(overrides)
    return pkg_info


class ExtractListHelperTests(unittest.TestCase):
    """Unit tests for the `_extract_<x>_list` helpers."""

    def test_extract_ignore_list_normalizes_names_and_versions(self) -> None:
        args = _args("--ignore-packages", "Foo_Bar", "Baz.Qux:1.0")
        result = _extract_ignore_list(args=args)
        self.assertEqual(len(result), 2)
        self.assertEqual(set(result), {"foo-bar", "baz-qux:1.0"})

    def test_extract_packages_list_normalizes_and_deduplicates(self) -> None:
        args = _args("--packages", "Foo_Bar", "foo-bar", "baz")
        result = _extract_packages_list(args=args)
        self.assertEqual(len(result), 2)
        self.assertEqual(set(result), {"foo-bar", "baz"})

    def test_extract_license_lists(self) -> None:
        cases: dict[str, Callable[[Configuration], set[str]]] = {
            "--fail-on": _extract_fail_list,
            "--allow-only": _extract_allow_list,
            "--warn-on": _extract_warn_list,
        }
        _value = LEGACY_TOKEN.join(["MIT License", " BSD License ", ""])
        for option, extract in cases.items():
            with self.subTest(option=option):
                self.assertEqual(
                    extract(_args(f"{option}={_value}")),
                    {"MIT License", "BSD License"},
                )
                self.assertEqual(extract(_args()), set())

    def test_extract_helpers_reject_falsey_args(self) -> None:
        helpers: tuple[Callable[[Configuration], Any], ...] = (
            _extract_ignore_list,
            _extract_packages_list,
            _extract_fail_list,
            _extract_allow_list,
            _extract_warn_list,
        )
        for helper in helpers:
            with (
                self.subTest(helper=helper.__name__),
                self.assertRaisesRegex(ValueError, "CWE-1287"),
            ):
                helper(cast(Configuration, None))


class PackageFilterHelperTests(unittest.TestCase):
    """Unit tests for the package filter predicates."""

    def test_is_ignored_package_by_name_or_name_and_version(self) -> None:
        self.assertTrue(_is_ignored_package("foo", "foo:1.0", ["foo"]))
        self.assertTrue(_is_ignored_package("foo", "foo:1.0", ["foo:1.0"]))
        self.assertFalse(_is_ignored_package("foo", "foo:1.0", ["foo:2.0"]))
        self.assertFalse(_is_ignored_package("foo", "foo:1.0", []))

    def test_is_unselected_package(self) -> None:
        self.assertFalse(_is_unselected_package("foo", []))
        self.assertFalse(_is_unselected_package("foo", ["foo", "bar"]))
        self.assertTrue(_is_unselected_package("baz", ["foo", "bar"]))

    def test_is_excluded_system_package(self) -> None:
        self.assertTrue(_is_excluded_system_package("pip", False))
        self.assertFalse(_is_excluded_system_package("pip", True))
        self.assertFalse(_is_excluded_system_package("not-a-system", False))
        self.assertIn("pip", SYSTEM_PACKAGES)


class LicenseCheckHelperTests(unittest.TestCase):
    """Unit tests for the warn-on, fail-on and allow-only checks."""

    def test_check_warn_on_writes_warning(self) -> None:
        with patch("sys.stderr", new_callable=io.StringIO) as stderr:
            _check_warn_on(
                {"MIT License", "BSD License"},
                {"mit license"},
                False,
                _pkg_info(),
            )
        self.assertEqual(
            stderr.getvalue(),
            "warn-on license MIT License was found for package example:1.0.0\n",
        )

    def test_check_warn_on_partial_match(self) -> None:
        with patch("sys.stderr", new_callable=io.StringIO) as stderr:
            _check_warn_on({"MIT License"}, {"MIT"}, True, _pkg_info())
            self.assertIn("warn-on license MIT License", stderr.getvalue())
            stderr.seek(0)
            stderr.truncate(0)
            _check_warn_on({"MIT License"}, {"MIT"}, False, _pkg_info())
            _check_warn_on({"MIT License"}, set(), False, _pkg_info())
            self.assertEqual(stderr.getvalue(), "")

    def test_check_fail_on_exits_with_message(self) -> None:
        with (
            patch("sys.stderr", new_callable=io.StringIO) as stderr,
            self.assertRaises(SystemExit) as caught,
        ):
            _check_fail_on(
                {"MIT License"}, {"MIT License"}, False, _pkg_info()
            )
        _message = (
            "fail-on license MIT License was found for package example:1.0.0\n"
        )
        self.assertEqual(stderr.getvalue(), _message)
        self.assertEqual(caught.exception.args, (_message, 1))

    def test_check_fail_on_partial_match_and_no_match(self) -> None:
        with (
            patch("sys.stderr", new_callable=io.StringIO),
            self.assertRaises(SystemExit),
        ):
            _check_fail_on({"MIT License"}, {"MIT"}, True, _pkg_info())
        with patch("sys.stderr", new_callable=io.StringIO) as stderr:
            _check_fail_on({"MIT License"}, {"MIT"}, False, _pkg_info())
            _check_fail_on({"MIT License"}, set(), False, _pkg_info())
        self.assertEqual(stderr.getvalue(), "")

    def test_check_allow_only_exits_when_no_license_is_allowed(self) -> None:
        with (
            patch("sys.stderr", new_callable=io.StringIO) as stderr,
            self.assertRaises(SystemExit) as caught,
        ):
            _check_allow_only(
                {"GPL"}, {"MIT License", "BSD License"}, False, _pkg_info()
            )
        _message = (
            "license GPL not in allow-only licenses was found"
            " for package example:1.0.0\n"
            "Allowed licenses must be one of:\n\tBSD License\n\tMIT License\n\n"
        )
        self.assertEqual(stderr.getvalue(), _message)
        self.assertEqual(caught.exception.args, (_message, 1))

    def test_check_allow_only_passes_when_one_license_is_allowed(
        self,
    ) -> None:
        with patch("sys.stderr", new_callable=io.StringIO) as stderr:
            _check_allow_only(
                {"MIT License", "GPL"}, {"MIT License"}, False, _pkg_info()
            )
            _check_allow_only({"MIT License"}, {"MIT"}, True, _pkg_info())
            _check_allow_only({"GPL"}, set(), False, _pkg_info())
        self.assertEqual(stderr.getvalue(), "")
        with (
            patch("sys.stderr", new_callable=io.StringIO),
            self.assertRaises(SystemExit),
        ):
            _check_allow_only({"GPL"}, {"MIT"}, True, _pkg_info())

    def test_checks_reject_falsey_pkg_info(self) -> None:
        checks = (_check_warn_on, _check_fail_on, _check_allow_only)
        for check in checks:
            with (
                self.subTest(check=check.__name__),
                self.assertRaisesRegex(ValueError, "CWE-1287"),
            ):
                check({"MIT License"}, {"MIT License"}, False, {})


class ProcessPackageTests(unittest.TestCase):
    """Unit tests for `_process_package` (the body of the get_packages loop)."""

    @staticmethod
    def _process(
        pkg: Distribution, args: Configuration
    ) -> Union[dict[str, Any], None]:
        return _process_package(
            pkg,
            args,
            ignore_pkgs_as_normalize=_extract_ignore_list(args=args),
            pkgs_as_normalize=_extract_packages_list(args=args),
            fail_on_licenses=_extract_fail_list(args=args),
            allow_only_licenses=_extract_allow_list(args=args),
            warn_on_licenses=_extract_warn_list(args=args),
        )

    def _process_found(
        self, pkg: Distribution, args: Configuration
    ) -> dict[str, Any]:
        pkg_info = self._process(pkg, args)
        self.assertIsNotNone(pkg_info)
        return cast(dict[str, Any], pkg_info)

    def test_process_package_returns_info_with_license(self) -> None:
        pkg = _FakeDistribution("Foo_Bar", "1.0", "MIT License")
        pkg_info = self._process_found(pkg, _args())
        self.assertEqual(pkg_info["name"], "Foo_Bar")
        self.assertEqual(pkg_info["version"], "1.0")
        self.assertEqual(pkg_info["license"], ["MIT License"])

    def test_process_package_filters_out_packages(self) -> None:
        pkg = _FakeDistribution("foo", "1.0", "MIT License")
        cases: dict[str, tuple[Distribution, Configuration]] = {
            "ignore by name": (pkg, _args("--ignore-packages", "foo")),
            "ignore by name:version": (
                pkg,
                _args("--ignore-packages", "foo:1.0"),
            ),
            "not in --packages": (pkg, _args("--packages", "bar")),
            "system package": (_FakeDistribution("pip", "1.0"), _args()),
        }
        for name, (case_pkg, case_args) in cases.items():
            with (
                self.subTest(case=name),
                patch(_CORE_GET_PKG_INFO) as get_pkg_info,
            ):
                self.assertIsNone(self._process(case_pkg, case_args))
                get_pkg_info.assert_not_called()

    def test_process_package_keeps_system_package_with_system(self) -> None:
        pkg = _FakeDistribution("pip", "1.0", "MIT License")
        pkg_info = self._process_found(pkg, _args("--with-system"))
        self.assertEqual(pkg_info["name"], "pip")

    def test_process_package_ignore_wins_over_packages(self) -> None:
        pkg = _FakeDistribution("foo", "1.0", "MIT License")
        args = _args("--packages", "foo", "--ignore-packages", "foo")
        self.assertIsNone(self._process(pkg, args))

    def test_process_package_filters_run_before_checks(self) -> None:
        pkg = _FakeDistribution("foo", "1.0", "MIT License")
        args = _args("--ignore-packages", "foo", "--fail-on=MIT License")
        with patch("sys.stderr", new_callable=io.StringIO) as stderr:
            self.assertIsNone(self._process(pkg, args))
        self.assertEqual(stderr.getvalue(), "")

    def test_process_package_warns_before_failing(self) -> None:
        pkg = _FakeDistribution("foo", "1.0", "MIT License")
        args = _args("--warn-on=MIT License", "--fail-on=MIT License")
        with (
            patch("sys.stderr", new_callable=io.StringIO) as stderr,
            self.assertRaises(SystemExit),
        ):
            self._process(pkg, args)
        self.assertEqual(
            stderr.getvalue(),
            "warn-on license MIT License was found for package foo:1.0\n"
            "fail-on license MIT License was found for package foo:1.0\n",
        )

    def test_process_package_fail_on_wins_over_allow_only(self) -> None:
        pkg = _FakeDistribution("foo", "1.0", "MIT License")
        args = _args("--fail-on=MIT License", "--allow-only=BSD License")
        with (
            patch("sys.stderr", new_callable=io.StringIO) as stderr,
            self.assertRaises(SystemExit),
        ):
            self._process(pkg, args)
        self.assertTrue(stderr.getvalue().startswith("fail-on license"))
        self.assertNotIn("allow-only", stderr.getvalue())

    def test_process_package_rejects_falsey_inputs(self) -> None:
        args = _args()
        pkg = _FakeDistribution("foo", "1.0", "MIT License")
        cases: dict[str, tuple[Any, Any]] = {
            "pkg": (None, args),
            "args": (pkg, None),
        }
        for name, (case_pkg, case_args) in cases.items():
            with (
                self.subTest(falsey=name),
                self.assertRaisesRegex(ValueError, "CWE-1287"),
            ):
                _process_package(
                    case_pkg,
                    case_args,
                    ignore_pkgs_as_normalize=[],
                    pkgs_as_normalize=[],
                    fail_on_licenses=set(),
                    allow_only_licenses=set(),
                    warn_on_licenses=set(),
                )


class GetPackagesRegressionTests(unittest.TestCase):
    """Regression tests for `get_packages` with simulated packages."""

    _PKGS = (
        _FakeDistribution("alpha", "1.0", "MIT License"),
        _FakeDistribution("beta", "2.0", "BSD License"),
        _FakeDistribution(
            "gamma", "3.0", "MIT License", "Apache Software License"
        ),
        _FakeDistribution("pip", "24.0", "MIT License"),
    )

    def _names(self, *argv: str) -> list[str]:
        with patch(_CORE_DISTRIBUTIONS, return_value=iter(self._PKGS)):
            return [
                cast(str, pkg["name"]) for pkg in get_packages(_args(*argv))
            ]

    def test_get_packages_default_skips_system_packages(self) -> None:
        self.assertEqual(self._names(), ["alpha", "beta", "gamma"])

    def test_get_packages_with_system(self) -> None:
        self.assertEqual(
            self._names("--with-system"), ["alpha", "beta", "gamma", "pip"]
        )

    def test_get_packages_ignore_and_select(self) -> None:
        self.assertEqual(
            self._names("--ignore-packages", "beta", "gamma:3.0"), ["alpha"]
        )
        self.assertEqual(
            self._names("--packages", "gamma", "beta"), ["beta", "gamma"]
        )

    def test_get_packages_allow_only_passes(self) -> None:
        self.assertEqual(
            self._names(f"--allow-only=MIT License{LEGACY_TOKEN}BSD License"),
            ["alpha", "beta", "gamma"],
        )

    def test_get_packages_warn_on_keeps_going(self) -> None:
        with patch("sys.stderr", new_callable=io.StringIO) as stderr:
            names = self._names("--warn-on=MIT License")
        self.assertEqual(names, ["alpha", "beta", "gamma"])
        self.assertEqual(
            stderr.getvalue(),
            "warn-on license MIT License was found for package alpha:1.0\n"
            "warn-on license MIT License was found for package gamma:3.0\n",
        )

    def test_get_packages_fail_on_stops_at_the_failing_package(self) -> None:
        with (
            patch(_CORE_DISTRIBUTIONS, return_value=iter(self._PKGS)),
            patch("sys.stderr", new_callable=io.StringIO) as stderr,
        ):
            packages = get_packages(_args("--fail-on=BSD License"))
            self.assertEqual(next(packages)["name"], "alpha")
            with self.assertRaises(SystemExit):
                next(packages)
        self.assertEqual(
            stderr.getvalue(),
            "fail-on license BSD License was found for package beta:2.0\n",
        )

    def test_get_packages_allow_only_partial_match_fails(self) -> None:
        with (
            patch("sys.stderr", new_callable=io.StringIO) as stderr,
            self.assertRaises(SystemExit),
        ):
            self._names("--partial-match", "--allow-only=MIT")
        self.assertIn("for package beta:2.0", stderr.getvalue())

    def test_get_packages_reports_when_nothing_is_found(self) -> None:
        with patch("sys.stderr", new_callable=io.StringIO) as stderr:
            names = self._names("--packages", "missing")
        self.assertEqual(names, [])
        self.assertIn(
            "no packages found in the environment of", stderr.getvalue()
        )
