# tests.test_record_path_security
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

import re
import tempfile
from email import message
from importlib.metadata import Distribution, PackagePath
from pathlib import Path
from typing import Union
from unittest.mock import MagicMock

from piplicenses import (
    LEGACY_LICENSE_BY_FILE_PATTERN,
    LICENSE_UNKNOWN,
)
from piplicenses.core import (
    _get_pkg_included_file,
    _get_pkg_license_texts_from_disk,
    _pkg_trusted_root,
)

from . import unittest


def _mock_distribution(
    root: Path,
    paths: list[str],
    *,
    name: str = "demo-package",
    version: str = "1.2.3",
    summary: str = "A test distribution",
    requires: Union[list[str], None] = None,
) -> Distribution:
    metadata = message.Message()
    metadata["Metadata-Version"] = "2.1"  # older for more complexity
    metadata["Name"] = name
    metadata["Version"] = version
    metadata["Summary"] = summary

    if not requires:
        requires = []

    for requirement in requires:
        metadata["Requires-Dist"] = requirement

    raw_metadata = metadata.as_string()

    distribution = MagicMock(spec=Distribution)
    distribution.metadata = metadata
    distribution.version = version
    distribution.requires = list(requires)
    distribution.files = tuple(PackagePath(path) for path in paths)
    distribution._path = root

    def locate_file(path: Union[str, Path]) -> Path:
        return root / str(path)

    def read_text(filename: str) -> Union[str, None]:
        if filename in {"METADATA", "PKG-INFO"}:
            return raw_metadata
        return None

    distribution.locate_file.side_effect = locate_file
    distribution.read_text.side_effect = read_text
    return distribution


class RecordPathSecurityTests(unittest.TestCase):
    def test_record_traversal_does_not_read_outside_distribution(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "site-packages"
            root.mkdir()
            outside = Path(temp_dir) / "outside" / "LICENSE"
            outside.parent.mkdir()
            outside.write_text("outside content", encoding="utf-8")
            distribution = _mock_distribution(root, ["../outside/LICENSE"])

            included_file, contents = _get_pkg_included_file(
                distribution, r"LICENSE"
            )

        self.assertIsNone(included_file)
        self.assertEqual(contents, LICENSE_UNKNOWN)

    @unittest.expectedFailure  # morally some trusted absolute paths should be allowed
    def test_license_file_matching_uses_full_relative_path(self) -> None:
        _expected_content = "nested content"
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "site-packages"
            nested_license = (
                root / "demo-1.0.dist-info" / "licenses" / "docs" / "LICENSE"
            )
            nested_license.parent.mkdir(parents=True)
            nested_license.write_text(_expected_content, encoding="utf-8")
            distribution = _mock_distribution(
                root, ["demo-1.0.dist-info/licenses/docs/LICENSE"]
            )

            included_file, contents = _get_pkg_included_file(
                distribution,
                "LICENSE",
            )

        self.assertIsNotNone(included_file)
        self.assertEqual(contents, _expected_content)

    def test_symlink_to_outside_distribution_is_rejected(self) -> None:
        _unexpected_content = "outside content"
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "site-packages"
            license_dir = root / "demo-1.0.dist-info" / "licenses"
            license_dir.mkdir(parents=True)
            outside = Path(temp_dir) / "outside.LICENSE"
            outside.write_text("outside content", encoding="utf-8")
            license_link = license_dir / "LICENSE"
            try:
                license_link.symlink_to(outside)
            except (NotImplementedError, OSError) as exc:
                self.skipTest(f"symlinks are unavailable: {exc}")
            distribution = _mock_distribution(
                root, ["demo-1.0.dist-info/licenses/LICENSE"]
            )

            included_file, contents = _get_pkg_included_file(
                distribution,
                "LICENSE",
            )

        self.assertIsNone(included_file)
        self.assertEqual(contents, LICENSE_UNKNOWN)

    def test_valid_package_relative_license_is_read(self) -> None:
        _expected_filename: str = "LICENSE.txt"
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "site-packages"
            info_dir = root / "demo-1.0.dist-info"
            license_path = info_dir / "licenses" / _expected_filename
            license_path.parent.mkdir(parents=True)
            license_path.write_text("license text", encoding="utf-8")
            self.assertTrue(
                license_path.is_file(),
                "Failed to generate test fixture correctly (not a file)",
            )  # Checks that path was created before mocking a distribution around it.
            self.assertIn(
                _expected_filename,
                str(license_path.resolve()),
            )
            distribution = _mock_distribution(
                root,
                [f"{info_dir.name}/licenses/{_expected_filename}"],
            )
            distribution._path = info_dir  # type: ignore[attr-defined]
            # check raw locate_file matches
            self.assertIsNotNone(distribution.locate_file(_expected_filename))
            self.assertIsNotNone(
                distribution.locate_file(str(license_path.resolve()))
            )
            self.assertTrue(
                distribution.locate_file(
                    str(license_path.resolve())
                ).is_file(),
                "Failed to generate test fixture correctly (bad location)",
            )
            self.assertIn(
                _expected_filename,
                str(distribution.locate_file(str(license_path.resolve()))),
            )
            self.assertTrue(
                re.compile(LEGACY_LICENSE_BY_FILE_PATTERN).match(
                    distribution.locate_file(str(license_path.resolve())).name
                ),
                "Filename filtering does not match!",
            )
            self.assertEqual(
                _pkg_trusted_root(distribution, None),
                root.resolve(),
            )
            included_file, contents = _get_pkg_included_file(
                distribution,
                LEGACY_LICENSE_BY_FILE_PATTERN,
            )
            license_texts = _get_pkg_license_texts_from_disk(
                distribution,
                [LEGACY_LICENSE_BY_FILE_PATTERN],
            )

            self.assertEqual(included_file, str(license_path.resolve()))
            self.assertEqual(contents, "license text")
            self.assertEqual(license_texts, ["license text"])


if __name__ == "__main__":
    unittest.main()
