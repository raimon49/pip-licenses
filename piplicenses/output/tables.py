# vim:fenc=utf-8 ff=unix ft=python ts=4 sw=4 sts=4 si et

# pip-licenses.output.tables
#
# MIT License
#
# Copyright (c) 2018-2025 raimon
# Copyright (c) 2025-2027 Mr. Walls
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


"""
pip-licenses.output.tables

To be documented.
"""

from collections import Counter
from collections.abc import (
    Callable,
    Iterator,
    Sequence,
)
from typing import Union

from ..cli import (
    Configuration,
)
from ..cli.pseudo_choices import (
    FormatArg,
)
from ..core import (
    get_packages,
    select_license_by_source,
)
from ..sorting import (
    SetLike,
)
from . import (
    DEFAULT_OUTPUT_FIELDS,
    DYNAMIC_FIELD_NAMES,
    FIELDS_TO_METADATA_KEYS,
    LEGACY_TOKEN,
    LICENSE_UNKNOWN,
    SUMMARY_FIELD_NAMES,
    __pkgname__,  # noqa: F401 -- Re-export as part of data API
    __version__,  # Re-export as part of data API
    cast,
)
from ._csv import CSVPrettyTable  # the class
from ._html_helpers import (
    # generate_html_id,
    # wrap_tag,
    # wrap_pre,
    wrap_ul,
)
from ._json import JsonPrettyTable  # the class
from ._license_finder_json import JsonLicenseFinderTable  # the class
from ._plain_vertical import PlainVerticalTable  # the class
from ._prettytable_bridge import (
    HRuleStyle,
    PrettyTable,
)


def factory_styled_table_with_args(
    args: Configuration,
    output_fields: Union[SetLike, Sequence[str]] = DEFAULT_OUTPUT_FIELDS,
) -> PrettyTable:
    table = PrettyTable()
    table.field_names = output_fields  # type: ignore[assignment]
    table.align = "l"  # type: ignore[assignment]
    table.border = args.format_ in (
        FormatArg.MARKDOWN,
        FormatArg.RST,
        FormatArg.CONFLUENCE,
        FormatArg.JSON,
    )
    table.header = True
    if hasattr(table, "break_on_hyphens") and table.border:
        table.break_on_hyphens = (
            False  # changed in v6.0+ -- to support PrettyTable 3.12-3.16
        )

    if args.format_ == FormatArg.MARKDOWN:
        table.junction_char = "|"
        table.hrules = HRuleStyle.HEADER
    elif args.format_ == FormatArg.RST:
        table.junction_char = "+"
        table.hrules = HRuleStyle.ALL
    elif args.format_ == FormatArg.CONFLUENCE:
        table.junction_char = "|"
        table.hrules = HRuleStyle.NONE
    elif args.format_ == FormatArg.JSON:
        table = JsonPrettyTable(table.field_names)
    elif args.format_ == FormatArg.JSON_LICENSE_FINDER:
        table = JsonLicenseFinderTable(table.field_names)
    elif args.format_ == FormatArg.CSV:
        table = CSVPrettyTable(table.field_names)
    elif args.format_ == FormatArg.PLAIN_VERTICAL:
        table = PlainVerticalTable(table.field_names)

    return table


def _handle_multiple_value_field(
    key: str, value: Iterator[str]
) -> Union[str, list[str]]:
    """Normalize a metadata field that may contain one or many values.

    This helper converts an iterator of field values into the most convenient
    representation based on the field name:

    - If the field name ends with `"s"` (case-insensitive), the values are
      treated as plural and returned as a list.
    - Otherwise, the first value is returned as a single string.
    - If a plural field has no values, `["UNKNOWN"]` is returned.
    - If a singular field has no values, `LICENSE_UNKNOWN` is returned.

    Args:
        key: The field name used to decide whether the field should be treated
            as singular or plural.
        value: An iterator of string values for the field.

    Returns:
        Either:
        - a list of strings for plural fields, or
        - a single string for singular fields.

    Examples:
        A plural field returns all values as a list:

        >>> _handle_multiple_value_field("authors", iter(["Alice", "Bob"]))
        ['Alice', 'Bob']

        A singular field returns the first value:

        >>> _handle_multiple_value_field("license", iter(["MIT", "BSD"]))
        'MIT'

        An empty plural field falls back to `["UNKNOWN"]`:

        >>> _handle_multiple_value_field("authors", iter([]))
        ['UNKNOWN']

        An empty singular field falls back to `LICENSE_UNKNOWN`:

        >>> _handle_multiple_value_field("license", iter([]))
        'UNKNOWN'
    """
    if key.lower().endswith("s"):
        if isinstance(value, (str, bytes)):
            return [value or LICENSE_UNKNOWN]
        else:
            return sorted(value) or [LICENSE_UNKNOWN]
    return cast(
        str,
        next(iter(value), LICENSE_UNKNOWN)
        if not isinstance(value, str)
        else value or LICENSE_UNKNOWN,
    )


# The package information mapping yielded by piplicenses.core.get_packages
# See [GHI-360](https://github.com/poetry-in-the-code/pip-licenses/issues/360)
_PackageInfo = dict[
    str, Union[str, list[str], dict[str, Union[str, list[str], None]]]
]


def _format_license_field(
    args: Configuration,
    pkg: _PackageInfo,
) -> Union[
    SetLike, str, None
]:  # See [GHI-360](https://github.com/poetry-in-the-code/pip-licenses/issues/360)
    """Format the "License" field from the sources selected by `--from`.

    The selected license names are sorted and joined with `"; "`.
    """
    if not args or not pkg:
        # See [CWE-1287](https://cwe.mitre.org/data/definitions/1287.html)
        # raise the alarm the caller has a BUG
        raise ValueError("[CWE-1287] args and pkg may not be Falsey.")
    license_set = select_license_by_source(
        args.from_,
        cast(list[str], pkg["license_classifier"]),
        cast(str, pkg["license_metadata"]),
        cast(str, pkg["license_expression"]),
    )
    _sorted_license_set = sorted(license_set) if license_set else []
    # A list, not a set, to keep the sorted order (GHI #104)
    _normalized_license_list = [
        normal_item
        for normal_item in _sorted_license_set
        if normal_item is not None
    ]
    _multi_license_delimiter = (
        f"{LEGACY_TOKEN} "  # token delimited with extra space
    )
    return _multi_license_delimiter.join(_normalized_license_list)


def _format_license_classifier_field(pkg: _PackageInfo) -> str:
    """Format the "License-Classifier" field (sorted, `"; "` delimited)."""
    return "; ".join(sorted(pkg["license_classifier"])) or LICENSE_UNKNOWN


def _format_license_expression_field(pkg: _PackageInfo) -> str:
    """Format the "License-Expression" field."""
    return cast(str, pkg["license_expression"]) or LICENSE_UNKNOWN


def _format_license_metadata_field(pkg: _PackageInfo) -> str:
    """Format the "License-Metadata" field."""
    return cast(str, pkg["license_metadata"]) or LICENSE_UNKNOWN


# Formatters for the "License-*" fields that show a single license source.
# New license sources can be supported by adding an entry here.
_LICENSE_SOURCE_FIELD_FORMATTERS: dict[str, Callable[[_PackageInfo], str]] = {
    "License-Classifier": _format_license_classifier_field,
    "License-Expression": _format_license_expression_field,
    "License-Metadata": _format_license_metadata_field,
}


def _is_package_attribute_field(field: str, pkg: _PackageInfo) -> bool:
    """Tell if `field` can be read from `pkg` by its lowercase name."""
    return (field.lower() in pkg) or (hasattr(pkg, field.lower()))


def _format_package_attribute_field(field: str, pkg: _PackageInfo) -> str:
    """Format a field read directly from `pkg` by its lowercase name."""
    return cast(str, pkg[field.lower()])


def _is_legacy_license_scalar_field(field: str) -> bool:
    """Tell if `field` is a singular v6.0 license field (legacy scalar).

    The singular v6.0 compatibility output uses the legacy scalar.
    WILL RETURN False unconditionally in v6.1+
    """
    return (field in ("LicenseFile", "LicenseText")) and (
        "6.0." in __version__
    )


def _format_legacy_license_scalar_field(field: str, pkg: _PackageInfo) -> str:
    """Format a singular v6.0 license field from its legacy scalar.

    A package without a license file has no legacy scalar in `pkg`
    (unknown values are dropped before output), so a missing or empty
    value falls back to `LICENSE_UNKNOWN` instead of raising KeyError.

    WILL be REMOVED in v6.1+
    """
    return cast(
        str,
        pkg.get(FIELDS_TO_METADATA_KEYS[field], LICENSE_UNKNOWN)
        or LICENSE_UNKNOWN,
    )


def _format_dynamic_field_value(
    args: Configuration,
    field: str,  # See [GHI-360](https://github.com/poetry-in-the-code/pip-licenses/issues/360)
    value: Union[str, list[str], dict[str, Union[str, list[str], None]]],
) -> Union[str, list[str]]:
    """Format the non-empty value of a dynamic (v6) field for the format.

    HTML gets a `<ul>` list, JSON and plain-vertical get a list, and the
    other formats get a `", "` delimited string (or the legacy string as is).
    """
    _value_as_list = cast(
        list[str],
        _handle_multiple_value_field(
            key=field,
            value=cast(Iterator[str], [*value]),
        ),
    )
    if args.format_ is FormatArg.HTML:
        return wrap_ul(_value_as_list)
    if args.format_ in (
        FormatArg.JSON,
        FormatArg.PLAIN_VERTICAL,
    ):  # Prototype
        return _value_as_list
    if not isinstance(value, str):
        return ", ".join(_value_as_list)
    return cast(str, value)


def _format_mapped_metadata_field(
    args: Configuration, field: str, pkg: _PackageInfo
) -> Union[str, list[str]]:
    """Format a field through FIELDS_TO_METADATA_KEYS.

    Fields that are not mapped, missing from `pkg` or empty become
    `LICENSE_UNKNOWN`.
    """
    if not args or not field:
        # See [CWE-1287](https://cwe.mitre.org/data/definitions/1287.html)
        # raise the alarm the caller has a BUG
        raise ValueError("[CWE-1287] field and args may not be Falsey.")
    if (field not in FIELDS_TO_METADATA_KEYS) or (
        FIELDS_TO_METADATA_KEYS[field] not in pkg
    ):  # Unknown value (e.g. custom/future fields)
        return LICENSE_UNKNOWN
    value = pkg[FIELDS_TO_METADATA_KEYS[field]]
    if not value:  # invalid value (e.g. None)
        return LICENSE_UNKNOWN
    if field in DYNAMIC_FIELD_NAMES:
        return _format_dynamic_field_value(args, field, value)
    return cast(str, value)


def _format_field(
    args: Configuration, field: str, pkg: _PackageInfo
) -> Union[
    SetLike, str, None
]:  # See [GHI-360](https://github.com/poetry-in-the-code/pip-licenses/issues/360)
    """Format the value of one output `field` for one package `pkg`."""
    if field == "License":
        return _format_license_field(args, pkg)
    if field in _LICENSE_SOURCE_FIELD_FORMATTERS:
        return _LICENSE_SOURCE_FIELD_FORMATTERS[field](pkg)
    if _is_package_attribute_field(field, pkg):
        return _format_package_attribute_field(field, pkg)
    if _is_legacy_license_scalar_field(field):
        return _format_legacy_license_scalar_field(field, pkg)
    return _format_mapped_metadata_field(args, field, pkg)


# TODO: change to accept set-like (instead of "; " delim string)
def create_licenses_table(
    args: Configuration,
    output_fields: Union[set[str], Sequence[str]] = DEFAULT_OUTPUT_FIELDS,
) -> PrettyTable:
    table = factory_styled_table_with_args(args, output_fields)

    for pkg in get_packages(args):
        row: list[Union[SetLike, str, None]] = [
            _format_field(args, field, pkg) for field in output_fields
        ]
        table.add_row(row)

    return table


def create_summary_table(args: Configuration) -> PrettyTable:
    counts = Counter(
        "; ".join(
            sorted(
                select_license_by_source(
                    args.from_,
                    cast(list[str], pkg["license_classifier"]),
                    cast(str, pkg["license_metadata"]),
                    cast(str, pkg["license_expression"]),
                )
            )
        )
        for pkg in get_packages(args)
    )

    # SUMMARY_FIELD_NAMES is an unordered set, so the column order is chosen
    # here and each row is built by field name: the header and the values
    # then agree whatever order the set iterates in.
    fields = sorted(SUMMARY_FIELD_NAMES)
    table = factory_styled_table_with_args(args, fields)
    for license, count in counts.items():
        if not license or not isinstance(count, int):  # pragma: no cover
            continue  # don't report falsey stuff (e.g., None, "", '', etc.) in summary
        values: dict[str, Union[int, str]] = {
            "Count": count,
            "License": license,
        }
        table.add_row([values[field] for field in fields])
    return table


__all__ = [
    """create_licenses_table""",
    """create_summary_table""",
    """factory_styled_table_with_args""",
]
