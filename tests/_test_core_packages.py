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


"""Unit tests for the package filter helpers of piplicenses.core (GHI #417).

These helpers are internal (not part of `__all__`), and are imported here
explicitly only for unit testing.
"""

from piplicenses.cli import Configuration
from piplicenses.core import SYSTEM_PACKAGES, _should_skip_package

from . import unittest

_NORMAL_PACKAGE = "some-normal-package"


class ShouldSkipPackageDefaultsTests(unittest.TestCase):
    """The optional arguments of `_should_skip_package` use the defaults."""

    def _names(self) -> list[str]:
        """Return a normal package name and every system package name."""
        return [_NORMAL_PACKAGE, *SYSTEM_PACKAGES]

    def test_without_conf_matches_default_configuration(self) -> None:
        """No `conf` gives the same result as a default `Configuration()`."""
        for name in self._names():
            name_and_version = f"{name}:1.0"
            with self.subTest(name=name):
                self.assertEqual(
                    _should_skip_package(name, name_and_version),
                    _should_skip_package(
                        name, name_and_version, Configuration()
                    ),
                )

    def test_include_from_system_override_matches_configuration(self) -> None:
        """The `include_from_system` override acts like the `conf` value."""
        conf = Configuration(include_from_system=True)
        for name in self._names():
            name_and_version = f"{name}:1.0"
            with self.subTest(name=name):
                self.assertEqual(
                    _should_skip_package(
                        name, name_and_version, include_from_system=True
                    ),
                    _should_skip_package(name, name_and_version, conf),
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
