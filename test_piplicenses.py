# vim:fenc=utf-8 ff=unix ft=python ts=4 sw=4 sts=4 si et
from __future__ import annotations

import copy
import email
import json
import os
import re
import sys
import tempfile
import unittest
import venv
import warnings
from contextlib import redirect_stderr
from enum import Enum, auto
from importlib.metadata import Distribution
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, Union
from unittest.mock import (
    MagicMock,
    Mock,  # used by LoadConfigFromFileTests
    patch,  # used by LoadConfigFromFileTests
)

import docutils.frontend
import docutils.parsers.rst
import docutils.utils
import tomli_w
from prettytable import HRuleStyle

import piplicenses
from piplicenses import (
    DEFAULT_OUTPUT_FIELDS,
    LICENSE_UNKNOWN,
    SYSTEM_PACKAGES,
    __pkgname__,
    __version__,
    create_licenses_table,
    create_output_string,
    create_warn_string,
    factory_styled_table_with_args,
    find_license_from_classifier,
    get_output_fields,
    get_packages,
    get_sortby,
    load_config_from_file,
    normalize_pkg_name,
    normalize_pkg_name_and_version,
    normalize_version,
    output_colored,
    save_if_needs,
    select_license_by_source,
)

# CHANGED in v6.0.1
# GHI-81 -- EXPERIMENTAL exact import module subject to change
# Specifically "piplicenses.sorting" (the name) is WIP and may be the wrong module name
from piplicenses.sorting import (
    case_insensitive_partial_match_set_diff,
    case_insensitive_partial_match_set_intersect,
    case_insensitive_set_diff,
    case_insensitive_set_intersect,
)

# GHI-316 -- EXPERIMENTAL exact import module subject to change
if "6.0." in __version__:
    # DEPRECIATED in v6.0+ (but part of legacy API)
    # the following are ONLY imported from part
    # of the pip licenses module to ensure no regressions when
    # migrating to version 6.0 (and SUBJECT TO REMOVAL in v6.1+)
    from piplicenses import (
        CompatibleArgumentParser,
        FromArg,
        create_parser,  # DEPRECIATED in v6.0+ (import from piplicenses.cli instead)
        enum_key_to_value,
        extract_homepage,  # DEPRECIATED in v6.0.0 (import from piplicenses.core instead)
        extract_urls,  # DEPRECIATED in v6.0.0 (import from piplicenses.core instead)
        value_to_enum_key,
    )
else:  # WIP DO NOT RELEASE 6.1 with this
    from piplicenses.cli import (
        CompatibleArgumentParser,
        create_parser,
    )
    from piplicenses.cli.pseudo_choices import (
        FromArg,
        enum_key_to_value,
        value_to_enum_key,
    )

    # these are considered stable in v6.0.0b14+
    from piplicenses.core import (
        extract_homepage,
        extract_urls,
    )

# GHI-81 -- EXPERIMENTAL exact import module subject to change
from piplicenses.cli.config import Configuration
from piplicenses.core import (
    _filter_string,
    extract_authors,
    extract_maintainers,
)
from piplicenses.output.tables import _handle_multiple_value_field

if TYPE_CHECKING:  # TODO: refactor to bridge module for PEP-749 changes
    if sys.version_info >= (3, 10):
        from importlib.metadata._meta import PackageMetadata
    else:
        from email.message import Message as PackageMetadata
    if sys.version_info >= (3, 15):
        from importlib.metadata import SimplePath
    else:
        from importlib.metadata import _SimplePath as SimplePath
    from prettytable import PrettyTable

UNICODE_APPENDIX = ""
with open("tests/fixtures/unicode_characters.txt", encoding="utf-8") as f:
    # Read from external file considering a terminal that cannot handle "emoji"
    UNICODE_APPENDIX = f.readline().replace("\n", "")


def importlib_metadata_distributions_mocked(
    *args: Any, **kwargs: Any
) -> list[Distribution]:
    class DistributionMocker(Distribution):
        def __init__(self, orig_dist: Distribution) -> None:
            self.__dist = orig_dist

        @property
        def metadata(self) -> PackageMetadata:
            return EmailMessageMocker(self.__dist.metadata)

        if sys.version_info >= (3, 15):

            def locate_file(
                self,
                path: Union[str, os.PathLike[str]],
            ) -> SimplePath:
                if self.__dist:
                    return self.__dist.locate_file(path)
                raise NotImplementedError("Mocker is not able to do that.")

            def read_text(self, filename: str) -> Union[str, None]:
                if self.__dist:
                    return self.__dist.read_text(filename)
                return None

    class EmailMessageMocker(email.message.Message):
        def __init__(self, orig_msg: PackageMetadata) -> None:
            self.__msg = orig_msg

        def __getattr__(self, attr: str) -> Any:  # noqa: ANN401
            return getattr(self.__msg, attr)

        # Morally, the return type should be `email.message.Message._HeaderType | None`
        # Mocking with Any
        def __getitem__(self, key: str) -> Any:  # noqa: ANN401  # ty: ignore[invalid-method-override]
            if key.lower() == "name":
                return self.__msg["name"] + " " + UNICODE_APPENDIX
            return self.__msg[key]

    packages = list(importlib_metadata_distributions_orig(*args, **kwargs))
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        packages[-1] = DistributionMocker(packages[-1])  # type: ignore[abstract]
    return packages


importlib_metadata_distributions_orig = (
    piplicenses.importlib_metadata.distributions
    if "6.0." in __version__
    else piplicenses.core.importlib_metadata.distributions
)


class FilterStringTests(unittest.TestCase):
    def test_preserves_encodable_characters(self) -> None:
        cases = [
            ("", "ascii", ""),
            ("caf\u00e9 \U0001f600", "ascii", "caf "),
            ("caf\u00e9 \U0001f600", "latin-1", "caf\u00e9 "),
            ("\U0001f600", "ascii", ""),
            ("caf\u00e9 \U0001f600", "utf-8", "caf\u00e9 \U0001f600"),
            ("caf\u00e9 \U0001f600", "utf-16", "caf\u00e9 \U0001f600"),
            ("\u00a5\u203e", "shift_jis", "\u00a5\u203e"),
            ("\u00a5\U0001f600\u203e", "shift_jis", "\u00a5\u203e"),
            ("\u301c\u2212", "cp932", "\u301c\u2212"),
            ("\u301c\U0001f600\u2212", "cp932", "\u301c\u2212"),
            ("\u65e5\U0001f600\u672c", "iso2022_jp", "\u65e5\u672c"),
            ("\u00ca\u0304\U0001f600", "big5hkscs", "\u00ca\u0304"),
            (
                "\U0001f600\u304b\u309a\U0001f600",
                "shift_jis_2004",
                "\u304b\u309a",
            ),
        ]
        for item, encoding, expected in cases:
            with self.subTest(item=item, encoding=encoding):
                self.assertEqual(expected, _filter_string(item, encoding))


class CommandLineTestCase(unittest.TestCase):
    parser = create_parser()

    @classmethod
    def setUpClass(cls) -> None:
        cls.parser = create_parser()


class TestGetLicenses(CommandLineTestCase):
    def _create_pkg_name_columns(self, table: PrettyTable) -> list:
        _list_DEFAULT_OUTPUT_FIELDS = list(
            DEFAULT_OUTPUT_FIELDS
        )  # cast to list for .index()
        index = _list_DEFAULT_OUTPUT_FIELDS.index("Name")

        # XXX: access to private API
        rows = copy.deepcopy(table.rows)
        pkg_name_columns = [row[index] for row in rows]

        return pkg_name_columns

    def _create_license_columns(
        self, table: PrettyTable, output_fields: list
    ) -> list:
        index = output_fields.index("License")

        # XXX: access to private API
        rows = copy.deepcopy(table.rows)
        pkg_name_columns = [row[index] for row in rows]

        return pkg_name_columns

    # from https://stackoverflow.com/questions/12883428/ ...
    # ... how-to-parse-restructuredtext-in-python
    @staticmethod
    def check_rst(text: str) -> None:
        parser = docutils.parsers.rst.Parser()
        component = docutils.parsers.rst.Parser
        settings = docutils.frontend.get_default_settings(
            component  # type: ignore[arg-type]  # https://sourceforge.net/p/docutils/patches/216/
        )
        settings.halt_level = 3
        document = docutils.utils.new_document("<rst-doc>", settings=settings)
        parser.parse(text, document)

    def test_with_empty_args(self) -> None:
        empty_args: list[str] = []
        args = self.parser.parse_args(empty_args)
        table = create_licenses_table(args)

        self.assertIn("l", table.align.values())
        self.assertFalse(table.border)
        self.assertTrue(table.header)
        self.assertEqual("+", table.junction_char)
        self.assertEqual(HRuleStyle.FRAME, table.hrules)

        output_fields = get_output_fields(args)
        self.assertEqual(
            output_fields, list(DEFAULT_OUTPUT_FIELDS) + ["License"]
        )
        self.assertNotIn("Author", output_fields)
        self.assertNotIn("URL", output_fields)

        pkg_name_columns = self._create_pkg_name_columns(table)
        for sys_pkg in SYSTEM_PACKAGES:
            self.assertNotIn(sys_pkg, pkg_name_columns)

        sortby = get_sortby(args)
        self.assertEqual("Name", sortby)

        output_string = create_output_string(args)
        self.assertNotIn("<table>", output_string)

    def test_from_meta(self) -> None:
        from_args = ["--from=meta"]
        args = self.parser.parse_args(from_args)

        output_fields = get_output_fields(args)
        self.assertIn("License", output_fields)

        table = create_licenses_table(args, output_fields)
        license_columns = self._create_license_columns(table, output_fields)
        license_notation_as_meta = "MIT"
        self.assertIn(license_notation_as_meta, license_columns)

    def test_from_classifier(self) -> None:
        from_args = ["--from=classifier"]
        args = self.parser.parse_args(from_args)
        output_fields = get_output_fields(args)
        table = create_licenses_table(args, output_fields)

        self.assertIn("License", output_fields)

        license_columns = self._create_license_columns(table, output_fields)
        license_notation_as_classifier = "MIT License"
        self.assertIn(license_notation_as_classifier, license_columns)

    def test_from_mixed(self) -> None:
        from_args = ["--from=mixed"]
        args = self.parser.parse_args(from_args)
        output_fields = get_output_fields(args)
        table = create_licenses_table(args, output_fields)

        self.assertIn("License", output_fields)

        license_columns = self._create_license_columns(table, output_fields)
        # Depending on the condition "MIT" or "BSD" etc.
        license_notation_as_classifier = "MIT License"
        self.assertIn(license_notation_as_classifier, license_columns)

    def test_from_expression(self) -> None:
        from_args = ["--from=expression"]
        args = self.parser.parse_args(from_args)
        output_fields = get_output_fields(args)
        table = create_licenses_table(args, output_fields)

        self.assertIn("License", output_fields)

        license_columns = self._create_license_columns(table, output_fields)
        license_notation_as_expression = "MIT"
        # TODO enable assert once a dependency uses 'License-Expression'
        # TODO (maybe black)
        # self.assertIn(license_notation_as_expression, license_columns)

    def test_from_all(self) -> None:  # this test is known to be fragile
        from_args = ["--from=all"]
        args = self.parser.parse_args(from_args)
        output_fields = get_output_fields(args)
        table = create_licenses_table(args, output_fields)

        self.assertIn("License-Metadata", output_fields)
        self.assertIn("License-Classifier", output_fields)
        self.assertIn("License-Expression", output_fields)

        index_license_meta = output_fields.index("License-Metadata")
        license_meta = sorted([row[index_license_meta] for row in table.rows])

        index_license_classifier = output_fields.index("License-Classifier")
        license_classifier = sorted(
            [row[index_license_classifier] for row in table.rows]
        )

        index_license_expression = output_fields.index("License-Expression")
        license_expression = sorted(
            [row[index_license_expression] for row in table.rows]
        )

        for license_name in ("Python-2.0.1", "MIT", "Apache-2.0"):
            with self.subTest(license=license_name):
                self.assertIn(
                    license_name,
                    license_meta,
                    "Unexpected test environment; missing any package with "
                    f"'{license_name}' in: {license_meta} "
                    "(specifically testing in metadata)",
                )
        for license_class in (
            # "BSD License",  # for BSD-3-Clause
            "Python Software Foundation License",  # changed in v6.0.0rc24
            "MIT License",
        ):
            with self.subTest(license=license_class):
                self.assertIn(
                    license_class,
                    license_classifier,
                    "Unexpected test environment; missing any package with "
                    f"'{license_class}' in: {license_classifier} "
                    "(specifically testing in classifiers)",
                )
        for license_express in ("PSF-2.0", "BSD-2-Clause", "MIT"):
            self.assertIn(license_express, license_expression)
            with self.subTest(license=license_express):
                self.assertIn(
                    license_express,
                    license_expression,
                    "Unexpected test environment; missing any package with "
                    f"'{license_express}' in: {license_expression} "
                    "(specifically testing in SPDX License-Expressions)",
                )

    def test_find_license_from_classifier(self) -> None:
        classifiers = ["License :: OSI Approved :: MIT License"]
        self.assertEqual(
            ["MIT License"], find_license_from_classifier(classifiers)
        )

    def test_display_multiple_license_from_classifier(self) -> None:
        classifiers = [
            "License :: OSI Approved",
            "License :: OSI Approved :: GNU General Public License v3 (GPLv3)",
            "License :: OSI Approved :: MIT License",
            "License :: Public Domain",
        ]
        self.assertEqual(
            [
                "GNU General Public License v3 (GPLv3)",
                "MIT License",
                "Public Domain",
            ],
            find_license_from_classifier(classifiers),
        )

    def test_if_no_classifiers_then_no_licences_found(self) -> None:
        classifiers: list[str] = []
        self.assertEqual([], find_license_from_classifier(classifiers))

    def test_select_license_by_source(self) -> None:
        self.assertEqual(
            {"MIT License"},
            select_license_by_source(
                FromArg.CLASSIFIER, ["MIT License"], "MIT", LICENSE_UNKNOWN
            ),
        )

        self.assertEqual(
            {LICENSE_UNKNOWN},
            select_license_by_source(
                FromArg.CLASSIFIER, [], "MIT", LICENSE_UNKNOWN
            ),
        )

        self.assertIn(
            "MIT License",
            select_license_by_source(
                FromArg.MIXED, ["MIT License"], "MIT", LICENSE_UNKNOWN
            ),
        )

        self.assertEqual(
            {"MIT"},
            select_license_by_source(
                FromArg.MIXED, [], "MIT", LICENSE_UNKNOWN
            ),
        )
        self.assertIn(
            "Apache License 2.0",
            select_license_by_source(
                FromArg.MIXED,
                ["Apache License 2.0"],
                "Apache-2.0",
                LICENSE_UNKNOWN,
            ),
        )

        self.assertEqual(
            {"MIT"},
            select_license_by_source(
                FromArg.MIXED, [], LICENSE_UNKNOWN, "MIT"
            ),
        )
        self.assertIn(
            "Apache-2.0",
            select_license_by_source(
                FromArg.MIXED,
                ["Apache License 2.0"],
                "Apache",
                "Apache-2.0",
            ),
        )
        self.assertEqual(
            {"Apache-2.0"},
            select_license_by_source(
                FromArg.EXPRESSION,
                ["Apache License 2.0"],
                "Apache",
                "Apache-2.0",
            ),
        )

    def test_with_system(self) -> None:
        with_system_args = ["--with-system"]
        args = self.parser.parse_args(with_system_args)
        table = create_licenses_table(args)

        pkg_name_columns = self._create_pkg_name_columns(table)
        external_sys_pkgs = list(SYSTEM_PACKAGES)
        external_sys_pkgs.remove(__pkgname__)
        for sys_pkg in external_sys_pkgs:
            self.assertIn(sys_pkg, pkg_name_columns)

    def test_with_authors(self) -> None:
        with_authors_args = ["--with-authors"]
        args = self.parser.parse_args(with_authors_args)

        output_fields = get_output_fields(args)
        self.assertNotEqual(output_fields, list(DEFAULT_OUTPUT_FIELDS))
        self.assertIn("Author", output_fields)

        output_string = create_output_string(args)
        self.assertIn("Author", output_string)

    def test_with_maintainers(self) -> None:
        with_maintainers_args = ["--with-maintainers"]
        args = self.parser.parse_args(with_maintainers_args)

        output_fields = get_output_fields(args)
        self.assertNotEqual(output_fields, list(DEFAULT_OUTPUT_FIELDS))
        self.assertIn("Maintainer", output_fields)

        output_string = create_output_string(args)
        self.assertIn("Maintainer", output_string)

    def test_with_urls(self) -> None:
        with_urls_args = ["--with-urls"]
        args = self.parser.parse_args(with_urls_args)

        output_fields = get_output_fields(args)
        self.assertNotEqual(output_fields, list(DEFAULT_OUTPUT_FIELDS))
        self.assertIn("URL", output_fields)

        output_string = create_output_string(args)
        self.assertIn("URL", output_string)

    def test_with_description(self) -> None:
        with_description_args = ["--with-description"]
        args = self.parser.parse_args(with_description_args)

        output_fields = get_output_fields(args)
        self.assertNotEqual(output_fields, list(DEFAULT_OUTPUT_FIELDS))
        self.assertIn("Description", output_fields)

        output_string = create_output_string(args)
        self.assertIn("Description", output_string)

    def test_without_version(self) -> None:
        without_version_args = ["--no-version"]
        args = self.parser.parse_args(without_version_args)

        output_fields = get_output_fields(args)
        self.assertNotEqual(output_fields, list(DEFAULT_OUTPUT_FIELDS))
        self.assertNotIn("Version", output_fields)

        output_string = create_output_string(args)
        self.assertNotIn("Version", output_string)

    def test_with_license_file(self) -> None:
        with_license_file_args = ["--with-license-file"]
        args = self.parser.parse_args(with_license_file_args)

        output_fields = get_output_fields(args)
        self.assertNotEqual(output_fields, list(DEFAULT_OUTPUT_FIELDS))
        self.assertIn(
            "LicenseFile",
            output_fields,
            f"Invalid args: {args}",
        )
        self.assertIn("LicenseText", output_fields)
        self.assertNotIn("NoticeFile", output_fields)
        self.assertNotIn("NoticeText", output_fields)
        self.assertNotIn("OtherFiles", output_fields)
        self.assertNotIn("OtherText", output_fields)

        output_string = create_output_string(args)
        self.assertIn("LicenseFile", output_string)
        self.assertNotIn("LicenseFiles", output_string)
        self.assertIn("LicenseText", output_string)
        self.assertNotIn("NoticeFile", output_string)
        self.assertNotIn("NoticeFiles", output_string)
        self.assertNotIn("NoticeText", output_string)
        self.assertNotIn("OtherFiles", output_string)
        self.assertNotIn("OtherText", output_string)

    def test_with_license_files_invalid(self) -> None:
        with_license_file_args = [
            "--with-license-files",
            "--format=json-license-finder",
        ]  # changed in v6.0.0b11
        args = self.parser.parse_args(with_license_file_args)

        output_fields = get_output_fields(args)
        self.assertNotEqual(output_fields, list(DEFAULT_OUTPUT_FIELDS))
        self.assertNotIn("LicenseFiles", output_fields)
        self.assertNotIn("LicenseText", output_fields)
        self.assertNotIn("NoticeFile", output_fields)
        self.assertNotIn("NoticeText", output_fields)
        self.assertNotIn("OtherFiles", output_fields)
        self.assertNotIn("OtherText", output_fields)

        output_string = create_output_string(args)
        self.assertNotIn("LicenseFiles", output_string)  # changed in v6.0.0b11
        self.assertNotIn("LicenseText", output_string)
        self.assertNotIn("NoticeFile", output_string)
        self.assertNotIn("NoticeFiles", output_string)
        self.assertNotIn("NoticeText", output_string)
        self.assertNotIn("OtherFiles", output_string)
        self.assertNotIn("OtherText", output_string)

    def test_with_license_files_plain(self) -> None:
        with_license_file_args = ["--with-license-files"]
        args = self.parser.parse_args(with_license_file_args)

        output_fields = get_output_fields(args)
        self.assertNotEqual(output_fields, list(DEFAULT_OUTPUT_FIELDS))
        self.assertIn("LicenseFiles", output_fields)  # changed in v6.0.0b11
        self.assertNotIn("LicenseFile", output_fields)  # changed in v6.0.0b11
        self.assertNotIn("LicenseText", output_fields)
        self.assertNotIn("NoticeFile", output_fields)
        self.assertNotIn("NoticeText", output_fields)
        self.assertNotIn("OtherFiles", output_fields)
        self.assertNotIn("OtherText", output_fields)

        output_string = create_output_string(args)
        self.assertIn("LicenseFiles", output_string)  # changed in v6.0.0b11
        self.assertNotIn("NoticeFile", output_string)
        self.assertNotIn("NoticeFiles", output_string)
        self.assertNotIn("NoticeText", output_string)
        self.assertNotIn("OtherFiles", output_string)
        self.assertNotIn("OtherText", output_string)

    def test_with_license_files_html(self) -> None:
        with_license_file_args = ["--format=html", "--with-license-files"]
        args = self.parser.parse_args(with_license_file_args)

        output_fields = get_output_fields(args)
        self.assertNotEqual(output_fields, list(DEFAULT_OUTPUT_FIELDS))
        self.assertIn(
            "LicenseFiles",
            output_fields,
            f"Invalid args: {args}",
        )
        self.assertIn("LicenseTexts", output_fields)
        self.assertNotIn("NoticeFile", output_fields)
        self.assertNotIn("NoticeText", output_fields)
        self.assertNotIn("OtherFiles", output_fields)
        self.assertNotIn("OtherText", output_fields)

        output_string = create_output_string(args)
        self.assertIn("LicenseFiles", output_string)
        self.assertIn("LicenseTexts", output_string)
        self.assertNotIn("NoticeFile", output_string)
        self.assertNotIn("NoticeFiles", output_string)
        self.assertNotIn("NoticeText", output_string)
        self.assertNotIn("OtherFiles", output_string)
        self.assertNotIn("OtherText", output_string)

    def test_with_notice_file(self) -> None:
        with_license_file_args = ["--with-license-file", "--with-notice-file"]
        args = self.parser.parse_args(with_license_file_args)

        output_fields = get_output_fields(args)
        self.assertNotEqual(output_fields, list(DEFAULT_OUTPUT_FIELDS))
        self.assertIn("LicenseFile", output_fields)
        self.assertNotIn("LicenseFiles", output_fields)
        self.assertIn("LicenseText", output_fields)
        self.assertIn("NoticeFile", output_fields)
        self.assertIn("NoticeText", output_fields)

        output_string = create_output_string(args)
        self.assertIn("LicenseFile", output_string)
        self.assertNotIn("LicenseFiles", output_string)
        self.assertIn("LicenseText", output_string)
        self.assertIn("NoticeFile", output_string)
        self.assertIn("NoticeText", output_string)

    def test_with_other_files(self) -> None:
        with_license_file_args = ["--with-license-file", "--with-other-files"]
        args = self.parser.parse_args(with_license_file_args)

        output_fields = get_output_fields(args)
        self.assertNotEqual(output_fields, list(DEFAULT_OUTPUT_FIELDS))
        self.assertIn("LicenseFile", output_fields)
        self.assertNotIn("LicenseFiles", output_fields)
        self.assertIn("LicenseText", output_fields)
        self.assertIn("OtherFiles", output_fields)
        self.assertIn("OtherText", output_fields)

        output_string = create_output_string(args)
        self.assertIn("LicenseFile", output_string)
        self.assertNotIn("LicenseFiles", output_string)
        self.assertIn("LicenseText", output_string)
        self.assertIn("OtherFiles", output_string)
        self.assertIn("OtherText", output_string)

    def test_with_license_file_no_path(self) -> None:
        with_license_file_args = [
            "--with-license-file",
            "--with-notice-file",
            "--no-license-path",
        ]
        args = self.parser.parse_args(with_license_file_args)

        output_fields = get_output_fields(args)
        self.assertNotEqual(output_fields, list(DEFAULT_OUTPUT_FIELDS))
        self.assertNotIn("LicenseFile", output_fields)
        self.assertIn("LicenseText", output_fields)
        self.assertIn(
            "NoticeFile", output_fields
        )  # changed in v6+ due to new '--no-file-paths'
        self.assertIn("NoticeText", output_fields)

        output_string = create_output_string(args)
        self.assertNotIn("LicenseFile", output_string)
        self.assertIn("LicenseText", output_string)
        self.assertIn(
            "NoticeFile", output_string
        )  # changed in v6+ due to new '--no-file-paths'
        self.assertIn("NoticeText", output_string)

    def test_with_all_files_no_license_paths(self) -> None:
        with_license_file_args = [
            "--with-license-file",
            "--with-notice-file",
            "--with-other-files",
            "--no-license-path",
        ]
        args = self.parser.parse_args(with_license_file_args)

        output_fields = get_output_fields(args)
        self.assertNotEqual(output_fields, list(DEFAULT_OUTPUT_FIELDS))
        self.assertNotIn("LicenseFile", output_fields)
        self.assertIn("LicenseText", output_fields)
        self.assertIn("NoticeFile", output_fields)
        self.assertIn("NoticeText", output_fields)
        self.assertIn("OtherFiles", output_fields)
        self.assertIn("OtherText", output_fields)

        output_string = create_output_string(args)
        self.assertNotIn("LicenseFile", output_string)
        self.assertIn("LicenseText", output_string)
        self.assertIn("NoticeFile", output_string)
        self.assertIn("NoticeText", output_string)
        self.assertIn("OtherFiles", output_string)
        self.assertIn("OtherText", output_string)

    def test_with_license_file_and_no_paths(self) -> None:
        with_license_file_args = [
            "--with-license-file",
            "--with-notice-file",
            "--with-other-files",
            "--without-paths",
        ]
        args = self.parser.parse_args(with_license_file_args)

        output_fields = get_output_fields(args)
        self.assertNotEqual(output_fields, list(DEFAULT_OUTPUT_FIELDS))
        self.assertNotIn("LicenseFile", output_fields)
        self.assertIn("LicenseText", output_fields)
        self.assertNotIn("NoticeFile", output_fields)
        self.assertIn("NoticeText", output_fields)
        self.assertNotIn("OtherFiles", output_fields)
        self.assertIn("OtherText", output_fields)

        output_string = create_output_string(args)
        self.assertNotIn("LicenseFile", output_string)
        self.assertIn("LicenseText", output_string)
        self.assertNotIn("NoticeFile", output_string)
        self.assertIn("NoticeText", output_string)
        self.assertNotIn("OtherFiles", output_string)
        self.assertIn("OtherText", output_string)

    def test_with_license_file_warning(self) -> None:
        with_license_file_args = ["--with-license-file", "--format=markdown"]
        args = self.parser.parse_args(with_license_file_args)

        warn_string = create_warn_string(args)
        self.assertIn("best paired with --format=json", warn_string)

    def test_with_license_file_reads_license_text(self) -> None:
        # The singular flag reads the license text, like --with-license-files
        args = self.parser.parse_args(
            ["--with-license-file", "--format=json", "--packages=pluggy"]
        )
        output = json.loads(create_output_string(args))
        self.assertEqual(len(output), 1)
        license_text = output[0]["LicenseText"]
        self.assertIsInstance(license_text, str)
        self.assertIn("Copyright", license_text)

    def test_with_license_file_plain_keeps_text_whole(self) -> None:
        args = self.parser.parse_args(
            ["--with-license-file", "--no-license-path", "--packages=pluggy"]
        )
        table = create_licenses_table(args, get_output_fields(args))
        license_text = table.rows[0][-1]
        self.assertIn("Copyright", license_text)
        self.assertNotIn(", ".join("Copyright"), license_text)

    def test_ignore_packages(self) -> None:
        ignore_pkg_name = "prettytable"
        ignore_packages_args = [
            f"--ignore-packages={ignore_pkg_name}",
            "--include-system",
        ]
        args = self.parser.parse_args(ignore_packages_args)
        table = create_licenses_table(args)

        pkg_name_columns = self._create_pkg_name_columns(table)
        self.assertNotIn(ignore_pkg_name, pkg_name_columns)

    def test_ignore_normalized_packages(self) -> None:
        ignore_pkg_name = "pip-licenses"
        ignore_packages_args = [
            "--ignore-packages=pip_licenses",
            "--include-system",
        ]
        args = self.parser.parse_args(ignore_packages_args)
        table = create_licenses_table(args)

        pkg_name_columns = self._create_pkg_name_columns(table)
        self.assertNotIn(ignore_pkg_name, pkg_name_columns)

    def test_ignore_packages_and_version(self) -> None:
        # Fictitious version that does not exist
        ignore_pkg_name = "prettytable"
        ignore_pkg_spec = f"{ignore_pkg_name}:1.99.99"
        ignore_packages_args = [
            f"--ignore-packages={ignore_pkg_spec}",
            "--include-system",
        ]
        args = self.parser.parse_args(ignore_packages_args)
        table = create_licenses_table(args)

        pkg_name_columns = self._create_pkg_name_columns(table)
        # It is expected that prettytable will include
        self.assertIn(ignore_pkg_name, pkg_name_columns)

    def test_with_packages(self) -> None:
        pkg_name = "pytest"
        only_packages_args = [f"--packages={pkg_name}"]
        args = self.parser.parse_args(only_packages_args)
        table = create_licenses_table(args)

        pkg_name_columns = self._create_pkg_name_columns(table)
        self.assertListEqual([pkg_name], pkg_name_columns)

    def test_with_normalized_packages(self) -> None:
        pkg_name = "prettytable"
        only_packages_args = [
            f"--packages={pkg_name}",
            "--include-system",
        ]
        args = self.parser.parse_args(only_packages_args)
        table = create_licenses_table(args)

        pkg_name_columns = self._create_pkg_name_columns(table)
        self.assertListEqual([pkg_name], pkg_name_columns)

    def test_with_packages_include_from_system(self) -> None:
        pkg_name = "prettytable"
        only_packages_args = [f"--packages={pkg_name}", "--include-system"]
        args = self.parser.parse_args(only_packages_args)
        table = create_licenses_table(args)

        pkg_name_columns = self._create_pkg_name_columns(table)
        self.assertListEqual([pkg_name], pkg_name_columns)

    def test_order_name(self) -> None:
        order_name_args = ["--order=name"]
        args = self.parser.parse_args(order_name_args)

        sortby = get_sortby(args)
        self.assertEqual("Name", sortby)

    def test_order_license(self) -> None:
        order_license_args = ["--order=license"]
        args = self.parser.parse_args(order_license_args)

        sortby = get_sortby(args)
        self.assertEqual("License", sortby)

    def test_order_author(self) -> None:
        order_author_args = ["--order=author", "--with-authors"]
        args = self.parser.parse_args(order_author_args)

        sortby = get_sortby(args)
        self.assertEqual("Author", sortby)

    def test_order_maintainer(self) -> None:
        order_maintainer_args = ["--order=maintainer", "--with-maintainers"]
        args = self.parser.parse_args(order_maintainer_args)

        sortby = get_sortby(args)
        self.assertEqual("Maintainer", sortby)

    def test_order_url(self) -> None:
        order_url_args = ["--order=url", "--with-urls"]
        args = self.parser.parse_args(order_url_args)

        sortby = get_sortby(args)
        self.assertEqual("URL", sortby)

    def test_order_url_no_effect(self) -> None:
        order_url_args = ["--order=url"]
        args = self.parser.parse_args(order_url_args)

        sortby = get_sortby(args)
        self.assertEqual("Name", sortby)

    def test_format_plain(self) -> None:
        format_plain_args = ["--format=plain"]
        args = self.parser.parse_args(format_plain_args)
        table = factory_styled_table_with_args(args)

        self.assertIn("l", table.align.values())
        self.assertFalse(table.border)
        self.assertTrue(table.header)
        self.assertEqual("+", table.junction_char)
        self.assertEqual(HRuleStyle.FRAME, table.hrules)

    def test_format_plain_vertical(self) -> None:
        format_plain_args = ["--format=plain-vertical", "--from=classifier"]
        args = self.parser.parse_args(format_plain_args)
        output_string = create_output_string(args)
        self.assertIsNotNone(
            re.search(r"pytest\n", output_string),
            "Expected package not found in output",
        )
        self.assertIsNotNone(
            re.search(r"pytest\n\d\.\d(\.\d)?\n", output_string),
            "Output is missing version numbers",
        )
        self.assertIsNotNone(
            re.search(r"pytest\n\d\.\d\.\d\n", output_string),
            "Output is not formatting version numbers normally",
        )
        self.assertIsNotNone(
            re.search(
                r"pytest(-cov)?\n\d\.\d\.\d\nMIT(\s?License)?\n", output_string
            ),
            output_string,
        )

    def test_format_plain_vertical_multi(self) -> None:
        format_plain_args = [
            "--format=plain-vertical",
        ]
        args = self.parser.parse_args(format_plain_args)
        output_string = create_output_string(args)
        self.assertIsNotNone(
            re.search(
                r"pytest\n\d\.\d(\.\d)?\n(MIT.\s?)?MIT(\s?License)?(.\s?MIT)?\n",
                output_string,
            )
        )
        # check that we have the target package: packaging in results
        self.assertIsNotNone(
            re.search(
                r"packaging\n",
                output_string,
            ),
            "Expected to find 'packaging' installed while testing",
        )
        # check that we have a version number for packaging
        self.assertIsNotNone(
            re.search(
                r"packaging\n\d+\.\d(\.\d)?\n",
                output_string,
            ),
            "Expected to parse 'packaging' followed by a version line",
        )
        self.assertIsNotNone(
            re.search(
                r"packaging\n\d+\.\d(\.\d)?\nApache-2.0\sOR\sBSD-2-Clause\n[^Ll]*",
                output_string,
            )
        )

    def test_format_plain_vertical_multi_with_files(self) -> None:
        format_plain_args = [
            "--format=plain-vertical",
            "--with-license-files",
            "--with-paths",
        ]
        args = self.parser.parse_args(format_plain_args)
        output_string = create_output_string(args)
        self.assertIsNotNone(
            re.search(
                r"pytest\n\d\.\d(\.\d)?\n(MIT.\s?)?MIT(\s?License)?(.\s?MIT)?\n",
                output_string,
            )
        )
        self.assertIsNotNone(
            re.search(
                r"packaging\n\d+\.\d(\.\d)?\nApache-2.0\sOR\sBSD-2-Clause\nLICENSE\n",
                output_string,
            ),
            f"Invalid args: {args}",
        )
        self.assertIn("LICENSE.APACHE", output_string)
        self.assertIn("LICENSE.BSD", output_string)

    def test_format_markdown(self) -> None:
        format_markdown_args = ["--format=markdown"]
        args = self.parser.parse_args(format_markdown_args)
        table = create_licenses_table(args)

        self.assertIn("l", table.align.values())
        self.assertTrue(table.border)
        self.assertTrue(table.header)
        self.assertEqual("|", table.junction_char)
        self.assertEqual(HRuleStyle.HEADER, table.hrules)

    def test_format_rst_without_filter(self) -> None:
        piplicenses.importlib_metadata.distributions = (  # ty: ignore[invalid-assignment]
            importlib_metadata_distributions_mocked
        )
        format_rst_args = ["--format=rst"]
        args = self.parser.parse_args(format_rst_args)
        table = create_licenses_table(args)

        self.assertIn("l", table.align.values())
        self.assertTrue(table.border)
        self.assertTrue(table.header)
        self.assertEqual("+", table.junction_char)
        self.assertEqual(HRuleStyle.ALL, table.hrules)
        piplicenses.importlib_metadata.distributions = (
            importlib_metadata_distributions_orig
        )

    def test_format_rst_default_filter(self) -> None:
        piplicenses.importlib_metadata.distributions = (  # ty: ignore[invalid-assignment]
            importlib_metadata_distributions_mocked
        )
        format_rst_args = ["--format=rst", "--filter-strings"]
        args = self.parser.parse_args(format_rst_args)
        table = create_licenses_table(args)

        self.assertIn("l", table.align.values())
        self.assertTrue(table.border)
        self.assertTrue(table.header)
        self.assertEqual("+", table.junction_char)
        self.assertEqual(HRuleStyle.ALL, table.hrules)
        self.check_rst(str(table))
        piplicenses.importlib_metadata.distributions = (
            importlib_metadata_distributions_orig
        )

    def test_format_confluence(self) -> None:
        format_confluence_args = ["--format=confluence"]
        args = self.parser.parse_args(format_confluence_args)
        table = create_licenses_table(args)

        self.assertIn("l", table.align.values())
        self.assertTrue(table.border)
        self.assertTrue(table.header)
        self.assertEqual("|", table.junction_char)
        self.assertEqual(HRuleStyle.NONE, table.hrules)

    def test_format_html(self) -> None:
        format_html_args = ["--format=html", "--with-authors"]
        args = self.parser.parse_args(format_html_args)
        output_string = create_output_string(args)

        self.assertIn("<table", output_string)
        self.assertIn("<thead>", output_string)
        self.assertIn("<tbody>", output_string)
        self.assertIn("<tr>", output_string)
        self.assertIn("<td>", output_string)
        # expected to be installed during testing (e.g., for PEP-735 handling)
        self.assertIn(
            "Stephen Rosen", output_string
        )  # author of "dependency-groups"
        # not always installed, but a better case is:
        # self.assertIn("Filipe La&#237;ns", output_string)  # author of "build"

    def test_format_html_has_attributes(self) -> None:
        format_html_args = ["--format=html"]
        args = self.parser.parse_args(format_html_args)
        output_string = create_output_string(args)

        self.assertIn("<table id", output_string)  # added in version 6.0+
        self.assertIn(
            'class="pip_licenses_table">', output_string
        )  # added in version 6.0+

    def test_format_json(self) -> None:
        format_json_args = ["--format=json", "--with-authors"]
        args = self.parser.parse_args(format_json_args)
        output_string = create_output_string(args)

        self.assertIn('"Author":', output_string)
        self.assertNotIn('"URL":', output_string)

    def test_format_json_license_manager(self) -> None:
        format_json_args = ["--format=json-license-finder"]
        args = self.parser.parse_args(format_json_args)
        output_string = create_output_string(args)

        self.assertNotIn('"URL":', output_string)
        self.assertIn('"name":', output_string)
        self.assertIn('"version":', output_string)
        self.assertIn('"licenses":', output_string)

    def test_format_csv(self) -> None:
        format_csv_args = ["--format=csv", "--with-authors"]
        args = self.parser.parse_args(format_csv_args)
        output_string = create_output_string(args)

        obtained_header = output_string.split("\n", 1)[0]
        expected_header = '"Name","Version","License","Author"'
        self.assertEqual(obtained_header, expected_header)

    def test_summary(self) -> None:
        summary_args = ["--summary"]
        args = self.parser.parse_args(summary_args)
        output_string = create_output_string(args)

        self.assertIn("Count", output_string)
        self.assertNotIn("Name", output_string)

        warn_string = create_warn_string(args)
        self.assertTrue(len(warn_string) == 0)

    def test_summary_sort_by_count(self) -> None:
        summary_args = ["--summary", "--order=count"]
        args = self.parser.parse_args(summary_args)

        sortby = get_sortby(args)
        self.assertEqual("Count", sortby)

    def test_summary_sort_by_name(self) -> None:
        summary_args = ["--summary", "--order=name"]
        args = self.parser.parse_args(summary_args)

        sortby = get_sortby(args)
        self.assertEqual("License", sortby)

    def test_summary_warning(self) -> None:
        summary_args = ["--summary", "--with-authors"]
        args = self.parser.parse_args(summary_args)

        warn_string = create_warn_string(args)
        self.assertIn(
            "using --with-authors and --with-urls will be ignored.",
            warn_string,
        )

        summary_args = ["--summary", "--with-urls"]
        args = self.parser.parse_args(summary_args)

        warn_string = create_warn_string(args)
        self.assertIn(
            "using --with-authors and --with-urls will be ignored.",
            warn_string,
        )

    def test_scope_group_description_names_the_package(self) -> None:
        # XXX: access to private API
        descriptions = [
            group.description for group in self.parser._action_groups
        ]
        self.assertIn(
            f"Options to fine-tune source of packages {piplicenses.__pkgname__} will consider.",
            descriptions,
        )

    def test_output_colored_normal(self) -> None:
        color_code = "32"
        text = __pkgname__
        actual = output_colored(color_code, text)

        self.assertTrue(actual.startswith("\033[32"))
        self.assertIn(text, actual)
        self.assertTrue(actual.endswith("\033[0m"))

    def test_output_colored_bold(self) -> None:
        color_code = "32"
        text = __pkgname__
        actual = output_colored(color_code, text, is_bold=True)

        self.assertTrue(actual.startswith("\033[1;32"))
        self.assertIn(text, actual)
        self.assertTrue(actual.endswith("\033[0m"))

    def test_without_filter(self) -> None:
        piplicenses.importlib_metadata.distributions = (  # ty: ignore[invalid-assignment]
            importlib_metadata_distributions_mocked
        )
        args = self.parser.parse_args([])
        packages = list(piplicenses.get_packages(args))
        self.assertIn(UNICODE_APPENDIX, packages[-1]["name"])
        piplicenses.importlib_metadata.distributions = (
            importlib_metadata_distributions_orig
        )

    def test_with_default_filter(self) -> None:
        piplicenses.importlib_metadata.distributions = (  # ty: ignore[invalid-assignment]
            importlib_metadata_distributions_mocked
        )
        args = self.parser.parse_args(["--filter-strings"])
        packages = list(piplicenses.get_packages(args))
        piplicenses.importlib_metadata.distributions = (
            importlib_metadata_distributions_orig
        )
        self.assertIsNotNone(
            args.filter_strings,
            f"can't find filter_strings in {args}",
        )
        self.assertIsNotNone(
            args.filter_code_page,
            f"can't find filter_code_page in {args}",
        )
        self.assertNotIn(UNICODE_APPENDIX, packages[-1]["name"])

    def test_with_specified_filter(self) -> None:
        piplicenses.importlib_metadata.distributions = (  # ty: ignore[invalid-assignment]
            importlib_metadata_distributions_mocked
        )
        args = self.parser.parse_args(
            ["--filter-strings", "--filter-code-page=ascii"]
        )
        packages = list(piplicenses.get_packages(args))
        self.assertNotIn(UNICODE_APPENDIX, packages[-1]["summary"])
        piplicenses.importlib_metadata.distributions = (
            importlib_metadata_distributions_orig
        )

    def test_case_insensitive_set_diff(self) -> None:
        set_a = {"MIT License"}
        set_b = {"Mit License", "BSD License"}
        set_c = {"mit license"}
        a_diff_b = case_insensitive_set_diff(set_a, set_b)
        a_diff_c = case_insensitive_set_diff(set_a, set_c)
        b_diff_c = case_insensitive_set_diff(set_b, set_c)
        a_diff_empty = case_insensitive_set_diff(set_a, set())

        self.assertTrue(len(a_diff_b) == 0)
        self.assertTrue(len(a_diff_c) == 0)
        self.assertIn("BSD License", b_diff_c)
        self.assertIn("MIT License", a_diff_empty)

    def test_case_insensitive_set_intersect(self) -> None:
        set_a = {"Revised BSD"}
        set_b = {"Apache License", "revised BSD"}
        set_c = {"revised bsd"}
        a_intersect_b = case_insensitive_set_intersect(set_a, set_b)
        a_intersect_c = case_insensitive_set_intersect(set_a, set_c)
        b_intersect_c = case_insensitive_set_intersect(set_b, set_c)
        a_intersect_empty = case_insensitive_set_intersect(set_a, set())

        self.assertTrue(set_a == a_intersect_b)
        self.assertTrue(set_a == a_intersect_c)
        self.assertTrue({"revised BSD"} == b_intersect_c)
        self.assertTrue(len(a_intersect_empty) == 0)

    def test_case_insensitive_partial_match_set_diff(self) -> None:
        set_a = {"MIT License"}
        set_b = {"Mit", "BSD License"}
        set_c = {"mit license"}
        a_diff_b = case_insensitive_partial_match_set_diff(set_a, set_b)
        a_diff_c = case_insensitive_partial_match_set_diff(set_a, set_c)
        b_diff_c = case_insensitive_partial_match_set_diff(set_b, set_c)
        a_diff_empty = case_insensitive_partial_match_set_diff(set_a, set())

        self.assertTrue(len(a_diff_b) == 0)
        self.assertTrue(len(a_diff_c) == 0)
        self.assertIn("BSD License", b_diff_c)
        self.assertIn("MIT License", a_diff_empty)

    def test_case_insensitive_partial_match_set_intersect(self) -> None:
        set_a = {"Revised BSD"}
        set_b = {"Apache License", "revised BSD"}
        set_c = {"bsd"}
        a_intersect_b = case_insensitive_partial_match_set_intersect(
            set_a, set_b
        )
        a_intersect_c = case_insensitive_partial_match_set_intersect(
            set_a, set_c
        )
        b_intersect_c = case_insensitive_partial_match_set_intersect(
            set_b, set_c
        )
        a_intersect_empty = case_insensitive_partial_match_set_intersect(
            set_a, set()
        )

        self.assertTrue(set_a == a_intersect_b)
        self.assertTrue(set_a == a_intersect_c)
        self.assertTrue({"revised BSD"} == b_intersect_c)
        self.assertTrue(len(a_intersect_empty) == 0)


class TestUtilities(unittest.TestCase):
    @staticmethod
    def _mock_metadata(
        urls: list[str | None] | None = None,
    ) -> PackageMetadata:
        msg: PackageMetadata = email.message.Message()
        for v in urls or []:
            if v:
                msg["Project-URL"] = v
        return msg

    def test_extract_urls_single_entries(self) -> None:
        metadata = TestUtilities._mock_metadata(
            urls=[
                "Homepage, https://github.com/poetry-in-the-code/pip-licenses",
                "Bug Tracker, https://github.com/poetry-in-the-code/pip-licenses/issues",
            ]
        )
        self.assertEqual(
            extract_urls(metadata),
            {
                "homepage": "https://github.com/poetry-in-the-code/pip-licenses",
                "bug tracker": "https://github.com/poetry-in-the-code/pip-licenses/issues",
            },
        )

    def test_extract_urls_raises_on_project_url_without_comma(self) -> None:
        """Test that piplicenses.core.extract_urls raises on spec violations."""
        _invalid_metadata = TestUtilities._mock_metadata(
            [
                "https://github.com/poetry-in-the-code/pip-licenses",
                "Homepage, https://pypi.org/project/pip-licenses",
            ]
        )
        with self.assertRaises(ValueError):
            extract_urls(_invalid_metadata)
        # TODO: test raise on labels longer than length 32

    def test_extract_urls_empty_value_becomes_none(self) -> None:
        metadata = TestUtilities._mock_metadata(["Source Code,   "])
        self.assertEqual(
            extract_urls(metadata),
            {"source code": None},
        )

    def test_urls_duplicate_key_can_be_mocked(self) -> None:
        _url_key_in = "Homepage"
        _url_key_out = _url_key_in.lower()
        _url_value_1 = "https://github.com/poetry-in-the-code/pip-licenses"
        _url_value_2 = "https://pypi.org/pip-licenses"
        _url_key_comma_value_1 = f"{_url_key_in}, {_url_value_1}"
        _url_key_comma_value_2 = f"{_url_key_in}, {_url_value_2}"

        metadata = TestUtilities._mock_metadata(
            [
                _url_key_comma_value_1,
                _url_key_comma_value_2,
            ]
        )
        _handcrafted_metadata: PackageMetadata = email.message.Message()
        self.assertIsNotNone(
            _handcrafted_metadata, "Can't create metadata at all"
        )
        _handcrafted_metadata["Project-URL"] = _url_key_comma_value_1
        self.assertIsNotNone(
            _handcrafted_metadata.get("Project-URL", None),
            "Can't read metadata at all",
        )
        # Note:
        # mypy (v1.19.1 for Python v3.9) is brain dead and thinks strings can't be in things:
        # e.g., mypy struggles with this concept:
        # >>> _test_x = "a string"
        # >>> "a" in _test_x
        # True
        #
        self.assertTrue(
            (_url_value_1 in _handcrafted_metadata.get("Project-URL", None)),  # type: ignore[operator]
            "Can't find {_url_value_1} in metadata after setting it",
        )
        # duplicates are possible in metadata (unlike dictionaries)
        _handcrafted_metadata["Project-URL"] = _url_key_comma_value_2
        _test_urls = piplicenses.extract_urls(metadata)
        self.assertEqual(
            _test_urls,
            {
                _url_key_out: [
                    _url_value_1,
                    _url_value_2,
                ]
            },
        )
        self.assertEqual(
            _test_urls,
            piplicenses.extract_urls(_handcrafted_metadata),
        )

    def test_urls_none_value_for_key_can_be_mocked(self) -> None:
        _url_key_1 = "source"
        _url_key_2 = "documentation"
        _url_value_1 = None
        _url_value_2 = (
            "https://github.com/poetry-in-the-code/pip-licenses/docs"
        )
        _url_key_comma_value_1 = f"{_url_key_1},    "
        _url_key_comma_value_2 = f"{_url_key_2}, {_url_value_2}"

        metadata = TestUtilities._mock_metadata(
            [
                _url_key_comma_value_1,
                _url_key_comma_value_2,
            ]
        )
        _test_urls = piplicenses.extract_urls(metadata)
        self.assertIsNotNone(
            _test_urls, "Regression Bug: Can't mock NoneType metadata at all"
        )
        self.assertEqual(
            _test_urls,
            {
                _url_key_1: _url_value_1,
                _url_key_2: _url_value_2,
            },
        )

    def test_extract_urls_duplicate_key_becomes_list(self) -> None:
        metadata = TestUtilities._mock_metadata(
            [
                "Homepage, https://github.com/poetry-in-the-code/pip-licenses",
                "Homepage, https://pypi.org/pip-licenses",
            ]
        )
        self.assertEqual(
            piplicenses.extract_urls(metadata),
            {
                "homepage": [
                    "https://github.com/poetry-in-the-code/pip-licenses",
                    "https://pypi.org/pip-licenses",
                ]
            },
        )

    def test_extract_urls_duplicate_key_with_whitespace_and_case_normalization(
        self,
    ) -> None:
        metadata = TestUtilities._mock_metadata(
            [
                "HomePage, https://github.com/poetry-in-the-code/pip-licenses",
                " homepage , https://pypi.org/pip-licenses/docs ",
            ]
        )
        self.assertEqual(
            piplicenses.extract_urls(metadata),
            {
                "homepage": [
                    "https://github.com/poetry-in-the-code/pip-licenses",
                    "https://pypi.org/pip-licenses/docs",
                ]
            },
        )

    def test_urls_duplicate_key_can_be_sorted(self) -> None:
        _url_key_in = "Homepage"
        # _url_key_out = _url_key_in.lower()  # unused for this test
        _url_value_1 = "https://github.com/poetry-in-the-code/pip-licenses"
        _url_value_2 = "https://pypi.org/pip-licenses"
        _url_key_comma_value_1 = f"{_url_key_in}, {_url_value_1}"
        _url_key_comma_value_2 = f"{_url_key_in}, {_url_value_2}"

        metadata = TestUtilities._mock_metadata(
            [
                _url_key_comma_value_1,
                _url_key_comma_value_2,
            ]
        )
        self.assertEqual(
            piplicenses.extract_homepage(metadata),
            _url_value_1,
        )

    def test_extract_urls_no_project_urls_returns_empty_dict(self) -> None:
        metadata = TestUtilities._mock_metadata([])
        self.assertEqual(piplicenses.extract_urls(metadata), {})

    def test_extract_homepage_can_handle_invalid_urls(self) -> None:
        _url_key_1 = "source"
        _url_key_2 = "documentation"
        # _url_value_1 = None  # unused for this test
        _url_value_2 = (
            "https://github.com/poetry-in-the-code/pip-licenses/docs"
        )
        _url_key_comma_value_1 = f"{_url_key_1},    "
        _url_key_comma_value_2 = f"{_url_key_2}, {_url_value_2}"

        metadata = TestUtilities._mock_metadata(
            [
                _url_key_comma_value_1,
                _url_key_comma_value_2,
            ]
        )
        _test_url = piplicenses.extract_homepage(metadata)
        self.assertIsNotNone(
            _test_url, "Regression Bug: Can't mock NoneType metadata at all"
        )
        self.assertEqual(
            _test_url,
            _url_value_2,
        )

    def test_extract_homepage_can_handle_just_invalid_urls(self) -> None:
        _url_key_1 = "repository"
        # _url_value_1 = None  # unused for this test
        _url_key_comma_value_1 = f"{_url_key_1},    "

        metadata = TestUtilities._mock_metadata(
            [
                _url_key_comma_value_1,
            ]
        )
        _test_url = piplicenses.extract_homepage(metadata)
        self.assertIsNotNone(
            _test_url, "Regression Bug: Can't mock NoneType metadata at all"
        )
        self.assertEqual(
            _test_url,
            "UNKNOWN",
        )

    def test_handle_multiple_value_field_plural_returns_list(self) -> None:
        self.assertEqual(
            _handle_multiple_value_field(
                "authors", iter(["Alice Example", "Bob Example"])
            ),
            ["Alice Example", "Bob Example"],
        )

    def test_handle_legacy_value_field_plural_returns_list_still(self) -> None:
        """regression check for v6.0.6 behavior given v5.5.5 input"""
        self.assertEqual(
            # need to test the actual runtime behavior, so ignore static type checks
            _handle_multiple_value_field("authors", "Dale Example"),  # type: ignore[arg-type]
            ["Dale Example"],
        )

    def test_handle_multiple_value_field_plural_empty_returns_unknown_list(
        self,
    ) -> None:
        self.assertEqual(
            _handle_multiple_value_field("authors", iter([])),
            ["UNKNOWN"],
        )

    def test_handle_multiple_value_field_singular_returns_first_value(
        self,
    ) -> None:
        self.assertEqual(
            _handle_multiple_value_field(
                "license", iter(["MIT", "BSD-3-Clause"])
            ),
            "MIT",
        )

    def test_handle_multiple_value_field_singular_empty_returns_license_unknown(
        self,
    ) -> None:
        self.assertEqual(
            _handle_multiple_value_field("license", iter([])),
            piplicenses.LICENSE_UNKNOWN,
        )

    def test_handle_multiple_value_field_singular_with_pluralish_name_still_uses_suffix_rule(
        self,
    ) -> None:
        self.assertEqual(
            _handle_multiple_value_field("ChangelogS", iter(["v1", "v2"])),
            ["v1", "v2"],
        )


class LoadConfigFromFileTests(unittest.TestCase):
    # instead of import piplicenses as config_module
    config_module = piplicenses

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.tmp_path = Path(self.temp_dir.name)

        self.package_name = "pip-licenses"
        self.package_name_patch = patch.object(
            self.config_module,
            "__pkgname__",
            self.package_name,
        )
        self.package_name_patch.start()
        self.addCleanup(self.package_name_patch.stop)

    def test_returns_package_configuration(self) -> None:
        pyproject_path = self.tmp_path / "pyproject.toml"
        pyproject_path.write_bytes(
            b"""
[tool.pip-licenses]
enabled = true
include_from_system = true
timeout = 30
features = ["a", "b"]

[tool.other_tool]
value = "ignored"
"""
        )

        result = self.config_module.load_config_from_file(str(pyproject_path))

        self.assertEqual(
            result,
            {
                "enabled": True,
                "include_from_system": True,
                "timeout": 30,
                "features": ["a", "b"],
            },
        )

    def test_returns_empty_dict_when_file_does_not_exist(self) -> None:
        pyproject_path = self.tmp_path / "does-not-exist.toml"

        result = self.config_module.load_config_from_file(str(pyproject_path))

        self.assertEqual(result, {})

    def test_returns_empty_dict_when_tool_table_is_missing(self) -> None:
        pyproject_path = self.tmp_path / "pyproject.toml"
        pyproject_path.write_text(
            """
[project]
name = "example"
""",
            encoding="utf-8",
        )

        result = self.config_module.load_config_from_file(str(pyproject_path))

        self.assertEqual(result, {})

    def test_returns_empty_dict_when_package_table_is_missing(self) -> None:
        pyproject_path = self.tmp_path / "pyproject.toml"
        pyproject_path.write_text(
            """
[tool.other_tool]
enabled = true
""",
            encoding="utf-8",
        )

        result = self.config_module.load_config_from_file(str(pyproject_path))

        self.assertEqual(result, {})

    def test_ignores_unrelated_top_level_tables(self) -> None:
        pyproject_path = self.tmp_path / "pyproject.toml"
        pyproject_path.write_text(
            f"""
[build-system]
requires = ["setuptools"]

[project]
name = "example"

[tool.{self.package_name}]
setting = "expected"
""",
            encoding="utf-8",
        )

        result = self.config_module.load_config_from_file(str(pyproject_path))

        self.assertEqual(result, {"setting": "expected"})

    @unittest.expectedFailure
    def test_propagates_open_error(self) -> None:
        pyproject_path = self.tmp_path / "pyproject.toml"
        pyproject_path.write_text("", encoding="utf-8")

        open_error = PermissionError("permission denied")

        with (
            patch.object(
                self.config_module,
                "_real_io_open",
                Mock(side_effect=open_error),
            ),
            self.assertRaisesRegex(
                PermissionError,
                "permission denied",
            ),
        ):
            self.config_module.load_config_from_file(str(pyproject_path))

    def test_propagates_toml_decode_error(self) -> None:
        pyproject_path = self.tmp_path / "pyproject.toml"
        # use True (PYTHON) instead of true (TOML) to test invalid toml
        pyproject_path.write_text(
            """
[tool.pip-licenses
invalid = True
""",
            encoding="utf-8",
        )

        with self.assertRaises(Exception):  # noqa: B017 -- e.g., almost anything other than SystemExit or nothing
            self.config_module.load_config_from_file(str(pyproject_path))

    def test_handles_missing_and_empty_tables(self) -> None:
        test_cases = [
            ({}, {}),
            ({"tool": {}}, {}),
            ({"tool": {"unrelated_package": {}}}, {}),
            ({"tool": {"pip-licenses": {}}}, {}),
            (
                {"tool": {"pip-licenses": {"enabled": False}}},
                {"enabled": False},
            ),
            (
                {"tool": {"pip-licenses": {"value": None}}},
                {"value": None},
            ),
            (
                {
                    "tool": {
                        "pip-licenses": {
                            "nested": {"key": "value"},
                        }
                    }
                },
                {"nested": {"key": "value"}},
            ),
        ]

        for toml_data, expected in test_cases:
            with self.subTest(toml_data=toml_data):
                pyproject_path = self.tmp_path / "pyproject.toml"
                pyproject_path.write_bytes(b"placeholder")

                with patch.object(
                    self.config_module.tomllib,
                    "load",
                    Mock(return_value=toml_data),
                ):
                    result = self.config_module.load_config_from_file(
                        str(pyproject_path)
                    )

                self.assertEqual(result, expected)


class CoreHelperTestCase(unittest.TestCase):
    def test_equivilant_call_of_get_pkg_info_when_passing_kwargs_with_pkg(
        self,
    ) -> None:  # descriptive name WIP
        """Tests that positional and key-word args are equivalent for `piplicenses.core._get_pkg_info`."""
        _test_packages = piplicenses.importlib_metadata.distributions(
            path=" ".join(sys.path).split()
        )
        _test_configuration = (
            Configuration()
        )  # e.g., empty API piplicenses.cli.config.Configuration
        for _test_pkg in _test_packages:
            self.assertEqual(
                piplicenses.core._get_pkg_info(
                    _test_pkg, **vars(_test_configuration)
                ),  # reference positional form
                piplicenses.core._get_pkg_info(
                    pkg=_test_pkg, **vars(_test_configuration)
                ),  # test key-word form
            )  # GHI-366 -- See https://github.com/poetry-in-the-code/pip-licenses/issues/366

    def test_license_file_search_when_no_license_file_is_declared(
        self,
    ) -> None:
        """GHI-469: a LICENSE in `.dist-info` is found without `License-File`."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            dist_info = Path(tmp_dir) / "nodecl-1.0.dist-info"
            dist_info.mkdir()
            (dist_info / "METADATA").write_text(
                "Metadata-Version: 2.1\nName: nodecl\nVersion: 1.0\n",
                encoding="utf-8",
            )
            (dist_info / "LICENSE").write_text("Some license text", "utf-8")
            (dist_info / "RECORD").write_text(
                "nodecl-1.0.dist-info/METADATA,,\n"
                "nodecl-1.0.dist-info/LICENSE,,\n"
                "nodecl-1.0.dist-info/RECORD,,\n",
                encoding="utf-8",
            )
            pkg = Distribution.at(dist_info)

            pkg_info = piplicenses.core._get_pkg_info(
                pkg, with_license_files=True
            )

        self.assertEqual(pkg_info["license_files"], ["LICENSE"])
        self.assertEqual(pkg_info["license_texts"], ["Some license text"])

    def test_license_file_search_ignores_files_outside_dist_info(
        self,
    ) -> None:
        """GHI-469: vendored licenses and `license.py` are not picked up."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            dist_info = root / "foo-1.0.dist-info"
            (dist_info / "licenses").mkdir(parents=True)
            (root / "foo" / "_vendor" / "bar").mkdir(parents=True)
            (dist_info / "METADATA").write_text(
                "Metadata-Version: 2.1\nName: foo\nVersion: 1.0\n",
                encoding="utf-8",
            )
            (dist_info / "LICENSE").write_text("OWN", "utf-8")
            (dist_info / "licenses" / "COPYING").write_text("OWN2", "utf-8")
            (root / "foo" / "_vendor" / "bar" / "LICENSE").write_text(
                "VENDORED", "utf-8"
            )
            (root / "foo" / "license.py").write_text("x = 1\n", "utf-8")
            (dist_info / "RECORD").write_text(
                "foo-1.0.dist-info/METADATA,,\n"
                "foo-1.0.dist-info/LICENSE,,\n"
                "foo-1.0.dist-info/licenses/COPYING,,\n"
                "foo/_vendor/bar/LICENSE,,\n"
                "foo/license.py,,\n"
                "foo-1.0.dist-info/RECORD,,\n",
                encoding="utf-8",
            )
            pkg = Distribution.at(dist_info)

            pkg_info = piplicenses.core._get_pkg_info(
                pkg, with_license_files=True
            )

        self.assertEqual(
            pkg_info["license_files"], ["LICENSE", "licenses/COPYING"]
        )
        self.assertEqual(pkg_info["license_texts"], ["OWN", "OWN2"])

    def test_license_file_search_stays_inside_the_install_root(
        self,
    ) -> None:
        """GHI-469: the fallback keeps the GHSA-v5g4-rj82-j6hf boundary.

        A `..` entry in RECORD and a symlink pointing out of `.dist-info`
        must not be read, even when the file they name exists.
        """
        with tempfile.TemporaryDirectory() as tmp_dir:
            site = Path(tmp_dir) / "site"
            dist_info = site / "trav-1.0.dist-info"
            dist_info.mkdir(parents=True)
            (Path(tmp_dir) / "LICENSE.private").write_text("SECRET", "utf-8")
            (dist_info / "METADATA").write_text(
                "Metadata-Version: 2.1\nName: trav\nVersion: 1.0\n",
                encoding="utf-8",
            )
            (dist_info / "LICENSE").write_text("OWN", "utf-8")
            record = (
                "trav-1.0.dist-info/METADATA,,\n"
                "trav-1.0.dist-info/LICENSE,,\n"
                "trav-1.0.dist-info/../../LICENSE.private,,\n"
            )
            try:
                (dist_info / "LICENSE.link").symlink_to(
                    Path(tmp_dir) / "LICENSE.private"
                )
            except (OSError, NotImplementedError):
                pass
            else:
                record += "trav-1.0.dist-info/LICENSE.link,,\n"
            (dist_info / "RECORD").write_text(
                record + "trav-1.0.dist-info/RECORD,,\n", encoding="utf-8"
            )
            pkg = Distribution.at(dist_info)

            pkg_info = piplicenses.core._get_pkg_info(
                pkg, with_license_files=True
            )

        self.assertEqual(pkg_info["license_files"], ["LICENSE"])
        self.assertEqual(pkg_info["license_texts"], ["OWN"])

    def test_bad_call_of_get_pkg_info_when_passing_junk(self) -> None:
        """Tests that args for `piplicenses.core._get_pkg_info` are type validated at runtime.

        Unlike static type hints, (which are for developers), this tests that the given `pkg`,
        either as a positional, or as a key-word argument, is indeed a Python Distribution object.
        This ensures a modest limit to typical `kwargs.pop` unboxing issues.
        """
        _test_configuration = (
            Configuration()
        )  # e.g., empty API piplicenses.cli.config.Configuration
        _test_pkg = (
            unittest  # e.g., a module is not the same as a Python Package
        )
        with self.assertRaises(TypeError):
            _ = piplicenses.core._get_pkg_info(
                pkg=_test_pkg, **vars(_test_configuration)
            )  # test key-word form


# load html_helper stuff
from piplicenses.output._html_helpers import (
    attrs_to_str,
    escape_html,
    generate_html_id,
    wrap_pre,
    wrap_tag,
)


class HTMLHelperTestCase(unittest.TestCase):
    def test_None_encoded_as_empty_string(
        self,
    ) -> None:  # descriptive name WIP
        """Tests that escape_html will return an empty string for None."""
        _test_fixture_list = [None, ""]
        for _test_fixture in _test_fixture_list:
            self.assertEqual(
                # ignore types in actual runtime behavior
                escape_html(_test_fixture),  # type: ignore[arg-type]
                "",
                "expected escape_html to return an empty string.",
            )

    def test_attrs_work_at_all(self) -> None:
        """Test that attributes work in html generation"""
        # TODO: could try more than just foo bar
        # e.g., in a loop of mapped [ (in, expect), ... ] cases
        _test_sample = attrs_to_str({"id": "foo", "class": "bar"})
        self.assertIn(' id="foo"', _test_sample, "expected ID attribute")
        self.assertIn(' class="bar"', _test_sample, "expected Class attribute")

    def test_attrs_work_given_default_arguments(self) -> None:
        """test that attrs_to_str is transparent without a mapping."""
        _test_fixture = wrap_tag("p")
        self.assertEqual(_test_fixture, "<p>\n\n</p>")

    def test_inline_with_content_and_attributes(self) -> None:
        attrs = {"class": "note", "id": "example"}
        _test_html = wrap_tag("span", "Hello", attrs, inline=True)
        # note: check presence and then order
        self.assertIn(' id="example"', _test_html, "expected ID attribute")
        self.assertIn(' class="note"', _test_html, "expected Class attribute")
        self.assertIn(
            '<span class="note" id="example">Hello</span>',
            _test_html,
            "expected BOTH Class & ID attributes, AND in that order.",
            # heuristic order: this may be flaky due to order of tags.
        )

    def test_block_with_content_and_attributes(self) -> None:
        attrs = {"id": "example"}
        _test_html = wrap_tag("div", "Content", attrs)
        self.assertIn(
            '<div id="example">\nContent\n</div>',
            _test_html,
        )

    def test_block_with_empty_content(self) -> None:
        _test_html = wrap_tag("section", "", None, inline=False)
        self.assertIn(
            "<section>\n\n</section>",
            _test_html,
        )

    def test_pre_block_with_empty_contents(self) -> None:
        _test_html = wrap_pre(
            "",
            None,
        )
        self.assertIn(
            "<pre>\n\n</pre>",
            _test_html,
        )

    def test_pre_block_with_some_contents(self) -> None:
        _test_html = wrap_pre(
            "Hello",
            None,
        )
        self.assertIn(
            "<pre>\nHello\n</pre>",
            _test_html,
        )

    def test_preserves_safe_characters(self) -> None:
        self.assertEqual(generate_html_id("Alpha_123-x"), "Alpha_123-x")

    def test_replaces_unsafe_characters_with_dashes(self) -> None:
        self.assertEqual(generate_html_id("hello world!"), "hello-world")
        self.assertEqual(generate_html_id("hello!world!"), "hello-world")

    def test_collapses_consecutive_dashes(self) -> None:
        self.assertEqual(generate_html_id("a---b"), "a-b")

    def test_trims_leading_and_trailing_dashes(self) -> None:
        self.assertEqual(generate_html_id("--hello--"), "hello")

    def test_combines_base_and_suffix(self) -> None:
        self.assertEqual(generate_html_id("section", "title"), "section-title")

    def test_sanitizes_base_and_suffix_together(self) -> None:
        self.assertEqual(
            generate_html_id("sec tion", "sub/title"), "sec-tion-sub-title"
        )

    def test_none_suffix_uses_base_only(self) -> None:
        self.assertEqual(generate_html_id("section", None), "section")

    def test_none_base_falls_back_to_id(self) -> None:
        """actually test behavior of passing None"""
        self.assertEqual(generate_html_id(None), "id")  # type: ignore[arg-type]

    def test_empty_base_falls_back_to_id(self) -> None:
        self.assertEqual(generate_html_id(""), "id")

    def test_only_unsafe_characters_falls_back_to_id(self) -> None:
        self.assertEqual(generate_html_id(" !!! "), "id")

    def test_empty_result_after_suffix_combination_falls_back_to_id(
        self,
    ) -> None:
        self.assertEqual(generate_html_id("", ""), "id")

    def test_suffix_can_contain_underscores_and_hyphens(self) -> None:
        self.assertEqual(generate_html_id("item", "part_2-x"), "item-part_2-x")


INVALID_PATH_FIXTURE = "/var/some/unlikly/path/that/should/not/be"


class TestEdges(unittest.TestCase):
    """Misc tests of otherwise uncovered areas of the codebase.

    1. helpers of configuration.
    2. Skippable test for the edge-case of non-exsistant files or paths.
    """

    def test_config_helper_input_becomes_a_set(self) -> None:
        _config_instance = Configuration()
        _some_input = "foo; bar"
        _norm_input = set({"foo", "bar"})
        self.assertEqual(_config_instance._normalize_to_set(None), set())
        self.assertNotEqual(_some_input, _norm_input)
        self.assertEqual(
            _config_instance._normalize_to_set(_some_input),
            _norm_input,
        )

    def test_config_helper_set_becomes_a_semi_str(self) -> None:
        _config_instance = Configuration()
        _norm_input = set({"foo", "bar"})
        _semi_input = "foo; bar"  # unsorted
        _semi_expected = "bar;foo"  # serialized (sorted)
        self.assertIsNotNone(_config_instance._serialize_to_semi_str(None))
        self.assertEqual(_config_instance._serialize_to_semi_str(None), "")
        self.assertNotEqual(_semi_input, _norm_input)
        self.assertNotEqual(_semi_input, _semi_expected)
        self.assertEqual(
            _config_instance._serialize_to_semi_str(_norm_input),
            _semi_expected,
        )
        self.assertNotEqual(
            _config_instance._serialize_to_semi_str(_norm_input),
            _semi_input,
        )
        self.assertEqual(
            _semi_expected,
            _config_instance._serialize_to_semi_str(
                _config_instance._normalize_to_set(_semi_input)
            ),
        )

    def test_handle_missing_arg_config_path_load(self) -> None:
        self.assertEqual(
            # test actual runtime behavior
            load_config_from_file(None),  # type: ignore[arg-type]
            {},
        )

    @unittest.skipIf(
        Path(INVALID_PATH_FIXTURE).exists(),
        "Invalid test, b/c path Actually exists",
    )
    def test_handle_invalid_config_path_load(self) -> None:
        self.assertFalse(
            Path(INVALID_PATH_FIXTURE).exists(),
        )
        self.assertEqual(
            load_config_from_file(INVALID_PATH_FIXTURE),
            {},
        )

    @unittest.skipIf(
        Path(INVALID_PATH_FIXTURE).exists(),
        "Invalid test, b/c path Actually exists",
    )
    def test_handle_invalid_config_file_load(self) -> None:
        _test_config_file_fixture = f"{INVALID_PATH_FIXTURE}/pyproject.toml"
        self.assertFalse(
            Path(_test_config_file_fixture).exists(),
        )
        _test_fixture_res = load_config_from_file(_test_config_file_fixture)
        self.assertIsNotNone(_test_fixture_res, "Expected {}, but got None!")
        self.assertEqual(
            _test_fixture_res,
            {},
        )


class CommandLineSmokeTests(TestEdges):
    @staticmethod
    def _run_cli(*args: str) -> tuple[int, str, str]:
        """
        Invoke the CLI entrypoint in-process, mirroring the existing
        SystemExit-based patterns used elsewhere in this suite.

        This avoids a real subprocess while still testing the actual
        main() command flow.
        """
        import io  # always import for guiding mypy, as per PEP-749

        stdout_buffer = io.StringIO()
        stderr_buffer = io.StringIO()

        old_argv = sys.argv[:]
        old_stdout = sys.stdout
        old_stderr = sys.stderr

        sys.argv = ["pip-licenses", *args]
        sys.stdout = stdout_buffer
        sys.stderr = stderr_buffer

        exit_code = 0
        # GHI #81 -- early prototype for an API
        try:
            try:
                try:
                    import piplicenses.__main__ as cli_module

                    cli_main = cli_module.main
                except (ImportError, ModuleNotFoundError) as _ierr:
                    raise unittest.SkipTest(
                        "Can't import pip-licenses main. See GHI-81"
                    ) from _ierr

                cli_main()
            except SystemExit as _expected:
                print(
                    f"Caught expected {_expected!r} (with code {_expected.code}).",
                    file=old_stderr,
                )
                err_msg: str = (
                    next((s for s in _expected.args if isinstance(s, str)), "")
                    or f"{_expected.args}"  # e.g., if default or None then describe
                )
                ext_code: int = next(
                    (i for i in _expected.args if isinstance(i, int)), 0
                )
                if isinstance(ext_code, int):
                    exit_code = ext_code
                elif ext_code is None:
                    exit_code = 0
                else:
                    exit_code = 1
                if isinstance(err_msg, str):
                    if exit_code >= 1:
                        print(
                            err_msg,
                            file=stderr_buffer,
                        )
                    else:
                        print(
                            err_msg,
                            file=stdout_buffer,
                        )
        finally:
            sys.argv = old_argv
            sys.stdout = old_stdout
            sys.stderr = old_stderr

        return exit_code, stdout_buffer.getvalue(), stderr_buffer.getvalue()

    def test_cli_formats_smoke(self) -> None:
        for fmt in (
            "plain",
            "markdown",
            "rst",
            "html",
            "json",
            "csv",
            "plain-vertical",
        ):
            with self.subTest(format=fmt):
                code, out, err = self._run_cli(
                    f"--format={fmt}",
                    "--packages=pytest",
                )
                self.assertEqual(
                    code,
                    0,
                    msg=f"format={fmt} failed: stdout={out!r} stderr={err!r}",
                )
                combined = out + err
                self.assertIn("pytest", combined.lower())

    def test_cli_output_file_writes_content(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "licenses.json"
            if output_path.exists():
                self.skipTest("Temp dir already exists; can not test.")
            code, out, err = self._run_cli(
                "--format=json",
                "--packages=pytest",
                f"--output-file={output_path}",
            )
            # GHI #389 -- verify output-file writes some content
            self.assertEqual(code, 0, msg=f"stdout={out!r} stderr={err!r}")
            self.assertTrue(output_path.exists())
            self.assertIn("created path:", out)
            self.assertIn('"Name"', output_path.read_text(encoding="utf-8"))

    def test_cli_output_file_rejects_invalid_path(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            bad_path = Path(temp_dir) / "missing" / "nested" / "licenses.txt"
            if bad_path.exists():
                self.skipTest("Temp bad-path already exists; can not test.")
            code, out, err = self._run_cli(
                "--format=plain",
                "--packages=pytest",
                f"--output-file={bad_path}",
            )
            # GHI #389 -- verify output-file errors on bad path
            self.assertEqual(code, 1, msg=f"stdout={out!r} stderr={err!r}")
            self.assertIn("check path: --output-file", err)
            self.assertFalse(bad_path.exists())

    def test_legacy_string_value_is_preserved_for_dynamic_field(self) -> None:
        """Keep a legacy string metadata value intact in plain output."""
        args = create_parser().parse_args(["--format=plain"])
        packages = [{"license_files": "LICENSE.txt"}]
        with patch(
            "piplicenses.output.tables.get_packages", return_value=packages
        ):
            table = create_licenses_table(args, ["LicenseFiles"])
        self.assertEqual(table.rows, [["LICENSE.txt"]])

    def test_singular_and_plural_license_fields_use_own_sources(
        self,
    ) -> None:
        """Singular fields read the legacy scalars, plural the v6 lists."""
        packages = [
            {
                "license_file": "LEGACY_LICENSE",
                "license_text": "legacy license text",
                "license_files": ["COPYING", "LICENSE"],
                "license_texts": ["first text", "second text"],
            }
        ]
        fields = ["LicenseFile", "LicenseText", "LicenseFiles", "LicenseTexts"]
        for format_ in ("json", "plain"):
            with self.subTest(format_=format_):
                args = create_parser().parse_args([f"--format={format_}"])
                with patch(
                    "piplicenses.output.tables.get_packages",
                    return_value=packages,
                ):
                    table = create_licenses_table(args, fields)
                single_file, single_text, plural_files, plural_texts = (
                    table.rows[0]
                )
                self.assertEqual(single_file, "LEGACY_LICENSE")
                self.assertEqual(single_text, "legacy license text")
                if format_ == "json":
                    self.assertEqual(plural_files, ["COPYING", "LICENSE"])
                    self.assertEqual(
                        plural_texts, ["first text", "second text"]
                    )
                else:
                    self.assertEqual(plural_files, "COPYING, LICENSE")
                    self.assertEqual(plural_texts, "first text, second text")

    def test_license_names_are_sorted(self) -> None:
        """Keep the order of several licenses stable between runs (GHI #104)."""
        args = create_parser().parse_args(["--from=all"])
        classifiers = [
            "Zope Public License",
            "MIT License",
            "Apache Software License",
            "ISC License (ISCL)",
            "BSD License",
            "Mozilla Public License 2.0 (MPL 2.0)",
        ]
        packages = [
            {
                "license_classifier": classifiers,
                "license_metadata": "MIT",
                "license_expression": LICENSE_UNKNOWN,
            }
        ]
        with patch(
            "piplicenses.output.tables.get_packages", return_value=packages
        ):
            table = create_licenses_table(args, ["License"])
        self.assertEqual(
            table.rows, [["; ".join(sorted([*classifiers, "MIT"]))]]
        )


# MARK: Legacy style tests

import pytest
from _pytest.capture import CaptureFixture

# TODO: The rest of the tests are to-be refactored around unittest eventually
# This is considered technical debt as the test cases are still relevant,
# so care must be taken when migrating the tests.


class MockStdStream:
    def __init__(self) -> None:
        self.printed = ""

    def write(self: MockStdStream, p: str) -> None:
        self.printed += p


def test_output_file_success(monkeypatch: pytest.MonkeyPatch) -> None:
    import io  # always import for guiding mypy, as per PEP-749

    def mocked_open(*args: Any, **kwargs: Any) -> io.TextIOWrapper:
        import tempfile

        return tempfile.TemporaryFile("w")

    mocked_stdout = MockStdStream()
    mocked_stderr = MockStdStream()
    monkeypatch.setattr(piplicenses.output.consoles, "open", mocked_open)
    monkeypatch.setattr(sys.stdout, "write", mocked_stdout.write)
    monkeypatch.setattr(sys.stderr, "write", mocked_stderr.write)
    monkeypatch.setattr(sys, "exit", lambda n: None)

    try:
        save_if_needs("/foo/bar.txt", "license list")
    except SystemExit as _expected:
        print(
            f"Caught expected {_expected} (with code {_expected.code}). But Ignoring for test."
        )
        # err_msg = str(_expected)  # unused for this test
        ext_code: int = next(i for i in _expected.args if isinstance(i, int))
        assert 0 == ext_code

    assert "created path: " in mocked_stdout.printed
    assert "" == mocked_stderr.printed


def test_output_file_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def mocked_open(*args: Any, **kwargs: Any) -> None:
        raise OSError

    mocked_stdout = MockStdStream()
    mocked_stderr = MockStdStream()
    monkeypatch.setattr(piplicenses.output.consoles, "open", mocked_open)
    monkeypatch.setattr(sys.stdout, "write", mocked_stdout.write)
    monkeypatch.setattr(sys.stderr, "write", mocked_stderr.write)
    monkeypatch.setattr(sys, "exit", lambda n: None)

    try:
        save_if_needs("/foo/bar.txt", "license list")
    except SystemExit as _expected:
        print(
            f"Caught expected {_expected} (with code {_expected.code}). But Ignoring for test.",
            file=sys.stderr,
        )
        err_msg = str(_expected)
        assert "check path: " in err_msg
        ext_code: int = next(i for i in _expected.args if isinstance(i, int))
        assert 1 == ext_code

    assert "" == mocked_stdout.printed.strip()
    # assert ("check path: " in mocked_stderr.printed)


def test_output_file_none(monkeypatch: pytest.MonkeyPatch) -> None:
    mocked_stdout = MockStdStream()
    mocked_stderr = MockStdStream()
    monkeypatch.setattr(sys.stdout, "write", mocked_stdout.write)
    monkeypatch.setattr(sys.stderr, "write", mocked_stderr.write)

    try:
        save_if_needs(None, "license list")  # type: ignore[arg-type]
    except SystemExit as _expected:
        print(
            f"Caught expected {_expected} (with code {_expected.code}). But Ignoring for test.",
            file=sys.stderr,
        )
    # stdout and stderr are expected not to be called
    assert "" == mocked_stdout.printed
    assert ("" == mocked_stderr.printed) or (
        mocked_stderr.printed.startswith("Caught expected ")
        and mocked_stderr.printed.endswith(". But Ignoring for test.")
    )


def test_allow_only_flag_is_stable(monkeypatch: pytest.MonkeyPatch) -> None:
    licenses = (
        "Bsd License",
        "BSD-3-Clause",  # v6 considers this unique
        "BSD-2-Clause",  # v6 considers this unique
        "Apache Software License",
        "Apache-2.0",  # edge-case on some systems (e.g., importlib_metadata==8.7.1)
        "Apache-2.0 OR BSD-2-Clause",  # v6 considers this unique (e.g., packaging==26.2)
        "Mozilla Public License 2.0 (MPL 2.0)",
        "Python Software Foundation License",
        "Public Domain",
        "GNU General Public License (GPL)",
        "GNU Library or Lesser General Public License (LGPL)",
    )
    allow_only_args = ["--allow-only={}".format(";".join(licenses))]
    mocked_stdout = MockStdStream()
    mocked_stderr = MockStdStream()
    monkeypatch.setattr(sys.stdout, "write", mocked_stdout.write)
    monkeypatch.setattr(sys.stderr, "write", mocked_stderr.write)
    monkeypatch.setattr(sys, "exit", lambda n: None)
    args = create_parser().parse_args(allow_only_args)
    try:
        create_licenses_table(args)
    except SystemExit as _expected:
        print(
            f"Caught expected {_expected}. But Ignoring for test.",
            file=sys.stderr,
        )

    assert "" == mocked_stdout.printed.strip()
    # just need to reach end for this test


def test_allow_only(monkeypatch: pytest.MonkeyPatch) -> None:
    licenses = (
        "Bsd License",
        "BSD-3-Clause",  # v6 considers this unique
        "BSD-2-Clause",  # v6 considers this unique
        "Apache Software License",
        "Apache-2.0",  # edge-case on some systems (e.g., importlib_metadata==8.7.1)
        "Apache-2.0 OR BSD-2-Clause",  # v6 considers this unique (e.g., packaging==26.2)
        "Mozilla Public License 2.0 (MPL 2.0)",
        "Python Software Foundation License",
        "Public Domain",
        "GNU General Public License (GPL)",
        "GNU Library or Lesser General Public License (LGPL)",
    )
    # Check a single known package, so that other packages installed in the
    # environment (system packages in a distribution build root, for example)
    # cannot be reported first.
    allow_only_args = [
        "--allow-only={}".format(";".join(licenses)),
        "--packages=pluggy",
    ]
    mocked_stdout = MockStdStream()
    mocked_stderr = MockStdStream()
    monkeypatch.setattr(sys.stdout, "write", mocked_stdout.write)
    monkeypatch.setattr(sys.stderr, "write", mocked_stderr.write)
    monkeypatch.setattr(sys, "exit", lambda n: None)
    args = create_parser().parse_args(allow_only_args)
    try:
        create_licenses_table(args)
    except SystemExit as _expected:
        print(
            f"Caught expected {_expected}. But Non-fatal for test.",
            file=sys.stderr,
        )

    assert "" == mocked_stdout.printed.strip()
    assert (
        (
            "license MIT License not in allow-only licenses was found for package"
            in mocked_stderr.printed
        )
        or (
            "license MIT not in allow-only licenses was found for package"
            in mocked_stderr.printed
        )
        or (  # v6 after GHI-414 fix
            "license MIT; MIT License not in allow-only licenses was found for package"
            in mocked_stderr.printed
        )
        or (
            "license Unlicense not in allow-only licenses was found for package"
            in mocked_stderr.printed
        )
    )  # GHI #292 -- MIT License has become abbreviated to just MIT for some
    # GHI #338 -- filelock <3.23.0 reports Unlicense instead of MIT
    # GHI #364 -- circa v6.0.0b8 packaging reports a licence-expression exactly


def test_allow_only_partial(monkeypatch: pytest.MonkeyPatch) -> None:
    licenses = (
        "Bsd",  # GHI #364 -- in v6 even matches bsd from a license-expression with an 'OR'
        "Apache",
        "Mozilla Public License 2.0 (MPL 2.0)",
        "Python Software Foundation License",
        "Public Domain",
        "GNU General Public License (GPL)",
        "GNU Library or Lesser General Public License (LGPL)",
    )
    allow_only_args = [
        "--partial-match",
        "--allow-only={}".format(";".join(licenses)),
        "--packages=pluggy",
    ]
    mocked_stdout = MockStdStream()
    mocked_stderr = MockStdStream()
    monkeypatch.setattr(sys.stdout, "write", mocked_stdout.write)
    monkeypatch.setattr(sys.stderr, "write", mocked_stderr.write)
    monkeypatch.setattr(sys, "exit", lambda n: None)
    args = create_parser().parse_args(allow_only_args)
    try:
        create_licenses_table(args)
    except SystemExit as _expected:
        print(
            f"Caught expected {_expected}. Non-fatal for test.",
            file=sys.stderr,
        )

    assert "" == mocked_stdout.printed.strip()
    assert (
        " not in allow-only licenses was found for package"
        in mocked_stderr.printed
    ) and (
        "license MIT" in mocked_stderr.printed
        or "license Unlicense" in mocked_stderr.printed
    )  # GHI #292 -- partial match may omit 'License'
    # GHI #338 -- filelock <3.23.0 reports Unlicense instead of MIT


def test_allow_only_with_empty_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # same as test_allow_only but with extra semicolons/whitespace
    licenses = (
        "Bsd License",
        "BSD-3-Clause",  # v6 considers this unique
        "BSD-2-Clause",  # v6 considers this unique
        "Apache Software License",
        "Apache-2.0",  # edge-case on some systems (e.g., importlib_metadata==8.7.1)
        "Apache-2.0 OR BSD-2-Clause",  # v6 considers this unique (e.g., packaging==26.2)
        "Mozilla Public License 2.0 (MPL 2.0)",
        "Python Software Foundation License",
        "Public Domain",
        "GNU General Public License (GPL)",
        "GNU Library or Lesser General Public License (LGPL)",
    )
    # leading/trailing and consecutive semicolons + spaces
    allow_only_args = [
        "--allow-only= ; ;{};; ".format(";".join(licenses)),
        "--packages=pluggy",
    ]
    mocked_stdout = MockStdStream()
    mocked_stderr = MockStdStream()
    monkeypatch.setattr(sys.stdout, "write", mocked_stdout.write)
    monkeypatch.setattr(sys.stderr, "write", mocked_stderr.write)
    monkeypatch.setattr(sys, "exit", lambda n: None)
    args = create_parser().parse_args(allow_only_args)
    try:
        create_licenses_table(args)
    except SystemExit as _expected:
        print(
            f"Caught expected {_expected}. Non-fatal for test.",
            file=sys.stderr,
        )

    assert "" == mocked_stdout.printed.strip()
    assert (
        " not in allow-only licenses was found for package"
        in mocked_stderr.printed
    ) and (
        "license MIT" in mocked_stderr.printed
        or "license Unlicense" in mocked_stderr.printed
    )  # GHI #292 -- partial match may omit 'License'
    # GHI #338 -- filelock <3.23.0 reports Unlicense instead of MIT


def test_fail_on_with_empty_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # include extra semicolons/whitespace around the entry
    licenses = ("MIT license",)
    fail_on_args = ["--fail-on=;;  {} ;".format(";".join(licenses))]
    mocked_stdout = MockStdStream()
    mocked_stderr = MockStdStream()
    monkeypatch.setattr(sys.stdout, "write", mocked_stdout.write)
    monkeypatch.setattr(sys.stderr, "write", mocked_stderr.write)
    monkeypatch.setattr(sys, "exit", lambda n: None)
    args = create_parser().parse_args(fail_on_args)
    try:
        create_licenses_table(args)
    except SystemExit as _expected:
        print(
            f"Caught expected {_expected}. Non-fatal for test.",
            file=sys.stderr,
        )

    assert "" == mocked_stdout.printed.strip()
    assert (
        "fail-on license MIT License was found for package"
        in mocked_stderr.printed
    )


def test_different_python() -> None:
    import tempfile
    from venv import (  # type: ignore[attr-defined]  # ty: ignore[unused-ignore-comment]
        subprocess as venv_subprocess,  # ty: ignore[unresolved-import]
    )  # local import -- this works and limits exposing the dangerous subprocess module globally

    _warning_skip: str = "Testing via venv unsupported. Skipping."

    class TempEnvBuild(venv.EnvBuilder):
        def post_setup(self, context: SimpleNamespace) -> None:
            self.context = context

    with tempfile.TemporaryDirectory() as target_dir_path:
        python_exec = None
        try:
            venv_builder = TempEnvBuild(with_pip=True)
            venv_builder.create(str(target_dir_path))
            python_exec = venv_builder.context.env_exe
        except venv_subprocess.CalledProcessError as skip_cause:
            # GHI #389 -- e.g., skip if test is in a nested venv run
            raise unittest.SkipTest(_warning_skip) from skip_cause
        python_arg = f"--python={python_exec}" if python_exec else ""
        args = create_parser().parse_args([python_arg, "-s", "-f=json"])
        pkgs = get_packages(args)
        package_names = sorted(set(str(p["name"]) for p in pkgs))
        print(package_names)

    expected_packages = ["pip"]
    if sys.version_info < (3, 12, 0):
        expected_packages.append("setuptools")
    assert package_names == expected_packages


def test_fail_on(monkeypatch: pytest.MonkeyPatch) -> None:
    licenses = ("MIT license",)
    allow_only_args = ["--fail-on={}".format(";".join(licenses))]
    mocked_stdout = MockStdStream()
    mocked_stderr = MockStdStream()
    monkeypatch.setattr(sys.stdout, "write", mocked_stdout.write)
    monkeypatch.setattr(sys.stderr, "write", mocked_stderr.write)
    monkeypatch.setattr(sys, "exit", lambda n: None)
    args = create_parser().parse_args(allow_only_args)
    try:
        create_licenses_table(args)
    except SystemExit as _expected:
        print(
            f"Caught expected {_expected}. Non-fatal for test.",
            file=sys.stderr,
        )

    assert "" == mocked_stdout.printed.strip()
    assert (
        "fail-on license MIT License was found for package"
        in mocked_stderr.printed
    )


def test_fail_on_partial_match(monkeypatch: pytest.MonkeyPatch) -> None:
    licenses = ("MIT",)
    allow_only_args = [
        "--partial-match",
        "--fail-on={}".format(";".join(licenses)),
    ]
    mocked_stdout = MockStdStream()
    mocked_stderr = MockStdStream()
    monkeypatch.setattr(sys.stdout, "write", mocked_stdout.write)
    monkeypatch.setattr(sys.stderr, "write", mocked_stderr.write)
    monkeypatch.setattr(sys, "exit", lambda n: None)
    args = create_parser().parse_args(allow_only_args)
    try:
        create_licenses_table(args)
    except SystemExit as _expected:
        print(
            f"Caught expected {_expected}. Non-fatal for test.",
            file=sys.stderr,
        )

    assert "" == mocked_stdout.printed.strip()
    assert (
        "fail-on license MIT" in mocked_stderr.printed
    ) and (  # GHI 292 -- partial match may omit 'License'
        " was found for package" in mocked_stderr.printed
    )


class GetPackagesWarningTests(unittest.TestCase):
    def test_warns_when_it_finds_no_packages(self) -> None:
        args = create_parser().parse_args(["--packages=no-such-package"])
        stderr = StringIO()

        with redirect_stderr(stderr):
            packages = list(get_packages(args))

        self.assertEqual(packages, [])
        self.assertIn(
            f"no packages found in the environment of {sys.executable!r}",
            stderr.getvalue(),
        )

    def test_does_not_warn_when_it_finds_packages(self) -> None:
        args = create_parser().parse_args(["--packages=pytest"])
        stderr = StringIO()

        with redirect_stderr(stderr):
            packages = list(get_packages(args))

        self.assertEqual([package["name"] for package in packages], ["pytest"])
        self.assertNotIn("no packages found", stderr.getvalue())


def test_warn_on(monkeypatch: pytest.MonkeyPatch) -> None:
    licenses = ("MIT license",)
    warn_on_args = ["--warn-on={}".format(";".join(licenses))]
    mocked_stdout = MockStdStream()
    mocked_stderr = MockStdStream()
    monkeypatch.setattr(sys.stdout, "write", mocked_stdout.write)
    monkeypatch.setattr(sys.stderr, "write", mocked_stderr.write)
    exit_codes = []
    monkeypatch.setattr(sys, "exit", lambda n: exit_codes.append(n))
    args = create_parser().parse_args(warn_on_args)
    create_licenses_table(args)

    assert "" == mocked_stdout.printed.strip()
    assert (
        "warn-on license MIT" in mocked_stderr.printed
        and " was found for package" in mocked_stderr.printed
    )
    # a warning never fails the run
    assert exit_codes == []


def test_warn_on_does_not_stop_at_the_first_occurrence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class MockDist(Distribution):
        def __init__(self, name: str, version: str, license_name: str) -> None:
            self._metadata = email.message.Message()
            self._metadata["Name"] = name
            self._metadata["Version"] = version
            self._metadata["License"] = license_name

        if sys.version_info >= (3, 14):

            def locate_file(
                self,
                path: Union[str, os.PathLike[str]],
            ) -> SimplePath:
                raise NotImplementedError("MockDist is not able to do that.")

        def read_text(self, filename: str) -> Union[str, None]:
            return None

        @property
        def metadata(self) -> email.message.Message:  # type: ignore[override]
            return self._metadata

        @property
        def version(self) -> str:
            return self._metadata["Version"]

    monkeypatch.setattr(
        piplicenses.core.importlib_metadata,
        "distributions",
        lambda *args, **kwargs: [
            MockDist("alpha", "1.0", "MIT License"),  # type: ignore[abstract]
            MockDist("beta", "2.0", "MIT License"),  # type: ignore[abstract]
        ],
    )
    warn_on_args = ["--warn-on=MIT License"]
    mocked_stdout = MockStdStream()
    mocked_stderr = MockStdStream()
    monkeypatch.setattr(sys.stdout, "write", mocked_stdout.write)
    monkeypatch.setattr(sys.stderr, "write", mocked_stderr.write)
    exit_codes = []
    monkeypatch.setattr(sys, "exit", lambda n: exit_codes.append(n))
    args = create_parser().parse_args(warn_on_args)
    create_licenses_table(args)

    assert "" == mocked_stdout.printed.strip()
    assert (
        "warn-on license MIT License was found for package alpha:1.0\n"
        "warn-on license MIT License was found for package beta:2.0\n"
        == mocked_stderr.printed
    )
    assert exit_codes == []


def test_warn_on_partial_match(monkeypatch: pytest.MonkeyPatch) -> None:
    licenses = ("MIT",)
    warn_on_args = [
        "--partial-match",
        "--warn-on={}".format(";".join(licenses)),
    ]
    mocked_stdout = MockStdStream()
    mocked_stderr = MockStdStream()
    monkeypatch.setattr(sys.stdout, "write", mocked_stdout.write)
    monkeypatch.setattr(sys.stderr, "write", mocked_stderr.write)
    exit_codes = []
    monkeypatch.setattr(sys, "exit", lambda n: exit_codes.append(n))
    args = create_parser().parse_args(warn_on_args)
    create_licenses_table(args)

    assert "" == mocked_stdout.printed.strip()
    assert (
        "warn-on license" in mocked_stderr.printed
        and "MIT" in mocked_stderr.printed
    )
    assert exit_codes == []


def test_warn_on_with_empty_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    licenses = ("MIT license",)
    warn_on_args = ["--warn-on=;;  {} ;".format(";".join(licenses))]
    mocked_stdout = MockStdStream()
    mocked_stderr = MockStdStream()
    monkeypatch.setattr(sys.stdout, "write", mocked_stdout.write)
    monkeypatch.setattr(sys.stderr, "write", mocked_stderr.write)
    exit_codes = []
    monkeypatch.setattr(sys, "exit", lambda n: exit_codes.append(n))
    args = create_parser().parse_args(warn_on_args)
    create_licenses_table(args)

    assert "" == mocked_stdout.printed.strip()
    assert (
        "warn-on license MIT" in mocked_stderr.printed
        and " was found for package" in mocked_stderr.printed
    )
    assert exit_codes == []


def test_warn_on_non_string_item(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeItem:
        def __str__(self) -> str:
            return "MIT License"

    licenses = ("MIT license",)
    warn_on_args = ["--warn-on={}".format(";".join(licenses))]
    mocked_stdout = MockStdStream()
    mocked_stderr = MockStdStream()
    monkeypatch.setattr(sys.stdout, "write", mocked_stdout.write)
    monkeypatch.setattr(sys.stderr, "write", mocked_stderr.write)
    exit_codes = []
    monkeypatch.setattr(sys, "exit", lambda n: exit_codes.append(n))
    args = create_parser().parse_args(warn_on_args)
    # The parser normalises --warn-on to a set, so a non-string element is added,
    # not appended; get_packages() stringifies it like any other entry.
    args.warn_on.add(FakeItem())  # type: ignore[arg-type]
    create_licenses_table(args)

    assert "" == mocked_stdout.printed.strip()
    assert (
        "warn-on license MIT" in mocked_stderr.printed
        and " was found for package" in mocked_stderr.printed
    )
    assert exit_codes == []


def test_enums() -> None:
    class TestEnum(Enum):
        PLAIN = P = auto()
        JSON_LICENSE_FINDER = JLF = auto()

    assert TestEnum.PLAIN == TestEnum.P
    assert (
        getattr(TestEnum, value_to_enum_key("jlf"))
        == TestEnum.JSON_LICENSE_FINDER
    )
    assert value_to_enum_key("jlf") == "JLF"
    assert value_to_enum_key("json-license-finder") == "JSON_LICENSE_FINDER"
    assert (
        enum_key_to_value(TestEnum.JSON_LICENSE_FINDER)
        == "json-license-finder"
    )
    assert enum_key_to_value(TestEnum.PLAIN) == "plain"


@pytest.fixture(scope="package")
def parser() -> CompatibleArgumentParser:
    return create_parser()


def test_verify_args(
    parser: CompatibleArgumentParser, capsys: CaptureFixture
) -> None:
    # --with-license-file missing
    with pytest.raises(SystemExit) as ex:
        parser.parse_args(["--no-license-path"])
    capture = capsys.readouterr().err
    for arg in ("--no-license-path", "--with-license-file"):
        assert arg in capture

    with pytest.raises(SystemExit) as ex:
        parser.parse_args(["--with-notice-file"])
    capture = capsys.readouterr().err
    for arg in ("--with-notice-file", "--with-license-file"):
        assert arg in capture

    # --filter-strings missing
    with pytest.raises(SystemExit) as ex:
        parser.parse_args(["--filter-code-page=utf8"])
    capture = capsys.readouterr().err
    for arg in ("--filter-code-page", "--filter-strings"):
        assert arg in capture

    # invalid code-page
    with pytest.raises(SystemExit) as ex:
        parser.parse_args(["--filter-strings", "--filter-code-page=XX"])
    capture = capsys.readouterr().err
    for arg in ("invalid code", "--filter-code-page"):
        assert arg in capture

    # partial and simple options depend on verification flags
    with pytest.raises(SystemExit) as ex:
        parser.parse_args(["--partial-match"])
    capture = capsys.readouterr().err
    for arg in (
        "--allow-on",
        "--fail-on",
        "--partial-match",
        "--simple-match",
        "--warn-on",
    ):
        assert arg in capture


def test_normalize_pkg_name() -> None:
    expected_normalized_name = "pip-licenses"

    assert normalize_pkg_name("pip_licenses") == expected_normalized_name
    assert normalize_pkg_name("pip.licenses") == expected_normalized_name
    assert normalize_pkg_name("Pip-Licenses") == expected_normalized_name


def test_normalize_version() -> None:
    """
    Test normalize_version function with various version strings.
    """
    # Test 1: Simple release version
    assert normalize_version("1.0.0") == "1.0.0"
    # Test 2: Version with 'v' prefix
    assert normalize_version("v2.0.0") == "2.0.0"
    # Test 3: Pre-release version
    assert normalize_version("1.0.0-alpha") == "1.0.0alpha0"
    # Test 4: Beta pre-release version
    assert normalize_version("1.0.0-beta.1") == "1.0.0beta1"
    # Test 5: Release candidate version
    assert normalize_version("2.0.0-rc.1") == "2.0.0rc1"
    # Test 6: Post-release version
    assert normalize_version("1.0.0.post1") == "1.0.0post1"
    # Test 7: Development release version
    assert normalize_version("1.0.0.dev3") == "1.0.0dev3"
    # Test 8: Local version
    assert normalize_version("1.2.3+local") == "1.2.3+local"
    # Test 9: Pre-release with local version
    assert normalize_version("1.0.0-alpha.1+local") == "1.0.0alpha1+local"
    # Test 10: Complex version with all match groups
    assert (
        normalize_version("2.0.0-beta.3.post2.dev1") == "2.0.0beta3post2dev1"
    )
    # Test 11: GHI-423 '1.0-rc1' is canonically a match of '1.0rc1'
    assert normalize_version("1.0-rc1") == "1.0rc1"
    # Test 12: GHI-439 implicit post-release number and implicit post release
    assert normalize_version("1.0post") == "1.0post0"
    assert normalize_version("1.0-1") == "1.0post1"
    # Test 13: GHI-439 a bare '-' is not an implicit post release
    assert normalize_version("1.0-") == ""
    # Test 14: GHI-439 implicit pre-release and dev release numbers
    assert normalize_version("1.0pre") == "1.0pre0"
    assert normalize_version("1.0dev") == "1.0dev0"
    assert normalize_version("1.0-1dev") == "1.0post1dev0"
    assert normalize_version("1.0-post1.dev") == "1.0post1dev0"
    # Test 15: GHI-439 leading zeros in pre, post and dev numbers
    assert normalize_version("1.0a01.post001.dev02") == "1.0a1post1dev2"


def test_normalize_pkg_name_and_version() -> None:
    assert (
        normalize_pkg_name_and_version("pip_licenses:5.5.0")
        == "pip-licenses:5.5.0"
    )
    # Test case 0: Standard package name without version
    assert normalize_pkg_name_and_version("pip_licenses") == "pip-licenses"

    # Test case 1: Standard package name with version
    assert (
        normalize_pkg_name_and_version("requests:2.25.1")
        == normalize_pkg_name("requests") + ":2.25.1"
    )

    # Test case 2: Package name without version
    assert (
        normalize_pkg_name_and_version("flask")
        == normalize_pkg_name("flask") + ""
    )

    # Test case 3: Package name with leading/trailing spaces
    assert (
        normalize_pkg_name_and_version("  numpy : 1.19.5  ")
        == normalize_pkg_name("numpy") + ":1.19.5"
    )

    # Test case 4: Package name with special characters
    assert (
        normalize_pkg_name_and_version("Pillow:8.0.1")
        == normalize_pkg_name("Pillow") + ":8.0.1"
    )

    # Test case 5: Package name with no version and special characters
    assert (
        normalize_pkg_name_and_version("  SciPy  ")
        == normalize_pkg_name("SciPy") + ""
    )

    # Test case 6: Package name with multiple colons
    # (e.g., only the first : should be considered)
    assert (
        normalize_pkg_name_and_version("matplotlib:3.3.0:extra")
        == normalize_pkg_name("matplotlib") + ":"
    )

    # Test case 7: Package name with version in a different format
    assert (
        normalize_pkg_name_and_version("setuptools:56.0.0")
        == normalize_pkg_name("setuptools") + ":56.0.0"
    )

    # Test case 8: Empty input
    assert normalize_pkg_name_and_version("") == ""

    # Test case 9: GHI-423 'foo:1.0-rc1' is canonically a match of 'foo'+'1.0rc1'
    assert normalize_pkg_name_and_version("foo:1.0-rc1") == "foo:1.0rc1"


def test_extract_homepage_home_page_set() -> None:
    metadata = MagicMock()
    metadata.get.return_value = "Foobar"

    assert "Foobar" == extract_homepage(metadata=metadata)

    metadata.get.assert_called_once_with("home-page", None)


def test_extract_homepage_project_url_fallback() -> None:
    metadata = MagicMock()
    metadata.get.return_value = None

    # `Homepage` is prioritized higher than `Source`
    metadata.get_all.return_value = [
        "Source, source",
        "Homepage, homepage",
    ]

    assert "homepage" == extract_homepage(metadata=metadata)

    metadata.get_all.assert_called_once_with("Project-URL", [])


def test_extract_homepage_project_url_fallback_multiple_parts() -> None:
    metadata = MagicMock()
    metadata.get.return_value = None

    # `Homepage` is prioritized higher than `Source`
    metadata.get_all.return_value = [
        "Source, source",
        "Homepage, homepage, foo, bar",
    ]

    assert "homepage, foo, bar" == extract_homepage(metadata=metadata)

    metadata.get_all.assert_called_once_with("Project-URL", [])


def test_extract_homepage_empty() -> None:
    metadata = MagicMock()

    metadata.get.return_value = None
    metadata.get_all.return_value = []

    assert None is extract_homepage(metadata=metadata)

    metadata.get.assert_called_once_with("home-page", None)
    metadata.get_all.assert_called_once_with("Project-URL", [])


def test_extract_homepage_project_uprl_fallback_capitalisation() -> None:
    metadata = MagicMock()
    metadata.get.return_value = None

    # `homepage` is still prioritized higher than `Source` (capitalisation)
    metadata.get_all.return_value = [
        "Source, source",
        "homepage, homepage",
    ]

    assert "homepage" == extract_homepage(metadata=metadata)

    metadata.get_all.assert_called_once_with("Project-URL", [])


def test_extract_authors_and_maintainers_from_multiple_emails() -> None:
    metadata = email.message_from_string(
        "Author-email: Alice <alice@example.com>, bob@example.com\n"
        'Maintainer-email: "Doe, Jane" <jane@example.com>, Dan <dan@x.org>\n'
    )

    assert ["Alice", "bob@example.com"] == extract_authors(metadata)
    assert ["Dan", "Doe, Jane"] == extract_maintainers(metadata)

    # values the address parser cannot read are kept as before
    unreadable = email.message_from_string(
        "Author-email: Name Only\n"
        "Author-email: Carol Ray <carol@example.com>,\n"
        "Maintainer-email: Eve <eve@x.org> Finn <finn@x.org>\n"
    )

    assert ["Carol Ray", "Name Only"] == extract_authors(unreadable)
    assert ["Eve"] == extract_maintainers(unreadable)

    # older Pythons without the strict address parser read these as two
    # entries; one entry per comma keeps every Python on the legacy result
    missing_comma = email.message_from_string(
        "Author-email: alice@example.com <bob@example.com>\n"
        "Maintainer-email: Eve <eve@x.org> Finn <finn@x.org>\n"
    )

    assert ["alice@example.com"] == extract_authors(missing_comma)
    assert ["Eve"] == extract_maintainers(missing_comma)


def test_extract_authors_and_maintainers_when_parser_raises() -> None:
    # comments nested this deep raise RecursionError in getaddresses on
    # every supported Python; the legacy result is kept instead
    nested = "(" * 1000 + ")" * 1000
    metadata = email.message_from_string(
        f"Author-email: Ann <ann@example.com>, {nested}bob@example.com\n"
        f"Maintainer-email: Dan <dan@x.org>, {nested}eve@x.org\n"
    )

    assert ["Ann"] == extract_authors(metadata)
    assert ["Dan"] == extract_maintainers(metadata)


def test_extract_authors_and_maintainers_with_bare_addresses() -> None:
    metadata = email.message_from_string(
        "Author-email: alice@example.com, Bob <bob@example.com>\n"
        "Maintainer-email: carol@example.com, dan@example.com\n"
    )

    assert ["Bob", "alice@example.com"] == extract_authors(metadata)
    assert ["carol@example.com", "dan@example.com"] == extract_maintainers(
        metadata
    )


def test_extract_authors_and_maintainers_sorted_without_duplicates() -> None:
    metadata = email.message_from_string(
        "Author: Zed\n"
        "Author-email: Zed <zed@x.org>, Amy <amy@x.org>, amy@x.org\n"
        "Author-email: Amy <amy@x.org>\n"
        "Maintainer: Zed\n"
        "Maintainer-email: Zed <a@x.org>, Amy <a@x.org>\n"
        "Maintainer-email: Zed <zed@x.org>\n"
    )

    assert ["Amy", "Zed", "amy@x.org"] == extract_authors(metadata)
    assert ["Amy", "Zed"] == extract_maintainers(metadata)


def test_pyproject_toml_args_parsed_correctly() -> None:
    # we test that parameters of different types are deserialized correctly
    pyptoject_conf = {
        "tool": {
            __pkgname__: {
                # choices_from_enum
                "from": "classifier",
                # bool
                "summary": True,
                # list[str]
                "ignore-packages": ["package1", "package2"],
                # str
                "fail-on": "LIC1;LIC2",
            }
        }
    }

    toml_str = tomli_w.dumps(pyptoject_conf)

    # Create a temporary file and write the TOML string to it
    with tempfile.NamedTemporaryFile(
        suffix=".toml", delete=False
    ) as temp_file:
        temp_file.write(toml_str.encode("utf-8"))

    parser = create_parser(temp_file.name)
    args = parser.parse_args([])

    tool_conf = pyptoject_conf["tool"][__pkgname__]

    # assert values are correctly parsed from toml
    assert args.from_ == FromArg.CLASSIFIER
    assert args.summary == tool_conf["summary"]
    assert isinstance(args.ignore_packages, set)  # should be a set
    # but toml can't encode sets so re-cast to list and sort before compare
    assert sorted(args.ignore_packages) == tool_conf["ignore-packages"]
    assert args.fail_on_str == tool_conf["fail-on"]

    # assert args are rewritable using cli
    args = parser.parse_args(["--from=meta"])

    assert args.from_ != FromArg.CLASSIFIER
    assert args.from_ == FromArg.META

    # all other are parsed from toml
    assert args.summary == tool_conf["summary"]
    assert isinstance(args.ignore_packages, set)  # should be a set
    # but toml can't encode sets so re-cast to list before compare
    assert sorted(args.ignore_packages) == tool_conf["ignore-packages"]
    assert args.fail_on_str == tool_conf["fail-on"]

    os.unlink(temp_file.name)


def test_case_insensitive_partial_match_set_diff() -> None:
    set_a = {"Python", "Java", "C++"}
    set_b = {"Ruby", "JavaScript"}
    result = case_insensitive_partial_match_set_diff(set_a, set_b)
    assert result == set_a, (
        "When no overlap, the result should be the same as set_a."
    )

    set_a = {"Hello", "World"}
    set_b = {"hello", "world"}
    result = case_insensitive_partial_match_set_diff(set_a, set_b)
    assert result == set(), (
        "When all items overlap, the result should be an empty set."
    )

    set_a = {"HelloWorld", "Python", "JavaScript"}
    set_b = {"hello", "script"}
    result = case_insensitive_partial_match_set_diff(set_a, set_b)
    assert result == {"Python"}, (
        "Only 'Python' should remain as it has no overlap with set_b."
    )

    set_a = {"HELLO", "world"}
    set_b = {"hello"}
    result = case_insensitive_partial_match_set_diff(set_a, set_b)
    assert result == {"world"}, (
        "The function should handle case-insensitive matches correctly."
    )

    set_a = set()
    set_b = set()
    result = case_insensitive_partial_match_set_diff(set_a, set_b)
    assert result == set(), (
        "When both sets are empty, the result should also be empty."
    )

    set_a = {"Python", "Java"}
    set_b = set()
    result = case_insensitive_partial_match_set_diff(set_a, set_b)
    assert result == set_a, (
        "If set_b is empty, result should be the same as set_a."
    )

    set_a = set()
    set_b = {"Ruby"}
    result = case_insensitive_partial_match_set_diff(set_a, set_b)
    assert result == set(), (
        "If set_a is empty, result should be empty regardless of set_b."
    )

    set_a = {"BSD License", "MIT License"}
    set_b = {"BSD"}
    result = case_insensitive_partial_match_set_diff(set_a, set_b)
    assert result == {"MIT License"}, (
        "The function should match partials (exclusively)."
    )

    set_a = {"BSD", "BSD License"}
    set_b = {"BSD"}
    result = case_insensitive_partial_match_set_diff(set_a, set_b)
    assert result == set(), "The function should match partials (inclusively)."

    set_a = {"Apache-2.0 OR BSD-3-Clause"}
    set_b = {"BSD", "Apache"}
    result = case_insensitive_partial_match_set_diff(set_a, set_b)
    assert result == set(), "Multiple matches shouldn't crash."

    set_a = {"Duplicate", "duplicate", "Unique"}
    set_b = {"unique"}
    result_list: list = sorted(
        case_insensitive_partial_match_set_diff(set_a, set_b)
    )
    expected_order = sorted({"Duplicate", "duplicate"})
    assert result_list == expected_order, (
        "The function should still preserve case of set_a (order-insensitive)."
    )

    set_a = {"Test", "Example"}
    set_b = {"Sample", "Test"}
    result = case_insensitive_partial_match_set_diff(set_a, set_b)
    assert result == {"Example"}, (
        "If only part of set_b matches set_a non-matches should have no impact."
    )

    set_a = {"A", "B", "C"}
    set_b = {"D", "E"}
    result_list = sorted(case_insensitive_partial_match_set_diff(set_a, set_b))
    expected_order = sorted({"A", "B", "C"})
    assert result_list == expected_order, (
        "Non-overlapping sets should preserve all of set_a (order-insensitive)."
    )
