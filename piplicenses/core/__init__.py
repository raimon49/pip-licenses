# vim:fenc=utf-8 ff=unix ft=python ts=4 sw=4 sts=4 si et

# pip-licenses.core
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
pip-licenses.core

The core of the pip-licenses module.

To be documented.
"""

import sys
from collections.abc import (
    Callable,
    Iterable,
    Iterator,
)  # See https://github.com/poetry-in-the-code/pip-licenses/issues/360

# for typing
from email.message import Message
from email.utils import getaddresses
from importlib import metadata as importlib_metadata
from importlib.metadata import (
    Distribution,
    PackagePath,
)
from typing import (
    # See https://github.com/poetry-in-the-code/pip-licenses/issues/360
    Any,
    Union,
    # NullableStr = Union[str, None]
    # strs = Union[str, list[str]]
    cast,
)

from .. import (
    FALLBACK_URL_KEY,
    FILE_MISSING,
    KNOWN_URL_SUB_KEYS,
    LEGACY_AUTHORS_BY_FILE_PATTERN,
    LEGACY_LICENSE_BY_FILE_PATTERN,
    LEGACY_NOTICE_BY_FILE_PATTERN,
    LEGACY_TOKEN,
    LICENSE_BY_OTHER_FILE_PATTERN,
    LICENSE_UNKNOWN,
    PEP735_URL_KEY,
    TYPE_CHECKING,  # noqa: F401 -- Re-export as part of our internal typing API
    Path,  # from pathlib import Path
    __pkgname__,
    __version__,  # noqa: F401 -- Re-export as part of data API
    deduplicate_and_normalize,
    normalize_pkg_name,
    normalize_pkg_name_and_version,
    normalize_version,
    re,  # import re
)
from ..cli import (
    Configuration,
    FromArg,
    # TODO: should import getRegexForExtraFiles (from ..cli._search_config)
)
from ..sorting import (
    SetLike,
    case_insensitive_partial_match_set_diff,
    case_insensitive_partial_match_set_intersect,
    case_insensitive_set_diff,
    case_insensitive_set_intersect,
)
from ._cwe_1287_guard import validate_cwe_1287_args
from ._license_expressions import parse_spdx_expression

# See https://github.com/poetry-in-the-code/pip-licenses/issues/360
NullableStrList = Union[list[Union[str, None]], None]

SYSTEM_PACKAGES: list[str] = [
    __pkgname__,
    "pip",
    "prettytable",
    "wcwidth",
    # "setuptools",  # REMOVED in v6.0.0rc24
    # "wheel",  # REMOVED in v6.0.0rc24
]
"""Dependencies that are pulled in by `pip-licenses`.

These packages are treated as built-in 'system' packages.
"""
if sys.version_info < (3, 11):
    SYSTEM_PACKAGES.append("tomli")


def extract_urls(metadata: Message) -> dict[str, Union[str, list[str], None]]:
    """Extract normalized project URLs from message metadata.

    This scans all `Project-URL` entries in the given metadata object and
    builds a dictionary keyed by the lowercased, stripped, label value of
    the pair (e.g., 'source' for 'Source, https://github.com/user/repo.git').

    Each `Project-URL` entry is expected to contain exactly one comma
    separating the label and URL, for example::

        Project-URL: Homepage, https://github.com/poetry-in-the-code/pip-licenses

    Duplicate labels are merged into a list on the second occurrence of a key.
    The first value remains a string until a duplicate is encountered.
    Empty URL values are normalized to `None`. For canonical Specification:
    [Core Metadata 1.2 (PEP 753)](https://packaging.python.org/en/latest/specifications/core-metadata/#core-metadata-project-url).

    Args:
        metadata: A message-like object supporting `get_all("Project-URL", [])`
            and returning a sequence of comma-separated `"name, url"` strings.

    Returns:
        A mapping from normalized project urls (keyed by label) to:
        - a stripped URL string,
        - a list of URL strings if the same project url label appears multiple times,
        - or `None` if the URL portion is empty.

    Raises:
        ValueError: If a `Project-URL` entry does not contain a comma.

    Examples:
        Basic extraction:

        >>> class DummyMessage:
        ...     def __init__(self, values):
        ...         self._values = values
        ...     def get_all(self, key, default=None):
        ...         return self._values if key == "Project-URL" else default
        ...
        >>> metadata = DummyMessage([
        ...     "Homepage, https://github.com/poetry-in-the-code/pip-licenses",
        ...     "Bug Tracker, https://github.com/poetry-in-the-code/pip-licenses/issues",
        ... ])
        >>> extract_urls(metadata)
        {'homepage': 'https://github.com/poetry-in-the-code/pip-licenses', 'bug tracker': 'https://github.com/poetry-in-the-code/pip-licenses/issues'}

        Duplicate labels are collected into a list:

        >>> metadata = DummyMessage([
        ...     "Homepage, https://github.com/poetry-in-the-code/pip-licenses",
        ...     "Homepage, https://pypi.org/project/pip-licenses",
        ... ])
        >>> extract_urls(metadata)
        {'homepage': ['https://github.com/poetry-in-the-code/pip-licenses', 'https://pypi.org/project/pip-licenses']}

        Empty URLs become `None`:

        >>> metadata = DummyMessage([
        ...     "Source,   ",
        ... ])
        >>> extract_urls(metadata)
        {'source': None}
    """
    _urls: dict[str, Union[str, list[str], None]] = {}
    for entry in metadata.get_all(PEP735_URL_KEY, []):
        key, value = entry.split(",", 1)
        _norm_key: str = key.strip().lower()
        _norm_val = value.strip()
        if _norm_key in _urls:
            if not isinstance(_urls[_norm_key], list):
                # mypy (v1.19.1 for Python v3.9) is a bit lost by this point, (See Discussion in PR #346)
                # https://github.com/poetry-in-the-code/pip-licenses/pull/346#discussion_r3661511932
                _urls[_norm_key] = [
                    _urls[_norm_key],  # type: ignore[list-item]  # ty: ignore[unused-type-ignore-comment]
                ]
            if _norm_val not in set(
                cast(list[str], _urls[_norm_key]),
            ):  # deduplicate and merge by key
                _urls[_norm_key].append(_norm_val)  # type: ignore[union-attr]  # ty: ignore[unused-type-ignore-comment]
        else:
            _urls[_norm_key] = _norm_val or None
    return _urls


def extract_homepage(metadata: Message) -> Union[str, None]:
    """Extracts a homepage attribute from the package metadata.

    Retrieve home page from the PEP 753 `Project-URL` metadata.
    As a fallback, try the Core Metadata 1.0 home-page attribute.
    If all else fails, try other PEP 753 `Project-URL` labels.

    Args:
        metadata: The package metadata to extract the home page from.

    Returns:
        The home page if applicable, None otherwise.

    Raises:
        ValueError: Raised when called with incompatible package
                    metadata. May indicate a
                    CWE-20 in caller. Mitigates theoretical CWE-1287
                    by raising.
    """
    # Morally, this should be typed as a dict[str, str | list[str]] (but we'll handle None too)
    candidates: dict[str, Union[str, list[str], None]] = extract_urls(metadata)

    def _help_get_first_of_many(
        raw_input: Union[str, list[str], None],
    ) -> Union[str, None]:
        """Selects a up to a single string from the given input.

        Utility; Not part of the public API. Helps by handling the
        zero-one-infinity principle.

        Pseudo-logic:
          A. Unless the input is non-None, just return None.
          B. If input is a string, then just return the input string.
          C. Otherwise if input is a list and has at least one value,
             then return the first value as a string.
          D. Otherwise raise a ValueError (likely a regression)

        Args:
            raw_input: One or more strings. (optional)

        Returns:
            The first input string (if applicable), None otherwise.

        Raises:
            ValueError: Raised when called with incompatible package
                        metadata. May indicate a CWE-20 in caller.
                        Mitigates theoretical CWE-1287 by raising.
        """
        if raw_input is not None:
            if isinstance(raw_input, str):
                return raw_input
            elif raw_input[0]:
                return cast(
                    str, raw_input[0]
                )  # overkill explicit cast (for linters)
            else:  # pragma: no cover
                raise ValueError(
                    "BUG-242: If you encounter this error, please file a regression bug."
                    "You have found a regression bug caused by changes introduced by "
                    "[GHI #242](https://github.com/poetry-in-the-code/pip-licenses/issues/242)"
                ) from None
        return None

    # start with Core Metadata 1.2 (PEP 753)
    # https://packaging.python.org/en/latest/specifications/core-metadata/#core-metadata-project-url
    homepage = candidates.get(KNOWN_URL_SUB_KEYS[0])
    if homepage is not None:
        return _help_get_first_of_many(homepage)

    # fall back to deprecated Core Metadata 1.0
    # https://packaging.python.org/en/latest/specifications/core-metadata/#home-page
    homepage = metadata.get(FALLBACK_URL_KEY, None)
    if homepage is not None:
        return _help_get_first_of_many(homepage)

    _has_something_flag = False
    # if all else fails, try alternative Core Metadata 1.2 labels
    # https://packaging.python.org/en/latest/specifications/well-known-project-urls/#well-known-labels
    for priority_key in KNOWN_URL_SUB_KEYS[1:]:
        if priority_key in candidates:
            _has_something_flag = True
            _val = _help_get_first_of_many(candidates[priority_key])
            if _val:
                return _val
    if _has_something_flag:
        return LICENSE_UNKNOWN
    return None


def extract_license_from_classifiers(metadata: Message) -> list[str]:
    classifiers: list[str] = metadata.get_all("Classifier", [])
    license_classifiers: list[str] = sorted(
        find_license_from_classifier(classifiers)
    )
    # TODO: raise warning if metadata indicates version is 2.4+ -- see PEP 639
    return license_classifiers


def extract_license_files(metadata: Message) -> list[str]:
    _meta_files: list[str] = metadata.get_all("License-File", [])
    license_files: list[str] = sorted(_meta_files)
    return license_files


def _email_names(value: str) -> list[str]:
    # use the parsed names only when there is one entry per comma outside
    # quoted strings (as the strict parser of newer Pythons requires),
    # every entry has a real address and every name appears unchanged
    # in the value; otherwise keep the legacy result
    _legacy = [value.split(" <")[0]]
    try:
        _pairs = getaddresses([value])
    except (RecursionError, ValueError):
        # RecursionError comes from deeply nested comments, "((((...))))";
        # no input raises ValueError today, it is caught as a precaution
        return _legacy
    _entries = 1 + re.sub(r'"(?:\\.|[^"\\])*"', "", value).count(",")
    if len(_pairs) == _entries and all(
        "@" in _address and _name in value for _name, _address in _pairs
    ):
        return [_name or _address for _name, _address in _pairs]
    return _legacy


def extract_authors(metadata: Message) -> list[str]:
    _combined_authors = set()
    # start with Core Metadata 1.0 authors
    # see https://packaging.python.org/en/latest/specifications/core-metadata/#author
    _auths = metadata.get_all("Author", [])
    if len(_auths) >= 1:
        # the spec just expects a single string instance,
        # but better to handle count-agnostically
        for _auth in _auths:
            _combined_authors.add(_auth.strip())
    # continue with Core Metadata 1.0 and inspect RFC-822 style author-email entries
    # see https://packaging.python.org/en/latest/specifications/core-metadata/#author-email
    _emails = metadata.get_all("Author-Email", [])
    # Per RFC-822, this field may contain multiple comma-separated e-mail addresses:
    for _auth_entry in _emails:
        _combined_authors.update(_email_names(_auth_entry))
    # TODO: should normalize as per RFC-822
    return sorted(_combined_authors)


def extract_maintainers(metadata: Message) -> list[str]:
    _combined_maintainers = set()
    # start with Core Metadata 1.2 Maintainers
    # see https://packaging.python.org/en/latest/specifications/core-metadata/#maintainer
    _auths = metadata.get_all("Maintainer", [])
    if len(_auths) >= 1:
        # the spec just expects a single string instance,
        # but better to handle count-agnostically
        for _auth in _auths:
            _combined_maintainers.add(_auth.strip())
    # continue with Core Metadata 1.2 and inspect RFC-822 style maintainer-email entries
    # see https://packaging.python.org/en/latest/specifications/core-metadata/#maintainer-email
    _emails = metadata.get_all("Maintainer-Email", [])
    # Per RFC-822, this field may contain multiple comma-separated e-mail addresses:
    for _auth_entry in _emails:
        _combined_maintainers.update(_email_names(_auth_entry))
    # TODO: should normalize as per RFC-822
    return sorted(_combined_maintainers)


# placeholder for something like
# Value: TypeAlias = Union[str, list[str], dict[str, Union[str, list[str], None]], None]
# E.g., Value: TypeAlias = Union[strs, dict[str, Union[strs, None]], None]
# E.g., Value: TypeAlias = Optional[Union[strs, dict[str, Optional[strs]]]]
# See https://github.com/poetry-in-the-code/pip-licenses/issues/360


def case_and_type_insensitive_set_diff_helper(
    set_a: Union[set, list, tuple, frozenset],
    set_b: SetLike,
) -> set:
    """Return unmatched values; expand valid SPDX expressions to operands.

    For a valid SPDX expression, the returned unmatched item represents the
    missing license identifiers (joined with `; `) as one source value. This
    preserves the caller's existing at-least-one-match behavior for multiple
    separate license values while requiring every operand of an expression to
    be allowed. Unrecognized strings retain whole-string exact matching.
    """
    uncommon_items = set()
    set_b_lower = {item.lower() for item in set_b}
    for elem in set_a:
        identifiers = parse_spdx_expression(elem)
        if identifiers is not None:
            missing = sorted(
                {
                    identifier
                    for identifier in identifiers
                    if identifier.lower() not in set_b_lower
                },
                key=str.lower,
            )
            if missing:
                # add special result for expression
                uncommon_items.add("; ".join(missing))  # might need .trim()
        elif elem.lower() not in set_b_lower:
            uncommon_items.add(elem)
    return uncommon_items


METADATA_KEYS: dict[
    str,
    list[
        Callable[
            [Message],
            Union[
                str, list[str], dict[str, Union[str, list[str], None]], None
            ],
        ]
    ],
] = {
    "home-page": [extract_homepage],
    "author": [extract_authors],
    "maintainer": [extract_maintainers],
    "license_metadata": [lambda metadata: metadata.get("License")],
    "license_classifier": [extract_license_from_classifiers],  # added in v6.0
    "license_expression": [
        lambda metadata: metadata.get("License-expression")
    ],
    "license_files": [extract_license_files],  # added in v6.0
    "summary": [lambda metadata: metadata.get("Summary")],
    "urls": [extract_urls],  # added in v6.0
}


def _get_pkg_included_file(
    pkg: Distribution, file_names_rgx: str
) -> tuple[Union[str, None], str]:
    """
    Attempt to find the package's included file on disk and return the
    tuple (included_file_path, included_file_contents).

    Dev note: This helper is intended to only take values from
    `piplicenses.cli._search_config.getRegexForExtraFiles` going forward.

    [GHI-401] The file is decoded as utf-8 atm. See-also GHI #401
    """
    included_file = None
    included_text = LICENSE_UNKNOWN
    matched_rel_paths = _filter_pkg_included_paths(pkg, file_names_rgx)

    for rel_path in matched_rel_paths:
        ## was abs_path = Path(str(pkg.locate_file(rel_path)))
        abs_path = _contained_pkg_file(
            pkg,
            rel_path,
        )  # restricted as of v6.0.2
        if not abs_path or not abs_path.is_file():
            continue  # pragma: no cover
        included_file = str(abs_path)
        with open(
            abs_path, encoding="utf-8", errors="backslashreplace"
        ) as included_file_handle:
            included_text = included_file_handle.read()
        break
    return (included_file, included_text)


def _filter_string(item: str, encoding: str) -> str:
    """Remove characters that cannot be encoded with the specified encoding.

    Repeatedly attempts to encode the input and removes each segment identified
    by a `UnicodeEncodeError`. Characters outside those segments are preserved.

    Arguments:
        item (str): The string to filter.
        encoding (str): The encoding to test against.

    Returns:
        str: The input string with un-encodable segments filtered out.

    Raises:
        ValueError: If the input cannot be treated as a string (to filter).
        LookupError: If the specified encoding is unknown.
    """
    filtered = []
    result_ready: bool = False
    try:
        while not result_ready:
            try:
                item.encode(encoding=encoding)
            except UnicodeEncodeError as error:  # noqa: PERF203
                # Preserve original characters and valid multi-character units.
                filtered.append(item[: error.start])
                item = item[error.end :]
            else:
                filtered.append(item)
                result_ready = True
        return "".join(filtered)
    except AttributeError as _cause:  # pragma: no cover
        _context_details = f"{item} can not be safely filtered with {encoding}"
        if not isinstance(item, str):
            _context_details = f"{type(item)} can not be filtered as a string"
        raise ValueError(_context_details) from _cause


def _do_filter_iteration(
    sub_item: Union[str, list[str], dict[str, Union[str, list[str], None]]],
    encoding: str,
) -> Union[str, list[str], dict[str, Union[str, list[str], None]]]:
    if isinstance(sub_item, list):
        # it is unclear if this needs further testing or just does not work with partials
        # _f = partial(_filter_string, encoding=encoding)
        # return list(map(_f, sub_item))
        _filtered_sublist = [
            _filter_string(_next_item, encoding=encoding)
            for _next_item in sub_item
            if _next_item is not None and len(_next_item) > 0
        ]
        return _filtered_sublist
    elif isinstance(sub_item, dict):
        _filtered_subset: dict[str, Union[str, list[str], None]] = (
            sub_item.copy()
        )
        for k, v in sub_item.items():
            if v is not None:  # Prune None values
                _filtered_subset[k] = _do_filter_iteration(
                    v, encoding=encoding
                )  # type: ignore[assignment]
        return _filtered_subset
    else:
        return _filter_string(cast(str, sub_item), encoding=encoding)


def _get_pkg_info(
    *args: Any, **kwargs: Any
) -> dict[str, Union[str, list[str], dict[str, Union[str, list[str], None]]]]:
    pkg = None
    if len(args) > 0 and isinstance(args[0], Distribution):
        pkg = cast(Distribution, args[0])
        args = args[1:]
    else:
        pkg = kwargs.pop("pkg", None)
    if not isinstance(
        pkg, Distribution
    ):  # defensive code to support runtime typing
        raise TypeError("[CWE-573] pkg must be a Distribution") from None
    _config: Union[Configuration, None] = kwargs.get("config")
    # Morally this should include a "and isinstance(_config, Configuration)"
    _conf_is_truthy: bool = _config is not None
    _with_license_files: bool = kwargs.get(
        "with_license_files",
        _config.with_license_files  # type: ignore[union-attr]
        if _conf_is_truthy
        else kwargs.get(
            "with_license_file",
            _config.with_license_file if _conf_is_truthy else False,  # type: ignore[union-attr]
        ),  # type: ignore[union-attr]
    )
    _with_other_files: bool = kwargs.get(
        "with_other_files",
        _config.with_other_files if _conf_is_truthy else False,  # type: ignore[union-attr]
    )
    _filter_strings: bool = kwargs.get(
        "filter_strings",
        _config.filter_strings if _conf_is_truthy else False,  # type: ignore[union-attr]
    )

    pkg_name: str = pkg.metadata["name"]
    normal_pkg_name = normalize_pkg_name(pkg_name)
    normal_pkg_version = normalize_version(pkg.version)
    legacy_info = fallback_license_retrieval(pkg)
    pkg_info: dict[
        str, Union[str, list[str], dict[str, Union[str, list[str], None]]]
    ] = {
        "name": pkg_name,
        "version": normal_pkg_version,
        "namever": f"{normal_pkg_name} {normal_pkg_version}",
    }
    # filter the legacy info and union
    pkg_info |= {
        leg_key: leg_value
        for leg_key, leg_value in legacy_info.items()
        if (
            leg_value
            and (leg_value is not None)
            and (len(leg_value) > 0)
            and (leg_value is not LICENSE_UNKNOWN)
        )
    }

    metadata = pkg.metadata
    for field_name, field_selector_fns in METADATA_KEYS.items():
        value = None
        for field_selector_fn in field_selector_fns:
            # See https://github.com/poetry-in-the-code/pip-licenses/issues/360
            # Type hint of `Distribution.metadata` states `PackageMetadata`
            # but it's actually of type `email.message.Message`
            value = field_selector_fn(metadata)  # type: ignore[arg-type]
            if value:
                break
        pkg_info[field_name] = value  # type: ignore[assignment]

    if _with_license_files:  # conditional for < v6+
        pkg_texts: Union[list[Union[str, None]], None] = (
            _get_pkg_license_texts_from_disk(
                pkg,
                # See https://github.com/poetry-in-the-code/pip-licenses/issues/360
                # mypy demands this be a list[Union[str, None]] but
                # we are actually checking for NoneType elements at runtime
                # plus this is just a workaround to ensure no regressions,
                # and refactoring is just technical-debt
                filelist=cast(list[str], pkg_info["license_files"])  # type: ignore[arg-type]
                if pkg_info[
                    "license_files"
                ]  # intent here is to skip '[]' and missing KvPs
                else None,
            )
        )
        if (
            pkg_texts and None not in pkg_texts
        ):  # https://github.com/poetry-in-the-code/pip-licenses/pull/346#discussion_r3609573407
            pkg_info["license_texts"] = cast(list[str], pkg_texts)

    if _with_other_files:  # conditional for < v6+
        pkg_info["other_files"] = list(
            _filter_pkg_included_files(pkg, LICENSE_BY_OTHER_FILE_PATTERN),
        )
        pkg_other_texts: Union[list[Union[str, None]], None] = (
            _get_pkg_license_texts_from_disk(
                pkg,
                # See https://github.com/poetry-in-the-code/pip-licenses/issues/360
                # mypy demands this be a list[Union[str, None]] but
                # we are actually checking for NoneType elements at runtime
                # plus this is just a workaround to ensure no regressions,
                # and refactoring is just technical-debt
                filelist=cast(list[str], pkg_info["other_files"])  # type: ignore[arg-type]
                if pkg_info[
                    "other_files"
                ]  # intent here is to skip '[]' and missing KvPs
                else None,
            )
        )
        if pkg_other_texts is not None:
            pkg_info["other_texts"] = cast(list[str], pkg_other_texts)

    if _filter_strings:
        _filter_code_page: str = str(
            kwargs.get(
                "filter_code_page",
                _config.filter_code_page if _conf_is_truthy else "latin1",  # type: ignore[union-attr]
            )
        )
        for key, val in pkg_info.items():
            if val is not None:  # ignore top-level None values
                pkg_info[key] = _do_filter_iteration(
                    val,
                    encoding=_filter_code_page,
                )

    return pkg_info


def _get_python_sys_path(executable: str) -> list[str]:
    import json
    import os
    from subprocess import DEVNULL as _subprocess_DEVNULL  # nosec
    from subprocess import run as _subprocess_run  # nosec

    # env helper workaround (defense-in-depth):
    def _starts_with_prohibited(input: str) -> bool:
        """Not part of the public API."""
        if not input:  # pragma: no cover
            return False
        # otherwise
        _key: str = input.upper()
        return (
            bool(
                not _key.startswith("GITHUB_")
                and not _key.startswith("SSH")
                and not _key.startswith("AWS_")
                and not _key.startswith("AZURE_")
                and not _key.startswith("GOOGLE_")
                and not _key.startswith("GCP_")
                and not _key.startswith("GH_")
                and not _key.startswith("GITLAB_")
                and not _key.startswith("NPM_")
                # and not _key.startswith("PIP_")  # do we still want this?
                and not _key.startswith("POETRY_")
                and not _key.startswith("DOCKER_")
                and not _key.startswith("KUBECONFIG")
                and not _key.startswith("GIT_")
                and not _key.startswith("DATABASE_")
                and not _key.startswith("REDIS_")
                and not _key.startswith("POSTGRES_")
                and not _key.startswith("MYSQL_")
                and not _key.startswith("HTTP_PROXY")
                and not _key.startswith("HTTPS_PROXY")
                and not _key.startswith("ALL_PROXY")
                and not _key.startswith("NO_PROXY")
                and not _key.startswith("LD_")
                and not _key.startswith("DYLD_")
            )
            or False  # pragma: no cover
        )

    # Prevent Python environment settings in the caller from changing the
    # child interpreter's startup behavior.
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith("PYTHON")
        and _starts_with_prohibited(input=key)
        and key.upper() not in {"VIRTUAL_ENV", "VIRTUALENV_PROMPT"}
    }
    common_args: dict = {
        "shell": False,
        "stdin": _subprocess_DEVNULL,  # nosec
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "check": True,
        "timeout": 10,
        "env": {
            **env,
            "PYTHONPATH": "",
            "VIRTUAL_ENV": "",
            "VIRTUALENV_PROMPT": "",  # further mitigate against: CVE-2026-102937
        },
        "close_fds": True,
    }
    version_probe = (
        "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}')"
    )
    # rationale: ruff just forgets to follow the common_args
    version_output = _subprocess_run(  # nosec  # noqa: PLW1510
        [executable, "-E", "-c", version_probe],
        **common_args,
    )
    try:
        major, minor = map(int, version_output.stdout.strip().split("."))
    except (
        AttributeError,
        TypeError,
        ValueError,
    ) as _cause:  # pragma: no cover
        raise RuntimeError(
            "Unable to determine the target Python version"
        ) from _cause
    interpreter_args = [executable, "-E"]
    if (major, minor) >= (3, 11):
        interpreter_args.append("-P")
    script = "import json, sys; print(json.dumps(sys.path))"
    # rationale: ruff just forgets to follow the common_args
    output = _subprocess_run(  # nosec  # noqa: PLW1510
        [*interpreter_args, "-c", script],
        **common_args,
    )
    paths = json.loads(output.stdout)
    if not isinstance(paths, list) or not all(
        isinstance(path, str) for path in paths
    ):  # pragma: no cover
        raise ValueError("Python interpreter returned an invalid sys.path")
    return [path for path in paths if path]


def _filter_pkg_included_paths(
    pkg: Distribution, file_names_rgx: str
) -> set[PackagePath]:
    """
    Attempt to find the set of package's matching files included on-disk.
    """
    pkg_files = pkg.files or ()
    pattern: re.Pattern = re.compile(file_names_rgx)
    matched_rel_paths = {
        file for file in pkg_files if pattern.match(file.name)
    }
    return matched_rel_paths


def _pkg_trusted_root(
    pkg: Distribution,
    trusted_install_root: Union[Path, None] = None,
) -> Union[Path, None]:
    """Return the resolved root used for package-file containment checks.

    If `trusted_install_root` is provided, it is the root. Otherwise, infer
    the root as the parent of `pkg._path`, provided that path ends in
    `.dist-info` or `.egg-info` and exists. The inferred path relies on
    the private `Distribution._path` attribute; if it is unavailable or
    unusable, return `None` rather than guessing.

    This defines a containment boundary, not a distribution-ownership
    boundary. The metadata directory's parent may be shared with other
    distributions. Callers should pass an explicit, trusted root when that
    distinction matters.

    Not part of the public API.

    Returns:
        The resolved root directory, or `None` if no usable root can be
        established.

    E.g.,
        An explicit root takes precedence over distribution metadata:

        >>> from pathlib import Path
        >>> from tempfile import TemporaryDirectory
        >>> from types import SimpleNamespace
        >>> with TemporaryDirectory() as tmp:
        ...     root = Path(tmp)
        ...     _pkg_trusted_root(SimpleNamespace(), root) == root.resolve()
        True
        >>>

        A filesystem `.dist-info` path infers its parent as the root:

        >>> with TemporaryDirectory() as tmp:
        ...     root = Path(tmp)
        ...     info = root / "example-1.0.dist-info"
        ...     info.mkdir()
        ...     _pkg_trusted_root(SimpleNamespace(_path=info)) == root.resolve()
        True
        >>>

        A filesystem `.egg-info` path also infers its parent:

        >>> with TemporaryDirectory() as tmp:
        ...     root = Path(tmp)
        ...     info = root / "example.egg-info"
        ...     info.mkdir()
        ...     _pkg_trusted_root(SimpleNamespace(_path=info)) == root.resolve()
        True
        >>>

        Missing or unusable metadata paths fail closed:

        >>> _pkg_trusted_root(SimpleNamespace()) is None
        True
        >>> with TemporaryDirectory() as tmp:
        ...     missing = Path(tmp) / "missing.dist-info"
        ...     _pkg_trusted_root(SimpleNamespace(_path=missing)) is None
        True
        >>> with TemporaryDirectory() as tmp:
        ...     missing = Path(tmp) / "missing"
        ...     _pkg_trusted_root(SimpleNamespace(), missing) is None
        True
        >>>

        A non-metadata path uses the located candidate only when the base
        directory is on `sys.path` and passes the containment check:

        >>> import sys
        >>> with TemporaryDirectory() as tmp:
        ...     root = Path(tmp)
        ...     pkg = SimpleNamespace(
        ...         _path=root / "pip_licenses.py",
        ...         metadata={"name": "pip-licenses"},
        ...         locate_file=lambda _: root,
        ...     )
        ...     sys.path.insert(0, str(root))
        ...     try:
        ...         _pkg_trusted_root(pkg) == root.resolve()
        ...     finally:
        ...         sys.path.remove(str(root))
        True
        >>> with TemporaryDirectory() as tmp:
        ...     root = Path(tmp)
        ...     pkg = SimpleNamespace(
        ...         _path=root / "pip_licenses.py",
        ...         metadata={"name": "pip-licenses"},
        ...         locate_file=lambda _: root,
        ...     )
        ...     _pkg_trusted_root(pkg) is None
        True
        >>>

    """
    try:
        if trusted_install_root is not None:
            return Path(trusted_install_root).resolve(strict=True)
        # Private importlib.metadata attribute; fail closed if unavailable.
        metadata_path = getattr(pkg, "_path", None)
        if metadata_path is None:
            return None
        metadata_path = Path(str(metadata_path))
        if not metadata_path.name.endswith((".dist-info", ".egg-info")):
            _norm_pkg_package_dir_name = normalize_pkg_name(
                pkg.metadata["name"]
            )
            _candidate_sys_path = str(pkg.locate_file(""))
            _candidate_root = Path(
                pkg.locate_file(_norm_pkg_package_dir_name).resolve(
                    strict=True
                )
            )
            if _candidate_sys_path in sys.path and is_within(
                Path(_candidate_sys_path), _candidate_root, strict=True
            ):
                return _candidate_root
            return None  # fail closed
        # otherwise just select install root
        metadata_path = metadata_path.resolve(strict=True)
        return metadata_path.parent
    except (OSError, RuntimeError, ValueError):
        return None


def is_within(
    root: Path,
    candidate: Path,
    *,
    strict: bool = True,
) -> bool:
    """
    Return whether `candidate` resolves to `root` or a descendant of it.

    Both paths are resolved with `Path.resolve(strict=True)` before the
    containment check. Symlinks are followed, and containment is determined
    by path components rather than string prefixes. Both paths must exist.

    Not part of the public API.

    Args:
        root: The boundary directory, as a string or path-like object.
        candidate: The path to check, as a string or path-like object.
        strict: If True (the default), allow `candidate` to resolve exactly
            to `root`. If False, require `candidate` to resolve to a
            descendant of `root` other than `root` itself. This flag
            affects only the equality check; path resolution is always strict.

    Returns:
        True if the resolved candidate is within the resolved root under the
        rules above; otherwise False.

    Raises:
        TypeError: If `strict` is not a bool.
        FileNotFoundError: If either path does not exist.
        RuntimeError: If resolving a path encounters a symlink loop.

    E.g.,
        The root itself is allowed by default and excluded when
        `strict=False`. Descendants are allowed either way.

        >>> from pathlib import Path
        >>> import tempfile
        >>> with tempfile.TemporaryDirectory() as temp:
        ...     base = Path(temp) / "base"
        ...     base.mkdir()
        ...     child = base / "child"
        ...     child.mkdir()
        ...     file_inside = base / "file"
        ...     file_inside.touch()
        ...     sibling_prefix = Path(temp) / "base-old"
        ...     sibling_prefix.mkdir()
        ...     outside = Path(temp) / "outside"
        ...     outside.mkdir()
        ...     assert is_within(base, base) is True
        ...     assert is_within(base, base, strict=False) is False
        ...     assert is_within(base, child) is True
        ...     assert is_within(base, child, strict=False) is True
        ...     assert is_within(base, file_inside) is True
        ...     assert is_within(base, sibling_prefix) is False
        ...     assert is_within(base, outside) is False

        Symlinks are checked by their resolved targets. The symlink assertions
        are skipped if the platform or permissions do not allow creating them.

        >>> with tempfile.TemporaryDirectory() as temp:
        ...     temp = Path(temp)
        ...     base = temp / "base"
        ...     base.mkdir()
        ...     inside = base / "inside"
        ...     inside.mkdir()
        ...     outside = temp / "outside"
        ...     outside.mkdir()
        ...     link_out = base / "link-out"
        ...     link_in = outside / "link-in"
        ...     try:
        ...         link_out.symlink_to(outside, target_is_directory=True)
        ...         link_in.symlink_to(inside, target_is_directory=True)
        ...     except (OSError, NotImplementedError):
        ...         pass
        ...     else:
        ...         assert is_within(base, link_out) is False
        ...         assert is_within(base, link_in) is True

        Strict resolution requires the candidate to exist.

        >>> with tempfile.TemporaryDirectory() as temp:
        ...     base = Path(temp) / "base"
        ...     base.mkdir()
        ...     is_within(base, base / "missing")
        Traceback (most recent call last):
        ...
        FileNotFoundError: ...

        ``strict`` must be a bool.

        >>> with tempfile.TemporaryDirectory() as temp:
        ...     base = Path(temp)
        ...     is_within(base, base, strict=1)
        Traceback (most recent call last):
        ...
        TypeError: strict must be a bool
        >>>

    """
    if not isinstance(strict, bool):
        raise TypeError("strict must be a bool")

    root = Path(root).resolve(strict=True)
    candidate = Path(candidate).resolve(strict=True)

    try:
        candidate.relative_to(root)
        return bool(candidate != root) if not strict else True
    except ValueError:
        return False


def _contained_pkg_file(
    pkg: Distribution,
    rel_path: PackagePath,
    *,
    trusted_install_root: Union[Path, None] = None,
) -> Union[Path, None]:
    """Return a file's resolved path only if it stays inside the trusted root.

    The candidate is obtained with `pkg.locate_file(rel_path)` and resolved
    strictly, so it must exist and symlinks are followed before containment is
    checked. A candidate whose resolved path is outside the root, is the root
    itself, or is not a regular file returns `None`. Lookup and path
    resolution errors also fail closed.

    `rel_path` is assumed to come from the distribution's file inventory;
    this function checks containment, not whether the inventory is authentic.
    A malicious inventory could still name another file _inside_ the trusted
    root. The default root is inferred by `_pkg_trusted_root`; pass
    `trusted_install_root` to override it.

    Not part of the public API.

    Returns:
        The resolved candidate path if it is a regular file contained by the
        root; otherwise `None`.

    E.g.,
        Set up a small fake distribution whose paths are rooted in a temporary
        directory:

        A regular file inside the root is returned:

        >>> from pathlib import Path
        >>> from tempfile import TemporaryDirectory
        >>> from types import SimpleNamespace
        >>> class _DemoDistribution:
        ...     def __init__(self, metadata_path, paths):
        ...         self._path = metadata_path
        ...         self.paths = paths
        ...     def locate_file(self, rel_path):
        ...         return self.paths[str(rel_path)]
        >>>
        >>> with TemporaryDirectory() as tmp:
        ...     base = Path(tmp)
        ...     root = base / "site-packages"
        ...     root.mkdir()
        ...     info = root / "example-1.0.dist-info"
        ...     info.mkdir()
        ...     license_file = root / "example" / "LICENSE"
        ...     license_file.parent.mkdir()
        ...     _ = license_file.write_text("license", encoding="utf-8")
        ...     pkg = _DemoDistribution(info, {"LICENSE": license_file})
        ...     _contained_pkg_file(pkg, "LICENSE") == license_file.resolve()
        True
        >>>

        A path outside the inferred root is rejected:

        >>> with TemporaryDirectory() as tmp:
        ...     base = Path(tmp)
        ...     root = base / "site-packages"
        ...     root.mkdir()
        ...     info = root / "example.dist-info"
        ...     info.mkdir()
        ...     outside = base / "outside.txt"
        ...     _ = outside.write_text("not included", encoding="utf-8")
        ...     pkg = _DemoDistribution(info, {"outside": outside})
        ...     _contained_pkg_file(pkg, "outside")
        >>>

        A missing file, a directory, and the root itself are not returned:

        >>> with TemporaryDirectory() as tmp:
        ...     root = Path(tmp)
        ...     info = root / "example.dist-info"
        ...     info.mkdir()
        ...     folder = root / "folder"
        ...     folder.mkdir()
        ...     pkg = _DemoDistribution(
        ...         info,
        ...         {"missing": root / "missing", "folder": folder, "root": root},
        ...     )
        ...     (
        ...         _contained_pkg_file(pkg, "missing"),
        ...         _contained_pkg_file(pkg, "folder"),
        ...         _contained_pkg_file(pkg, "root"),
        ...     )
        (None, None, None)
        >>>

        If no root can be established, lookup is skipped and ``None`` is
        returned:

        >>> _contained_pkg_file(SimpleNamespace(), "LICENSE")
        >>>

    """
    root = _pkg_trusted_root(pkg, trusted_install_root)
    if root is None:
        return None
    try:
        # Resolve the located file so symlinks are included in the check.
        candidate = Path(str(pkg.locate_file(rel_path))).resolve(strict=True)
        candidate.relative_to(root)
        if candidate == root or not candidate.is_file():
            return None
        return candidate
    except (OSError, RuntimeError, ValueError):
        return None


def _filter_pkg_included_files(
    pkg: Distribution, file_names_rgx: str
) -> set[str]:
    """
    Attempt to find the set of package's matching files included on-disk.

    Matching pathstrings are returned as relative paths to the package on-disk.

    Not part of the public API.
    """
    matched_rel_paths = _filter_pkg_included_paths(pkg, file_names_rgx)
    included_files_set: set[str] = set()
    for rel_path in matched_rel_paths:
        abs_path = _contained_pkg_file(pkg, rel_path)
        if not abs_path or not abs_path.is_file():
            continue  # pragma: no cover
        included_file = str(rel_path)
        included_files_set.add(included_file)

    return included_files_set


def _get_pkg_license_texts_from_disk(
    pkg: Distribution, filelist: Union[list[Union[str, None]], None] = None
) -> Union[list[Union[str, None]], None]:
    """Read license-file contents listed for a package.

    Each truthy entry in `filelist` is passed to
    :func:`_get_pkg_included_file` with `pkg`. The returned text is included
    only when that helper also returns a truthy file handle. Entries that are
    `None` or otherwise falsey are skipped. The order of successful entries
    is preserved, and duplicate entries are not removed.

    Not part of the public API.

    Args:
        pkg: Distribution whose included files are queried.
        filelist: License-file names to read, or `None`. A falsey value
            (including an empty list) means no file list was supplied.

    Returns:
        A list containing the text for each listed file with a truthy file
        handle. The list may be empty if `filelist` is truthy but none of its
        entries produce a truthy handle. Returns `None` when `filelist` is
        falsey. A returned text value may itself be `None` if the helper
        returns a truthy handle with `None` text.

    Raises:
        Any exception raised by :func:`_get_pkg_included_file` is propagated.

    E.g.,
        These doctests replace the file-reading helper so they do not depend
        on a real installed distribution or filesystem.

        A successful lookup contributes its text; a missing file and falsey
        names do not:

        >>> from unittest.mock import patch
        >>> pkg = object()
        >>> requested = []
        >>> def lookup(_pkg, filename):
        ...     requested.append(filename)
        ...     if filename == "missing":
        ...         return None, None
        ...     return object(), f"text:{filename}"
        >>> with patch.dict(
        ...     _get_pkg_license_texts_from_disk.__globals__,
        ...     {"_get_pkg_included_file": lookup},
        ... ):
        ...     _get_pkg_license_texts_from_disk(
        ...         pkg, ["LICENSE", None, "", "missing", "NOTICE"]
        ...     )
        ['text:LICENSE', 'text:NOTICE']
        >>> requested
        ['LICENSE', 'missing', 'NOTICE']
        >>>

        A falsey file list returns ``None`` without needing to read files:

        >>> with patch.dict(
        ...     _get_pkg_license_texts_from_disk.__globals__,
        ...     {"_get_pkg_included_file": lambda *_: (_ for _ in ()).throw(
        ...         AssertionError("unexpected file lookup")
        ...     )},
        ... ):
        ...     _get_pkg_license_texts_from_disk(pkg, [])
        >>> with patch.dict(
        ...     _get_pkg_license_texts_from_disk.__globals__,
        ...     {"_get_pkg_included_file": lambda *_: (_ for _ in ()).throw(
        ...         AssertionError("unexpected file lookup")
        ...     )},
        ... ):
        ...     _get_pkg_license_texts_from_disk(pkg, None)
        >>> _get_pkg_license_texts_from_disk(pkg, []) is None
        True
        >>>

        A truthy file list with no successful lookups returns an empty list:

        >>> with patch.dict(
        ...     _get_pkg_license_texts_from_disk.__globals__,
        ...     {"_get_pkg_included_file": lambda *_: (None, "ignored")},
        ... ):
        ...     _get_pkg_license_texts_from_disk(pkg, ["missing"])
        []

        Duplicate names are looked up and retained in order:

        >>> with patch.dict(
        ...     _get_pkg_license_texts_from_disk.__globals__,
        ...     {"_get_pkg_included_file": lambda _pkg, name: (object(), name)},
        ... ):
        ...     _get_pkg_license_texts_from_disk(pkg, ["LICENSE", "LICENSE"])
        ['LICENSE', 'LICENSE']

        A truthy file handle causes its text to be appended even when that
        text is ``None``:

        >>> with patch.dict(
        ...     _get_pkg_license_texts_from_disk.__globals__,
        ...     {"_get_pkg_included_file": lambda *_: (object(), None)},
        ... ):
        ...     _get_pkg_license_texts_from_disk(pkg, ["LICENSE"])
        [None]
        >>>

    """
    if filelist:
        license_texts = []
        for a_license_file in filelist:
            if a_license_file:
                _fh, a_license_file_text = _get_pkg_included_file(
                    pkg, a_license_file
                )
                if _fh:
                    license_texts.append(a_license_file_text)
        # See https://github.com/poetry-in-the-code/pip-licenses/issues/360
        # mypy wants this be a list[Union[str, None]] but
        # we are typically returning a list of only strings or just '[]' at runtime,
        # (but explicitly not prohibiting both strings and NoneTypes together,
        # just everything else) which seems to be treated like
        # an _implicit_ optional by mypy instead of the _explicit_ type it is.
        # plus this is just a workaround to ensure no regressions,
        # and refactoring is just technical-debt
        return license_texts  # type: ignore[return-value]
    return None


def find_license_from_classifier(classifiers: list[str]) -> list[str]:
    licenses = []
    for classifier in filter(lambda c: c.startswith("License"), classifiers):
        license = classifier.split(" :: ")[-1]

        # Through the declaration of 'Classifier: License :: OSI Approved'
        if license != "OSI Approved":
            licenses.append(license)

    return licenses


def select_license_by_source(
    from_source: FromArg,
    license_classifier: list[str],  # morally should be SetLike
    license_meta: str,
    license_expression: str,  # morally should be Optional[SPDX-Like]
) -> set[
    str
]:  # morally should be Union[set[Union[SPDX-Like, str]], set[str], set[SPDX-like]]
    """Select license identifiers from the sources enabled by `from_source`.

    Expression and metadata values are included only when nonempty and not
    equal to `LICENSE_UNKNOWN`. Classifier values are converted to a set
    when the classifier source is selected; classifier values are not
    filtered for `LICENSE_UNKNOWN`. Duplicate identifiers are removed.

    `FromArg.EXPRESSION` selects the expression source,
    `FromArg.CLASSIFIER` selects the classifier source, and
    `FromArg.META` selects the metadata source. `FromArg.MIXED` selects
    the expression source and/or selects classifier and metadata sources
    when their inputs are nonempty (this is the current default for v6).
    `FromArg.ALL` selects all three simultaneously (even when empty).

    If no identifiers are selected, the result is `{LICENSE_UNKNOWN}`.

    Args:
        from_source: Sources from which to select license identifiers.
        license_classifier: Classifier-derived license identifiers.
        license_meta: Metadata-derived license identifier.
        license_expression: Expression-derived license identifier.

    Returns:
        A set of selected license identifiers, or `{LICENSE_UNKNOWN}` if
        none were selected.

    Doctests:
        These examples exercise source selection, empty and unknown values,
        deduplication, and the fallback result. They assume `FromArg` and
        `LICENSE_UNKNOWN` are available in this module.

        Expression selection:

        >>> select_license_by_source(
        ...     FromArg.EXPRESSION, [], "", "MIT"
        ... ) == {"MIT"}
        True
        >>> select_license_by_source(
        ...     FromArg.META, [], "MIT", None,
        ... ) == {"MIT"}
        True
        >>> select_license_by_source(
        ...     FromArg.MIXED, [], "", "MIT"
        ... ) == {"MIT"}
        True
        >>> select_license_by_source(
        ...     FromArg.ALL, [], "", "MIT"
        ... ) == {"MIT"}
        True
        >>> select_license_by_source(
        ...     FromArg.CLASSIFIER, [], "", "MIT"
        ... ) == {LICENSE_UNKNOWN}
        True

        Classifier selection, including the ``ALL`` nonempty-input condition:

        >>> select_license_by_source(
        ...     FromArg.CLASSIFIER, ["MIT License", "Apache-2.0"], "", ""
        ... ) == {"MIT License", "Apache-2.0"}
        True
        >>> select_license_by_source(
        ...     FromArg.MIXED, ["MIT"], "", ""
        ... ) == {"MIT"}
        True
        >>> select_license_by_source(
        ...     FromArg.ALL, ["MIT"], "", ""
        ... ) == {"MIT"}
        True
        >>> select_license_by_source(
        ...     FromArg.ALL, [], "", ""
        ... ) == {LICENSE_UNKNOWN}
        True
        >>> select_license_by_source(
        ...     FromArg.META, ["MIT"], "", ""
        ... ) == {LICENSE_UNKNOWN}
        True

        Metadata selection, including the ``ALL`` nonempty-input condition:

        >>> select_license_by_source(
        ...     FromArg.META, [], "MIT", ""
        ... ) == {"MIT"}
        True
        >>> select_license_by_source(
        ...     FromArg.MIXED, [], "MIT", ""
        ... ) == {"MIT"}
        True
        >>> select_license_by_source(
        ...     FromArg.ALL, [], "MIT", ""
        ... ) == {"MIT"}
        True
        >>> select_license_by_source(
        ...     FromArg.ALL, [], "", ""
        ... ) == {LICENSE_UNKNOWN}
        True
        >>> select_license_by_source(
        ...     FromArg.CLASSIFIER, [], "MIT", ""
        ... ) == {LICENSE_UNKNOWN}
        True

        Empty and unknown expression/metadata values are ignored:

        >>> select_license_by_source(
        ...     FromArg.EXPRESSION, [], "", ""
        ... ) == {LICENSE_UNKNOWN}
        True
        >>> select_license_by_source(
        ...     FromArg.EXPRESSION, [], "", LICENSE_UNKNOWN
        ... ) == {LICENSE_UNKNOWN}
        True
        >>> select_license_by_source(
        ...     FromArg.META, [], LICENSE_UNKNOWN, ""
        ... ) == {LICENSE_UNKNOWN}
        True
        >>> select_license_by_source(
        ...     FromArg.MIXED, [], LICENSE_UNKNOWN, LICENSE_UNKNOWN
        ... ) == {LICENSE_UNKNOWN}
        True

        Classifier values are not filtered for ``LICENSE_UNKNOWN``:

        >>> select_license_by_source(
        ...     FromArg.CLASSIFIER, [LICENSE_UNKNOWN], "", ""
        ... ) == {LICENSE_UNKNOWN}
        True

        Selected values are deduplicated, and unselected sources are ignored:

        >>> select_license_by_source(
        ...     FromArg.MIXED, ["MIT", "MIT"], "MIT", "MIT"
        ... ) == {"MIT"}
        True
        >>> select_license_by_source(
        ...     FromArg.EXPRESSION, ["Apache-2.0"], "BSD-3-Clause", "MIT"
        ... ) == {"MIT"}
        True
        >>> isinstance(
        ...     select_license_by_source(
        ...         FromArg.CLASSIFIER, ["MIT"], "", ""
        ...     ),
        ...     set,
        ... )
        True
        >>>

    """
    license_set: set = (
        {license_expression}
        if (
            license_expression
            and license_expression != LICENSE_UNKNOWN
            and (
                from_source == FromArg.EXPRESSION
                or from_source == FromArg.MIXED
                or from_source == FromArg.META
                or from_source == FromArg.ALL
            )
        )
        else set()
    )

    license_meta_set = (
        {license_meta}
        if (
            license_meta
            and (
                not license_set  # GHI-414 -- see https://packaging.python.org/en/latest/specifications/core-metadata/#license
                or from_source == FromArg.ALL
            )
            and license_meta != LICENSE_UNKNOWN
        )
        else {}
    )
    license_classifier_set = set(license_classifier) or set()
    if (
        (
            (
                (
                    from_source == FromArg.CLASSIFIER
                    or from_source == FromArg.MIXED
                )
                and not license_set  # GHI-414 -- see https://packaging.python.org/en/latest/specifications/core-metadata/#license
            )
            or from_source == FromArg.ALL
        )
        and len(license_classifier) > 0
    ):
        license_set.update(license_classifier_set)
    if (
        from_source == FromArg.META
        or from_source == FromArg.MIXED
        or from_source == FromArg.ALL
    ) and license_meta_set:
        license_set.update(license_meta_set)
    return license_set or {LICENSE_UNKNOWN}


# Note: fix for GHI-309 (COMPATIBILITY SHIM; DO NOT CHANGE)
def fallback_license_retrieval(
    pkg: Distribution,
) -> dict[str, Union[str, None]]:
    """
    Fallback logic for retrieving licenses and other metadata files.

    This behavior is deprecated as of version 6.0+ and should not
    be relied upon in new code.
    See also https://github.com/poetry-in-the-code/pip-licenses/issues/309

    Parameters:
    - pkg: The package object or identifier.

    Returns:
    - A dictionary containing license details and other metadata.
    """
    license_file, license_text = _get_pkg_included_file(
        pkg, LEGACY_LICENSE_BY_FILE_PATTERN
    )
    notice_file, notice_text = _get_pkg_included_file(
        pkg, LEGACY_NOTICE_BY_FILE_PATTERN
    )
    author_file, author_text = _get_pkg_included_file(
        pkg, LEGACY_AUTHORS_BY_FILE_PATTERN
    )
    return {
        "license_file": license_file or FILE_MISSING,
        "license_text": license_text or LICENSE_UNKNOWN,
        "notice_file": notice_file or FILE_MISSING,
        "notice_text": notice_text or None,
        "author_file": author_file or FILE_MISSING,
        "author_text": author_text or None,
    }


def _check_python_arg_for_search_path(
    config: Configuration,
) -> Union[set, list, tuple]:
    """Determine the search path based on the given configuration.

    Namely, checks for the configuration's `python` value and extracts its
    sys.path value.
    May spawn a sub-shell, depending on the given python.
    """
    # Morally this should be a setlike of pathlike values
    _search_path: list = []
    if config.python == sys.executable:
        _search_path = sys.path
    else:
        _search_path = _get_python_sys_path(config.python)
    return _search_path


# ADDED v6.0.1
def _filter_license_input(input_set: Union[set, None]) -> set[str]:
    """Filter input values into a stable set value for use."""
    output_set: set[str] = set()
    if input_set:
        # filter None types out
        for item in input_set:
            if isinstance(item, str):
                for part in item.split(LEGACY_TOKEN):
                    cleaned = part.strip()
                    if cleaned:
                        output_set.add(cleaned)
            elif item:
                output_set.add(str(item).strip())
    return output_set


# See [GHI-360](https://github.com/poetry-in-the-code/pip-licenses/issues/360)
_PackageInfo = dict[
    str, Union[str, list[str], dict[str, Union[str, list[str], None]]]
]
"""The package information mapping yielded by `get_packages`.

This is experimental in 6.0.x. Subject to change between versions. see also [GHI-81](https://github.com/poetry-in-the-code/pip-licenses/issues/81) for status of public API.
"""


# --- get_packages helpers (GHI-417) ---
#
# `get_packages` is split in four kinds of helpers, in this order:
#   1. identify and filter the package (`_identify_package`,
#      `_should_skip_package`, ...)
#   2. collect the license information (`_collect_package_licenses`)
#   3. apply the license audit policies (`_apply_license_policies`)
#   4. deliver the result (the `yield` in `get_packages`)


# --- 1. Identify and filter the package ---
def _extract_ignored_set(
    conf: Union[Configuration, None] = None,
    *,
    ignore_packages: Union[Iterable[str], None] = None,
) -> list[str]:  # See GHI-409 -- should this be SetLike?
    """Get the normalized `--ignore-packages` values (name or name:version).

    The values come from `ignore_packages` when given; otherwise from
    `conf.ignore_packages`; otherwise there is nothing to ignore.

    Args:
        conf: The configuration to read `ignore_packages` from (optional).
        ignore_packages: Direct override of the `conf.ignore_packages` value
            (optional, keyword only). An empty value is still an override.

    Returns:
        The normalized values, in the iteration order of the source.
    """
    _ignore_packages: Iterable[str] = (
        ignore_packages
        if ignore_packages is not None
        else conf.ignore_packages
        if conf is not None
        else set()
    )
    return [
        normalize_pkg_name_and_version(badpkg) for badpkg in _ignore_packages
    ]


def _extract_selected_set(
    conf: Union[Configuration, None] = None,
    *,
    packages: Union[Iterable[str], None] = None,
) -> list[str]:  # See GHI-409 -- should this be SetLike?
    """Get the normalized and deduplicated `--packages` values.

    The values come from `packages` when given; otherwise from
    `conf.packages`; otherwise nothing is selected (which means no filter).

    Args:
        conf: The configuration to read `packages` from (optional).
        packages: Direct override of the `conf.packages` value (optional,
            keyword only). An empty value is still an override.

    Returns:
        The normalized and deduplicated values, in order of first occurrence.
    """
    _packages: Iterable[str] = (
        packages
        if packages is not None
        else conf.packages
        if conf is not None
        else set()
    )
    return list(deduplicate_and_normalize(_packages))


def _is_ignored_package(
    pkg_name: str,
    pkg_name_and_version: str,
    # See [GHI-493](https://github.com/poetry-in-the-code/pip-licenses/issues/493)
    # TODO: GHI-493 -- add: pkg_name_alias: Union[str, None] = None,  # e.g., optional positional for another form
    *,
    conf: Union[
        Configuration, None
    ] = None,  # e.g., optionally can pass Configuration
    ignore_pkgs_as_normalize: Union[list[str], None] = None,
) -> bool:
    """Tell if the package matches an `--ignore-packages` value.

    A value can match the package name, or its `name:version`. The values to
    match come from `ignore_pkgs_as_normalize` when given (already
    normalized, as returned by `_extract_ignored_set`); otherwise they are
    extracted from `conf`; otherwise nothing matches.

    Args:
        pkg_name: The normalized package name.
        pkg_name_and_version: The normalized `name:version` of the package.
        conf: The configuration to extract the ignored values from
            (optional, keyword only).
        ignore_pkgs_as_normalize: The already normalized ignored values
            (optional, keyword only). Takes precedence over `conf`.

    Returns:
        True if the package is ignored. False otherwise, including when
        `pkg_name` or `pkg_name_and_version` is empty or not a string.
    """
    if not (
        pkg_name
        and isinstance(pkg_name, str)
        and pkg_name_and_version
        and isinstance(pkg_name_and_version, str)
    ):
        return False
    _ignored: list[str] = (
        ignore_pkgs_as_normalize
        if ignore_pkgs_as_normalize is not None
        else _extract_ignored_set(conf=conf)
    )
    return (
        pkg_name.lower() in _ignored
        or pkg_name_and_version.lower() in _ignored
    )


def _can_skip_unselected_package(
    pkg_name: str,
    pkgs_as_normalize: list[str],
) -> bool:
    """Tell if the package can be skipped for not being selected.

    That is when `--packages` was given and the package is not one of them.

    Args:
        pkg_name: The normalized package name.
        pkgs_as_normalize: The normalized selected values, as returned by
            `_extract_selected_set`. Empty means no selection was made.

    Returns:
        True if there is a selection and the package is not in it.
    """
    return bool(pkgs_as_normalize) and pkg_name not in pkgs_as_normalize


def _can_skip_excluded_system_package(
    pkg_name: str,
    include_from_system: bool,
) -> bool:
    """Tell if the package can be skipped as an excluded system package.

    Args:
        pkg_name: The normalized package name.
        include_from_system: True if system packages were asked for
            (`--include-system`).

    Returns:
        True if system packages were not asked for and the package is one
        of `SYSTEM_PACKAGES`.
    """
    return not include_from_system and pkg_name in SYSTEM_PACKAGES


def _should_skip_package(
    pkg_name: str,
    pkg_name_and_version: str,
    conf: Union[Configuration, None] = None,
    *,
    include_from_system: Union[bool, None] = None,
    ignore_pkgs_as_normalize: Union[list[str], None] = None,
    pkgs_as_normalize: Union[list[str], None] = None,
) -> bool:
    """Tell if the package is filtered out of the result.

    A package is skipped if it is ignored (`--ignore-packages`), if it is not
    one of the selected ones (`--packages`), or if it is a system package
    and `--include-system` was not given.

    Every filter value can be given directly, or taken from `conf`. Without
    either, nothing is ignored, nothing is selected and system packages are
    excluded (the same defaults as a bare `Configuration()`).

    Args:
        pkg_name: The normalized package name.
        pkg_name_and_version: The normalized `name:version` of the package.
        conf: The configuration to read the filters from (optional).
        include_from_system: Direct override of `conf.include_from_system`
            (optional, keyword only). Without it and without `conf`, it is
            False.
        ignore_pkgs_as_normalize: The normalized `--ignore-packages` values,
            as returned by `_extract_ignored_set` (optional, keyword only).
            Without it, they are extracted from `conf`.
        pkgs_as_normalize: The normalized `--packages` values, as returned
            by `_extract_selected_set` (optional, keyword only). Without it,
            they are extracted from `conf`.

    Returns:
        True if the package should be skipped. False if it is kept.
    """
    # Not decorated with `validate_cwe_1287_args`: `get_packages` passes
    # the normalized lists explicitly, and they are empty by default, which
    # the decorator would reject as falsey.
    if include_from_system is None:
        include_from_system = (
            conf.include_from_system
            if conf is not None
            else False  # same default as `Configuration()`
        )
    if ignore_pkgs_as_normalize is None:
        ignore_pkgs_as_normalize = _extract_ignored_set(conf=conf)
    if pkgs_as_normalize is None:
        pkgs_as_normalize = _extract_selected_set(conf=conf)
    return (
        _is_ignored_package(
            pkg_name,
            pkg_name_and_version,
            ignore_pkgs_as_normalize=ignore_pkgs_as_normalize,
        )
        or _can_skip_unselected_package(pkg_name, pkgs_as_normalize)
        or _can_skip_excluded_system_package(pkg_name, include_from_system)
    )


@validate_cwe_1287_args
def _identify_package(pkg: Distribution) -> tuple[str, str]:
    """Get the normalized identity of an installed package.

    Args:
        pkg: The installed package.

    Returns:
        A tuple of the normalized name and the normalized `name:version`
        (same as `normalize_pkg_name_and_version`).

    Raises:
        ValueError: if `pkg` is falsey.
    """
    pkg_name = normalize_pkg_name(pkg.metadata["name"])
    pkg_version = normalize_version(pkg.metadata["version"])
    return pkg_name, f"{pkg_name}:{pkg_version}"


# --- 2. Collect the license information ---
@validate_cwe_1287_args
def _collect_package_licenses(
    pkg: Distribution,
    conf: Configuration,
) -> tuple[_PackageInfo, set[str]]:
    """Collect the information and the licenses of one package.

    The licenses are selected by source (`--from`) and cached sorted in
    `pkg_info["license"]` for the API.

    Args:
        pkg: The installed package.
        conf: The configuration.

    Returns:
        A tuple of the package information and the set of its license names.

    Raises:
        ValueError: if `pkg` or `conf` is falsey.
    """
    pkg_info = _get_pkg_info(pkg, **vars(conf))
    license_names = select_license_by_source(
        conf.from_,
        cast(list[str], pkg_info["license_classifier"]),
        cast(str, pkg_info["license_metadata"]),
        cast(str, pkg_info["license_expression"]),
    )
    pkg_info["license"] = sorted(license_names)  # cached for API
    return pkg_info, license_names


# --- 3. Apply the license audit policies (warn, fail, allow) ---
def _should_warn_on(
    license_names: set[str],
    warn_on_licenses: set[str],
    partial_match: bool,
) -> set[str]:
    """Evaluate which of the package licenses are `--warn-on` licenses.

    This only evaluates; it has no side effects. See `_trigger_warn_on` for
    the output action, and `_check_warn_on` for both together.

    Args:
        license_names: The licenses of the package.
        warn_on_licenses: The `--warn-on` licenses. Empty means no check.
        partial_match: True to match when a `--warn-on` value is contained
            in a license (case-insensitive), instead of the whole license.

    Returns:
        The licenses of the package that should trigger a warning
        (empty if none).
    """
    warned_licenses: set[str]
    if not warn_on_licenses:
        return set()
    if not partial_match:
        warned_licenses = case_insensitive_set_intersect(
            license_names, warn_on_licenses
        )
    else:
        warned_licenses = case_insensitive_partial_match_set_intersect(
            license_names, warn_on_licenses
        )
    return warned_licenses


@validate_cwe_1287_args
def _trigger_warn_on(
    warned_licenses: set[str],
    pkg_info: _PackageInfo,
) -> None:
    """Issue the `--warn-on` warning for the package to stderr.

    This is the output action only (see `_should_warn_on` for the check).
    It may be relocated to the output modules later.

    Args:
        warned_licenses: The licenses that triggered the warning.
        pkg_info: The information of the package (`name` and `version` are
            used in the message).
    """
    _warn_str_token: str = f"{LEGACY_TOKEN} "  # token followed by space
    _warn_message = "warn-on license {} was found for package {}:{}\n".format(
        _warn_str_token.join(sorted(warned_licenses)).rstrip(" "),
        pkg_info["name"],
        pkg_info["version"],
    )
    # TODO: eventually add check for console (see `.isatty()`) or raise python warning from warnings
    sys.stderr.write(_warn_message)


def _check_warn_on(
    license_names: set[str],
    warn_on_licenses: set[str],
    partial_match: bool,
    pkg_info: _PackageInfo,
) -> None:
    """Evaluate if the package has a `--warn-on` license and conditionally issue a warning to stderr as needed.

    The evaluation is done by `_should_warn_on` and the warning by
    `_trigger_warn_on`. Does nothing if `warn_on_licenses` is empty.

    Args:
        license_names: The licenses of the package.
        warn_on_licenses: The `--warn-on` licenses.
        partial_match: True to use partial matching (`--partial-match`).
        pkg_info: The information of the package.
    """
    warned_licenses = _should_warn_on(
        license_names, warn_on_licenses, partial_match
    )
    if warned_licenses:
        _trigger_warn_on(warned_licenses, pkg_info)


def _check_fail_on(
    license_names: set[str],
    fail_on_licenses: set[str],
    partial_match: bool,
    pkg_info: _PackageInfo,
) -> None:
    """Evaluate if the package has a `--fail-on` license and conditionally raise to exit with an error.

    Does nothing if `fail_on_licenses` is empty. Otherwise, if a license of
    the package is a `--fail-on` license, the message is written to stderr
    and the program exits with exit code 1.
    See [GHI-397](https://github.com/poetry-in-the-code/pip-licenses/issues/397)

    Args:
        license_names: The licenses of the package.
        fail_on_licenses: The `--fail-on` licenses.
        partial_match: True to use partial matching (`--partial-match`).
        pkg_info: The information of the package.

    Raises:
        SystemExit: with exit code 1, when a `--fail-on` license is found.
    """
    if fail_on_licenses:
        failed_licenses: set[str]
        if not partial_match:
            failed_licenses = case_insensitive_set_intersect(
                license_names, fail_on_licenses
            )
        else:
            failed_licenses = case_insensitive_partial_match_set_intersect(
                license_names, fail_on_licenses
            )
        if failed_licenses:
            _fail_str_token: str = (
                f"{LEGACY_TOKEN} "  # token followed by space
            )
            _fail_message = (
                "fail-on license {} was found for package {}:{}\n".format(
                    _fail_str_token.join(sorted(failed_licenses)).rstrip(" "),
                    pkg_info["name"],
                    pkg_info["version"],
                )
            )
            sys.stderr.write(_fail_message)
            raise SystemExit(_fail_message, 1) from None


def _check_allow_only(
    license_names: set[str],
    allow_only_licenses: set[str],
    partial_match: bool,
    pkg_info: _PackageInfo,
) -> None:
    """Evaluate if the package has an `--allow-only` license and conditionally raise to exit with an error.

    Does nothing if `allow_only_licenses` is empty. Otherwise, if none of
    the licenses of the package is an `--allow-only` license, the message
    is written to stderr and the program exits with exit code 1.
    See [GHI-397](https://github.com/poetry-in-the-code/pip-licenses/issues/397)

    Args:
        license_names: The licenses of the package.
        allow_only_licenses: The `--allow-only` licenses.
        partial_match: True to use partial matching (`--partial-match`).
        pkg_info: The information of the package.

    Raises:
        SystemExit: with exit code 1, when no license of the package is
            allowed.
    """
    if allow_only_licenses:
        uncommon_licenses: set[str]
        if not partial_match:
            # placeholder for case_and_type_insensitive_set_diff_helper(
            uncommon_licenses = case_insensitive_set_diff(
                license_names, allow_only_licenses
            )
        else:
            uncommon_licenses = set(
                case_insensitive_partial_match_set_diff(
                    license_names, allow_only_licenses
                )
            )

        if len(uncommon_licenses) == len(license_names):
            _allow_str_token: str = (
                f"{LEGACY_TOKEN} "  # token followed by space
            )
            _not_allowed_message = (
                "license {} not in allow-only licenses was found"
                " for package {}:{}\n"
                "Allowed licenses must be one of:\n\t{}\n\n"
            ).format(
                _allow_str_token.join(sorted(uncommon_licenses)).rstrip(" "),
                pkg_info["name"],
                pkg_info["version"],
                "\n\t".join(sorted(allow_only_licenses)),
            )
            sys.stderr.write(_not_allowed_message)
            raise SystemExit(_not_allowed_message, 1) from None


def _apply_license_policies(
    license_names: set[str],
    pkg_info: _PackageInfo,
    *,
    warn_on_licenses: set[str],
    fail_on_licenses: set[str],
    allow_only_licenses: set[str],
    partial_match: bool,
) -> None:
    """Apply the license audit policies to one package.

    The policies run in this order: `--warn-on` (warns to stderr), then
    `--fail-on` and `--allow-only` (exit with exit code 1). Each one does
    nothing when its licenses are empty.

    Args:
        license_names: The licenses of the package.
        pkg_info: The information of the package.
        warn_on_licenses: The `--warn-on` licenses.
        fail_on_licenses: The `--fail-on` licenses.
        allow_only_licenses: The `--allow-only` licenses.
        partial_match: True to use partial matching (`--partial-match`).

    Raises:
        SystemExit: with exit code 1, from the fail-on and allow-only checks.
    """
    _check_warn_on(license_names, warn_on_licenses, partial_match, pkg_info)
    _check_fail_on(license_names, fail_on_licenses, partial_match, pkg_info)
    _check_allow_only(
        license_names, allow_only_licenses, partial_match, pkg_info
    )


# --- 4. Deliver the result ---
# NOTE: the parameter is still named `args` (not `conf`) because this is
# public API and its name is not stable yet, see
# [GHI-81](https://github.com/poetry-in-the-code/pip-licenses/issues/81)
def get_packages(
    args: Configuration,
) -> Iterator[
    dict[str, Union[str, list[str], dict[str, Union[str, list[str], None]]]]
]:
    """Yield the information of each installed package that is kept.

    Orchestrates the helpers: identify and filter the package, collect its
    licenses, apply the license policies, and yield the result.

    Args:
        args: The configuration. (Experimental name, see GHI-81.)

    Yields:
        The information of each package (see `_PackageInfo`).

    Raises:
        SystemExit: with exit code 1, from the fail-on and allow-only
            policies.
    """
    # for now, let's over-simplify the search-path to a string list
    search_paths: list[str] = list(
        _check_python_arg_for_search_path(config=args)
    )
    pkgs = importlib_metadata.distributions(path=search_paths)
    ignore_pkgs_as_normalize = _extract_ignored_set(conf=args)
    pkgs_as_normalize = _extract_selected_set(conf=args)

    # filter None types out
    fail_on_licenses = _filter_license_input(args.fail_on)
    allow_only_licenses = _filter_license_input(args.allow_only)
    warn_on_licenses = _filter_license_input(args.warn_on)

    found_any = False
    for pkg in pkgs:
        pkg_name, pkg_name_and_version = _identify_package(pkg)
        if _should_skip_package(
            pkg_name,
            pkg_name_and_version,
            args,
            ignore_pkgs_as_normalize=ignore_pkgs_as_normalize,
            pkgs_as_normalize=pkgs_as_normalize,
        ):
            continue

        pkg_info, license_names = _collect_package_licenses(pkg, args)
        _apply_license_policies(
            license_names,
            pkg_info,
            warn_on_licenses=warn_on_licenses,
            fail_on_licenses=fail_on_licenses,
            allow_only_licenses=allow_only_licenses,
            partial_match=args.partial_match,
        )

        found_any = True
        yield pkg_info

    if not found_any:
        sys.stderr.write(
            f"no packages found in the environment of {args.python!r}; "
            "to check another environment, pass --python\n"
        )
