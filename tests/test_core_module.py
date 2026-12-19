# tests.test_core_module
#
# MIT License
#
# Copyright (c) 2026 Mr. Walls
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


"""Test harness for core modules.

This module tests the internal components of `piplicenses.core` and their
helpers.

1. Test the package filter of get_packages (core._should_skip_package).
2. Test the filtering helpers of get_packages (GHI #511): identify, extract,
   ignore, select and system-package filters (tests._test_core_filtering).

"""

from . import unittest

# MARK: Test Classes
from ._test_core_filtering import (
    CanSkipExcludedSystemPackageTests,  # noqa: F401 -- Import as part of test API
    CanSkipUnselectedPackageTests,  # noqa: F401 -- Import as part of test API
    ExtractIgnoredSetTests,  # noqa: F401 -- Import as part of test API
    ExtractSelectedSetTests,  # noqa: F401 -- Import as part of test API
    IdentifyPackageTests,  # noqa: F401 -- Import as part of test API
    IsIgnoredPackageTests,  # noqa: F401 -- Import as part of test API
    ShouldSkipPackageTests,  # noqa: F401 -- Import as part of test API
)
from ._test_core_packages import (
    ShouldSkipPackageDefaultsTests,  # noqa: F401 -- Import as part of test API
)

if __name__ == "__main__":
    # Run tests with unittest
    unittest.main(verbosity=2)
