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
explicitly only for unit testing. As they are part of `piplicenses.core`,
they are tested with a `Configuration` (not with parsed CLI arguments).
"""

import io
import os
from importlib.metadata import Distribution
from pathlib import Path
from typing import Any, Union, cast

# now import patch from unittest
from unittest.mock import patch

# now import test fixtures
from piplicenses.cli import Configuration, FromArg
from piplicenses.constants import LEGACY_TOKEN
from piplicenses.core import (
    SYSTEM_PACKAGES,
    _can_skip_unselected_package,
    _check_allow_only,
    _check_fail_on,
    _check_warn_on,
    _extract_ignored_set,
    _extract_selected_set,
    _filter_license_input,
    _is_excluded_system_package,
    _is_ignored_package,
    _process_package,
    _should_warn_on,
    _trigger_warn_on,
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


def _conf(**overrides: Any) -> Configuration:
    """Build a Configuration (licenses always from classifiers)."""
    return Configuration(**{"from_": FromArg.CLASSIFIER, **overrides})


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


class ExtractHelperTests(unittest.TestCase):
    """Unit tests for the `_extract_<x>_set` helpers."""

    def test_extract_ignored_set_normalizes_names_and_versions(self) -> None:
        conf = _conf(ignore_packages={"Foo_Bar", "Baz.Qux:1.0"})
        result = _extract_ignored_set(conf=conf)
        self.assertEqual(len(result), 2)
        self.assertEqual(set(result), {"foo-bar", "baz-qux:1.0"})
        self.assertEqual(set(_extract_ignored_set(conf)), set(result))

    def test_extract_selected_set_normalizes_and_deduplicates(self) -> None:
        conf = _conf(packages={"Foo_Bar", "foo-bar", "baz"})
        result = _extract_selected_set(conf=conf)
        self.assertEqual(len(result), 2)
        self.assertEqual(set(result), {"foo-bar", "baz"})
        self.assertEqual(set(_extract_selected_set(conf)), set(result))

    def test_extract_defaults_are_empty(self) -> None:
        self.assertEqual(_extract_ignored_set(conf=_conf()), [])
        self.assertEqual(_extract_selected_set(conf=_conf()), [])

    def test_extract_ignored_set_dynamic_calling_convention(self) -> None:
        conf = _conf(ignore_packages={"Foo_Bar"})
        from_conf = _extract_ignored_set(conf=conf)
        from_keyword = _extract_ignored_set(
            conf=None, ignore_packages=conf.ignore_packages
        )
        self.assertEqual(from_conf, ["foo-bar"])
        self.assertEqual(from_keyword, from_conf)
        # the keyword override wins over the value of conf
        self.assertEqual(
            _extract_ignored_set(conf, ignore_packages=["Baz:1.0"]),
            ["baz:1.0"],
        )
        # ... even when the override is empty
        self.assertEqual(_extract_ignored_set(conf, ignore_packages=[]), [])
        # no conf and no override: nothing to ignore
        self.assertEqual(_extract_ignored_set(), [])
        self.assertEqual(_extract_ignored_set(conf=None), [])

    def test_extract_selected_set_dynamic_calling_convention(self) -> None:
        conf = _conf(packages={"Foo_Bar"})
        from_conf = _extract_selected_set(conf=conf)
        from_keyword = _extract_selected_set(conf=None, packages=conf.packages)
        self.assertEqual(from_conf, ["foo-bar"])
        self.assertEqual(from_keyword, from_conf)
        # the keyword override wins over the value of conf
        self.assertEqual(
            _extract_selected_set(conf, packages=["Baz", "baz"]), ["baz"]
        )
        # ... even when the override is empty
        self.assertEqual(_extract_selected_set(conf, packages=[]), [])
        # no conf and no override: nothing is selected
        self.assertEqual(_extract_selected_set(), [])
        self.assertEqual(_extract_selected_set(conf=None), [])

    def test_filter_license_input_is_used_for_license_values(self) -> None:
        _value = LEGACY_TOKEN.join(["MIT License", " BSD License ", ""])
        self.assertEqual(
            _filter_license_input({_value, None}),  # type: ignore[arg-type]
            {"MIT License", "BSD License"},
        )
        self.assertEqual(_filter_license_input(None), set())
        self.assertEqual(_filter_license_input(set()), set())


class PackageFilterHelperTests(unittest.TestCase):
    """Unit tests for the package filter predicates."""

    def test_is_ignored_package_by_name_or_name_and_version(self) -> None:
        def _ignored(pkg_name_and_version: str, *values: str) -> bool:
            return _is_ignored_package(
                "foo",
                pkg_name_and_version,
                ignore_pkgs_as_normalize=list(values),
            )

        self.assertTrue(_ignored("foo:1.0", "foo"))
        self.assertTrue(_ignored("foo:1.0", "foo:1.0"))
        self.assertFalse(_ignored("foo:1.0", "foo:2.0"))
        self.assertFalse(_ignored("foo:1.0"))

    def test_is_ignored_package_uses_conf(self) -> None:
        conf = _conf(ignore_packages={"Foo", "bar:2.0"})
        self.assertTrue(_is_ignored_package("foo", "foo:1.0", conf=conf))
        self.assertTrue(_is_ignored_package("bar", "bar:2.0", conf=conf))
        self.assertFalse(_is_ignored_package("bar", "bar:1.0", conf=conf))
        # the already normalized values win over conf
        self.assertFalse(
            _is_ignored_package(
                "foo", "foo:1.0", conf=conf, ignore_pkgs_as_normalize=[]
            )
        )
        # nothing to match without conf nor values
        self.assertFalse(_is_ignored_package("foo", "foo:1.0"))

    def test_is_ignored_package_rejects_bad_names(self) -> None:
        bad_values: tuple[Any, ...] = ("", None, 1, b"foo", ["foo"])
        for bad in bad_values:
            with self.subTest(bad=bad):
                self.assertFalse(
                    _is_ignored_package(
                        bad, "foo:1.0", ignore_pkgs_as_normalize=["foo"]
                    )
                )
                self.assertFalse(
                    _is_ignored_package(
                        "foo", bad, ignore_pkgs_as_normalize=["foo"]
                    )
                )
                self.assertFalse(
                    _is_ignored_package(
                        bad, bad, ignore_pkgs_as_normalize=["foo"]
                    )
                )

    def test_can_skip_unselected_package(self) -> None:
        self.assertFalse(_can_skip_unselected_package("foo", []))
        self.assertFalse(_can_skip_unselected_package("foo", ["foo", "bar"]))
        self.assertTrue(_can_skip_unselected_package("baz", ["foo", "bar"]))

    def test_is_excluded_system_package(self) -> None:
        self.assertTrue(_is_excluded_system_package("pip", False))
        self.assertFalse(_is_excluded_system_package("pip", True))
        self.assertFalse(_is_excluded_system_package("not-a-system", False))
        self.assertIn("pip", SYSTEM_PACKAGES)


class LicenseCheckHelperTests(unittest.TestCase):
    """Unit tests for the warn-on, fail-on and allow-only checks."""

    def test_should_warn_on_returns_the_licenses_to_warn_about(self) -> None:
        self.assertEqual(
            _should_warn_on(
                {"MIT License", "BSD License"}, {"mit license"}, False
            ),
            {"MIT License"},
        )
        self.assertEqual(
            _should_warn_on({"MIT License"}, {"MIT"}, True), {"MIT License"}
        )

    def test_should_warn_on_returns_nothing_without_a_match(self) -> None:
        self.assertEqual(
            _should_warn_on({"MIT License"}, {"MIT"}, False), set()
        )
        self.assertEqual(
            _should_warn_on({"MIT License"}, {"GPL"}, True), set()
        )
        self.assertEqual(_should_warn_on({"MIT License"}, set(), False), set())
        self.assertEqual(_should_warn_on({"MIT License"}, set(), True), set())

    def test_should_warn_on_has_no_side_effects(self) -> None:
        with patch("sys.stderr", new_callable=io.StringIO) as stderr:
            _should_warn_on({"MIT License"}, {"MIT License"}, False)
        self.assertEqual(stderr.getvalue(), "")

    def test_trigger_warn_on_writes_warning(self) -> None:
        with patch("sys.stderr", new_callable=io.StringIO) as stderr:
            _trigger_warn_on({"MIT License"}, _pkg_info())
        self.assertEqual(
            stderr.getvalue(),
            "warn-on license MIT License was found for package example:1.0.0\n",
        )

    def test_trigger_warn_on_sorts_and_joins_with_legacy_token(self) -> None:
        with patch("sys.stderr", new_callable=io.StringIO) as stderr:
            _trigger_warn_on({"MIT License", "BSD License"}, _pkg_info())
        self.assertEqual(
            stderr.getvalue(),
            "warn-on license BSD License; MIT License"
            " was found for package example:1.0.0\n",
        )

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

    def test_check_warn_on_delegates_evaluation_and_action(self) -> None:
        with (
            patch("piplicenses.core._should_warn_on") as should_warn_on,
            patch("piplicenses.core._trigger_warn_on") as trigger_warn_on,
        ):
            should_warn_on.return_value = set()
            _check_warn_on({"MIT License"}, {"MIT"}, False, _pkg_info())
            trigger_warn_on.assert_not_called()
            should_warn_on.return_value = {"MIT License"}
            pkg_info = _pkg_info()
            _check_warn_on({"MIT License"}, {"MIT"}, True, pkg_info)
            should_warn_on.assert_called_with({"MIT License"}, {"MIT"}, True)
            trigger_warn_on.assert_called_once_with({"MIT License"}, pkg_info)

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

    def test_check_fail_on_joins_with_legacy_token(self) -> None:
        with (
            patch("sys.stderr", new_callable=io.StringIO) as stderr,
            self.assertRaises(SystemExit),
        ):
            _check_fail_on(
                {"MIT License", "BSD License"},
                {"MIT License", "BSD License"},
                False,
                _pkg_info(),
            )
        self.assertEqual(
            stderr.getvalue(),
            "fail-on license BSD License; MIT License"
            " was found for package example:1.0.0\n",
        )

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

    def test_check_allow_only_joins_with_legacy_token(self) -> None:
        with (
            patch("sys.stderr", new_callable=io.StringIO) as stderr,
            self.assertRaises(SystemExit),
        ):
            _check_allow_only(
                {"GPL", "LGPL"}, {"MIT License"}, False, _pkg_info()
            )
        self.assertTrue(
            stderr.getvalue().startswith(
                "license GPL; LGPL not in allow-only licenses was found"
            )
        )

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
        pkg: Distribution, conf: Configuration
    ) -> Union[dict[str, Any], None]:
        return _process_package(
            pkg,
            conf,
            ignore_pkgs_as_normalize=_extract_ignored_set(conf=conf),
            pkgs_as_normalize=_extract_selected_set(conf=conf),
            fail_on_licenses=_filter_license_input(conf.fail_on),
            allow_only_licenses=_filter_license_input(conf.allow_only),
            warn_on_licenses=_filter_license_input(conf.warn_on),
        )

    def _process_found(
        self, pkg: Distribution, conf: Configuration
    ) -> dict[str, Any]:
        pkg_info = self._process(pkg, conf)
        self.assertIsNotNone(pkg_info)
        return cast(dict[str, Any], pkg_info)

    def test_process_package_returns_info_with_license(self) -> None:
        pkg = _FakeDistribution("Foo_Bar", "1.0", "MIT License")
        pkg_info = self._process_found(pkg, _conf())
        self.assertEqual(pkg_info["name"], "Foo_Bar")
        self.assertEqual(pkg_info["version"], "1.0")
        self.assertEqual(pkg_info["license"], ["MIT License"])

    def test_process_package_filters_out_packages(self) -> None:
        pkg = _FakeDistribution("foo", "1.0", "MIT License")
        cases: dict[str, tuple[Distribution, Configuration]] = {
            "ignore by name": (pkg, _conf(ignore_packages={"foo"})),
            "ignore by name:version": (
                pkg,
                _conf(ignore_packages={"foo:1.0"}),
            ),
            "not in --packages": (pkg, _conf(packages={"bar"})),
            "system package": (_FakeDistribution("pip", "1.0"), _conf()),
        }
        for name, (case_pkg, case_conf) in cases.items():
            with (
                self.subTest(case=name),
                patch(_CORE_GET_PKG_INFO) as get_pkg_info,
            ):
                self.assertIsNone(self._process(case_pkg, case_conf))
                get_pkg_info.assert_not_called()

    def test_process_package_keeps_system_package_with_system(self) -> None:
        pkg = _FakeDistribution("pip", "1.0", "MIT License")
        pkg_info = self._process_found(pkg, _conf(include_from_system=True))
        self.assertEqual(pkg_info["name"], "pip")

    def test_process_package_ignore_wins_over_packages(self) -> None:
        pkg = _FakeDistribution("foo", "1.0", "MIT License")
        conf = _conf(packages={"foo"}, ignore_packages={"foo"})
        self.assertIsNone(self._process(pkg, conf))

    def test_process_package_filters_run_before_checks(self) -> None:
        pkg = _FakeDistribution("foo", "1.0", "MIT License")
        conf = _conf(ignore_packages={"foo"}, fail_on={"MIT License"})
        with patch("sys.stderr", new_callable=io.StringIO) as stderr:
            self.assertIsNone(self._process(pkg, conf))
        self.assertEqual(stderr.getvalue(), "")

    def test_process_package_warns_before_failing(self) -> None:
        pkg = _FakeDistribution("foo", "1.0", "MIT License")
        conf = _conf(warn_on={"MIT License"}, fail_on={"MIT License"})
        with (
            patch("sys.stderr", new_callable=io.StringIO) as stderr,
            self.assertRaises(SystemExit),
        ):
            self._process(pkg, conf)
        self.assertEqual(
            stderr.getvalue(),
            "warn-on license MIT License was found for package foo:1.0\n"
            "fail-on license MIT License was found for package foo:1.0\n",
        )

    def test_process_package_fail_on_wins_over_allow_only(self) -> None:
        pkg = _FakeDistribution("foo", "1.0", "MIT License")
        conf = _conf(fail_on={"MIT License"}, allow_only={"BSD License"})
        with (
            patch("sys.stderr", new_callable=io.StringIO) as stderr,
            self.assertRaises(SystemExit),
        ):
            self._process(pkg, conf)
        self.assertTrue(stderr.getvalue().startswith("fail-on license"))
        self.assertNotIn("allow-only", stderr.getvalue())

    def test_process_package_rejects_falsey_inputs(self) -> None:
        conf = _conf()
        pkg = _FakeDistribution("foo", "1.0", "MIT License")
        cases: dict[str, tuple[Any, Any]] = {
            "pkg": (None, conf),
            "conf": (pkg, None),
        }
        for name, (case_pkg, case_conf) in cases.items():
            with (
                self.subTest(falsey=name),
                self.assertRaisesRegex(ValueError, "CWE-1287"),
            ):
                _process_package(
                    case_pkg,
                    case_conf,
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

    def _names(self, **overrides: Any) -> list[str]:
        with patch(_CORE_DISTRIBUTIONS, return_value=iter(self._PKGS)):
            return [
                cast(str, pkg["name"])
                for pkg in get_packages(_conf(**overrides))
            ]

    def test_get_packages_default_skips_system_packages(self) -> None:
        self.assertEqual(self._names(), ["alpha", "beta", "gamma"])

    def test_get_packages_with_system(self) -> None:
        self.assertEqual(
            self._names(include_from_system=True),
            ["alpha", "beta", "gamma", "pip"],
        )

    def test_get_packages_ignore_and_select(self) -> None:
        self.assertEqual(
            self._names(ignore_packages={"beta", "gamma:3.0"}), ["alpha"]
        )
        self.assertEqual(
            self._names(packages={"gamma", "beta"}), ["beta", "gamma"]
        )

    def test_get_packages_allow_only_passes(self) -> None:
        self.assertEqual(
            self._names(allow_only={f"MIT License{LEGACY_TOKEN}BSD License"}),
            ["alpha", "beta", "gamma"],
        )

    def test_get_packages_license_options_may_be_none(self) -> None:
        self.assertEqual(
            self._names(fail_on=None, allow_only=None, warn_on=None),
            ["alpha", "beta", "gamma"],
        )

    def test_get_packages_warn_on_keeps_going(self) -> None:
        with patch("sys.stderr", new_callable=io.StringIO) as stderr:
            names = self._names(warn_on={"MIT License"})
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
            packages = get_packages(_conf(fail_on={"BSD License"}))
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
            self._names(partial_match=True, allow_only={"MIT"})
        self.assertIn("for package beta:2.0", stderr.getvalue())

    def test_get_packages_reports_when_nothing_is_found(self) -> None:
        with patch("sys.stderr", new_callable=io.StringIO) as stderr:
            names = self._names(packages={"missing"})
        self.assertEqual(names, [])
        self.assertIn(
            "no packages found in the environment of", stderr.getvalue()
        )
