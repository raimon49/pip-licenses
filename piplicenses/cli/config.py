# vim:fenc=utf-8 ff=unix ft=python ts=4 sw=4 sts=4 si et

# pip-licenses.cli.config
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


"""pip-licenses' config module.

See [GHI-81](https://github.com/poetry-in-the-code/piplicenses/issues/81).

Still to-be documented.

E.g.,

    >>> import piplicenses.cli.config
    >>> from piplicenses.cli.config import Configuration
    >>> myConfig = Configuration()
    >>> myConfig is not None
    True
    >>>

"""

# See https://github.com/poetry-in-the-code/pip-licenses/issues/360
# should just bridge this import
from collections.abc import Iterable
from dataclasses import (
    dataclass,
    field,
)
from string import whitespace
from typing import (
    # See https://github.com/poetry-in-the-code/pip-licenses/issues/360
    Any,
    # NullableStr = Union[str, None]
    Optional,
    # strs = Union[str, list[str]]
    # _oneOrMoreStrs = Union[str, list[str]]
    # _zeroOrMoreStrs = Union[str, list[NullableStr], None]
    Union,
    cast,
)

from . import (
    LEGACY_TOKEN,
    __pkgname__,  # noqa: F401 -- Re-export as part of data API
    __version__,
    sys,
)

# See https://docs.python.org/3/library/argparse.html
from ._argparse_bridge import argparse

# from ._flags import FORMAT_FLAG_OTHERS_GROUP
# from ._format_config import (
#     FileCategory,  # See https://github.com/poetry-in-the-code/pip-licenses/issues/360
#     FileFormat,  # See https://github.com/poetry-in-the-code/pip-licenses/issues/360
# )
from .pseudo_choices import (
    FormatArg,
    FromArg,
    OrderArg,
)

if "6.1" in __version__:  # pragma: no cover
    import warnings


NullableStr = Union[str, None]
"""Explicitly required (e.g., not optional) value of type string, but can be set to None.

Because the value is required even if intentionally empty, we allow
None (e.g. nullified `\0` value) to be treated as a zero length null-terminated (empty) string.
The type is not intended to be any kind of union semantically, only syntacticly for mypy.

This is an internal type and is _not_ part of the public API. (convert to `type(str())` for that)

See https://github.com/poetry-in-the-code/pip-licenses/issues/360
"""


DEFAULT_PYTHON: str = f"{sys.executable}"
"""The default python for this piplicenses.cli.

Should be the same as executable that imported piplicenses.cli.
e.g., sys.executable
"""


def _validate_token() -> None:
    """Internal safety check helper.

    Used to ensure LEGACY_TOKEN is loaded and not escaped.

    Utility; Not part of the public API. Subject to sudden changes, or removal.

    Raises ValueError -- if empty or contains backslashes
    """
    if not LEGACY_TOKEN:  # pragma: no cover
        # Defensive code -- no really should never happen
        raise ValueError("LEGACY_TOKEN must be non-empty")

    if "\\" in LEGACY_TOKEN:  # pragma: no cover
        # Defensive code
        raise ValueError(
            "LEGACY_TOKEN must not contain a backslash when using escaping"
        )


def _split_legacy_tokens(value: str) -> list[str]:
    r"""
    Split a serialized value on unescaped LEGACY_TOKEN occurrences.

    A backslash escapes either LEGACY_TOKEN or another backslash:

    >>> LEGACY_TOKEN = ";"
    >>> _split_legacy_tokens(r"a\;b;c")
    ['a;b', 'c']
    >>>
    >>> _split_legacy_tokens(r"a;b;c")
    ['a', 'b', 'c']
    >>>
    >>> _split_legacy_tokens(r"a;b;c;")
    ['a', 'b', 'c']
    >>>

    >>> LEGACY_TOKEN = ";"
    >>> _split_legacy_tokens(r"a;b;c;") == _split_legacy_tokens(r"a;b;c")
    True
    >>>

    >>> LEGACY_TOKEN = ";"
    >>> _split_legacy_tokens(r"a;b;c;") != _split_legacy_tokens("a;b;c\\")
    True
    >>>

    Note that backslashes may be normalized
    >>> LEGACY_TOKEN = "\n"  # normal string behavior
    >>> _split_legacy_tokens(r"a\\\nb\nc")  # raw string input
    ['a\\\\nb\\nc']
    >>>

    """
    _validate_token()
    parts: list[str] = []
    current: list[str] = []
    index = 0
    ended_with_token: bool = False

    while index < len(value):
        if value[index] == "\\":
            ended_with_token = False  # reset
            escaped_token_start = index + 1

            if value.startswith(LEGACY_TOKEN, escaped_token_start):
                # preserve escaped token
                current.append(LEGACY_TOKEN)
                index += 1 + len(LEGACY_TOKEN)
            elif value.startswith("\\", escaped_token_start):
                # preserver escaped backslash
                current.append("\\")
                index += 2
            else:
                # Preserve an unrecognized escape literally.
                current.append("\\")
                index += 1

        elif value.startswith(LEGACY_TOKEN, index):
            parts.append("".join(current))
            current.clear()
            index += len(LEGACY_TOKEN)
            ended_with_token = True  # set

        else:
            ended_with_token = False  # reset
            current.append(value[index])
            index += 1

    if not ended_with_token:
        parts.append("".join(current))

    return parts


def _serialize_input_str(value: Union[str, bytes, None]) -> Optional[str]:
    """Handle bytes and str uniformly.

    Return a string unchanged, decode bytes as UTF-8, or return `None`.

    `bytes` inputs are decoded using UTF-8. `str` inputs are converted with
    `str` (so they are returned unchanged), and values that are neither
    `str` nor `bytes` return `None`.

    E.g.,

        >>> _serialize_input_str("MIT")
        'MIT'
        >>> _serialize_input_str("")
        ''
        >>> _serialize_input_str("café")
        'café'
        >>> _serialize_input_str(b"hello")
        'hello'
        >>> _serialize_input_str(b"caf\\xc3\\xa9")
        'café'
        >>> _serialize_input_str(b"")
        ''
        >>> _serialize_input_str(None) is None
        True
        >>> _serialize_input_str(123) is None
        True
        >>> _serialize_input_str(["hello"]) is None
        True

        Bytes that are not valid UTF-8 raise :class:`UnicodeDecodeError` in the
        current implementation: its fallback decode uses the same encoding.

        >>> _serialize_input_str(b"\\xff")
        Traceback (most recent call last):
        ...
        UnicodeDecodeError: ...
    """
    if isinstance(value, (str, bytes)):
        if isinstance(value, bytes):
            # decode bytes as UTF-8
            try:
                value_str = value.decode()
            except UnicodeDecodeError:  # pragma: no cover
                value_str = cast(bytes, value).decode("utf-8")
            except UnicodeEncodeError:  # pragma: no cover
                value_str = str(
                    cast(str, value).encode("unicode_escape")  # type: ignore[arg-type]
                )
            except Exception:  # pragma: no cover  # noqa: BLE001 -- blind catch-all
                # helper function should not raise an exception
                # fallback to dumb str(value) if decode fails
                value_str = str(value)
        else:
            value_str = str(value)
        return value_str
    return None


def _parse_serialized(value: str) -> set[str]:
    """
    Parse a single string (already a str, not bytes) as a serialized value.

    - If LEGACY_TOKEN is present, split on unescaped LEGACY_TOKEN using
      _split_legacy_tokens, strip each token, and discard empty tokens.
      (This matches the original behavior where empty fields are discarded
      when the overall value contains LEGACY_TOKEN.)

    - If LEGACY_TOKEN is not present, return a single-element list with the
      stripped string (even if empty).

    Examples:
    >>> LEGACY_TOKEN = ";"
    >>> _parse_serialized("alpha;beta") == {'alpha', 'beta'}
    True
    >>> _parse_serialized("alpha;beta") == {'alpha;beta'}
    False
    >>> _parse_serialized("alpha;beta;") == {'alpha', 'beta'}
    True
    >>> _parse_serialized("  single  ") == {'single'}
    True
    >>> _parse_serialized("") == set()
    True
    >>>

    """
    if not value:
        return set()  # empty when falsey
    _validate_token()
    if LEGACY_TOKEN in value:
        # hint: can assume also is not None
        parts = _split_legacy_tokens(value)
        # strip and discard empties
        return {p.strip() for p in parts if p.strip() != ""}
    # no token: return single stripped value (preserve other string semantics)
    return {value.strip()} if value.strip() != "" else set()


def _normalize_as_set(
    value: Union[Iterable[object], str, bytes, None],
) -> set[str]:
    r"""
    Normalize a string, bytes, or iterable value into a flat set of strings.

    - None -> { } (e.g., empty)
    - str/bytes: treated as serialized values; unescaped LEGACY_TOKEN splits
      fields (backslash escapes LEGACY_TOKEN and backslash), if present. Empty fields
      are discarded.
    - Iterable: each element is normalized:
        - None elements are skipped
        - str/bytes elements are parsed as serialized values (split when token present)
        - other elements are converted with str(x).strip()

    >>> LEGACY_TOKEN = ";"
    >>> _normalize_as_set("alpha;beta") == {'alpha', 'beta'}
    True
    >>>

    >>> _normalize_as_set("alpha;beta;gamma") == {'alpha', 'beta', 'gamma'}
    True
    >>>

    >>> _normalize_as_set("alpha;beta;gamma;") == {'alpha', 'beta', 'gamma'}
    True
    >>>

    >>> _normalize_as_set("alpha\\;beta;gamma") == {'alpha;beta', 'gamma'}
    True
    >>>

    >>> _normalize_as_set(r"c:\path;d") == {'c:\\path', 'd'}
    True
    >>>

    >>> _normalize_as_set(None) == set()
    True
    >>>

    >>> _normalize_as_set(["alpha", None, 42]) == {'alpha', '42'}
    True
    >>>

    >>> _normalize_as_set(["alpha", "beta;gamma", None, 42]) == {'alpha', 'beta', 'gamma', '42'}
    True
    >>>

    >>> _normalize_as_set(["alpha", "beta\\;gamma", None, 42]) == {'alpha', 'beta;gamma', '42'}
    True
    >>>

    >>> _normalize_as_set(["", ";"]) == set()
    True
    >>>

    >>> _normalize_as_set([";;"]) == set()
    True
    >>>

    >>> _normalize_as_set([["alpha", "beta;gamma"], {"delta"}]) == {
    ...     "alpha", "beta", "gamma", "delta"
    ... }
    True
    >>>

    >>> _normalize_as_set(42) == {"42"}
    True
    >>>

    """
    if value is None:
        return set()

    # Handle bytes and str uniformly
    if isinstance(value, (str, bytes)):
        _value_str = _serialize_input_str(value)
        return (
            _parse_serialized(_value_str)
            if isinstance(_value_str, str)
            else set()
        )

    # Otherwise expect an iterable. We'll flatten it.
    normalized: set[str] = set()
    try:
        for item in value:  # type: ignore[call-arg]
            if item is None:
                continue
            elif isinstance(item, (str, bytes)):
                item_str = _serialize_input_str(item)
                if (
                    item_str is None
                    or len(item_str.strip()) < 1
                    or item_str == LEGACY_TOKEN
                ):
                    continue
                _parsed_item = _parse_serialized(item_str)
                if _parsed_item:
                    normalized.update(_parsed_item)
                else:
                    continue  # pragma: no cover
            elif isinstance(item, (list, set)):
                normalized.update(
                    _normalize_as_set([e for e in item if e is not None])
                )
            else:
                # Other types: convert to str and strip
                normalized.add(str(item).strip())
        return normalized
    except TypeError:
        # value was not iterable after all: best-effort to convert to str
        _best_guess = _serialize_input_str(str(value).strip())
        return {_best_guess} if _best_guess else set()


def _serialize_to_semi_str(value: Iterable[str]) -> str:
    """
    Serialize an iterable of strings for use with _normalize_as_set().

    Strip ASCII whitespace and delimiters from the ends of each member
    so that padding does not create duplicates in the sorted output.
    Nonbreaking spaces are preserved, including consecutive ones.

    >>> _serialize_to_semi_str({' ;; GHI-404'}) == 'GHI-404'
    True
    >>> _serialize_to_semi_str({' \\t;; GHI-404'}) == 'GHI-404'
    True

    The empty set is represented by LEGACY_TOKEN itself; splitting it
    produces only empty fields, which are discarded.

    >>> LEGACY_TOKEN = ";"
    >>> serialized = _serialize_to_semi_str({"beta", "alpha"})
    >>> serialized
    'alpha;beta'
    >>> _normalize_as_set(serialized) == {'alpha', 'beta'}
    True
    >>>

    >>> serialized_b = _serialize_to_semi_str({"alpha;beta", "gamma"})
    >>> _normalize_as_set(serialized_b) == {'alpha;beta', 'gamma'}
    True
    >>>

    >>> _serialize_to_semi_str(set()) == LEGACY_TOKEN
    True
    >>> _normalize_as_set(_serialize_to_semi_str(set())) == set()
    True
    >>>

    >>> _serialize_to_semi_str({" leading"}) == 'leading'
    True
    >>>

    """
    _validate_token()
    strip_chars = LEGACY_TOKEN + whitespace

    def _trim(item: str) -> str:
        trimmed = item.strip(strip_chars)
        # Exposing a trailing backslash would escape the next separator.
        # Keep the legacy suffix in that case.
        if trimmed.endswith("\\"):
            return item.lstrip(strip_chars).rstrip(LEGACY_TOKEN + " ")
        return trimmed

    members = (
        {_trim(value)}
        if isinstance(value, str)
        else {_trim(str(item)) for item in value}
    )

    def _escape(member: str) -> str:
        # Escape backslashes first so newly added escapes are not escaped
        # again when LEGACY_TOKEN is escaped.
        return member.replace("\\\\", "\\").replace(
            LEGACY_TOKEN,
            "\\" + LEGACY_TOKEN,
        )

    if not members:
        return LEGACY_TOKEN

    return LEGACY_TOKEN.join(_escape(member) for member in sorted(members))


# Descriptor that normalizes assigned iterables into a set[str].
class SetOfStr:
    """
    Descriptor that stores a set of strings per-instance and accepts assignment
    from any iterable of strings (list, tuple, frozenset, set, etc.). Assigning
    None will result in an empty set.

    Storage is kept in instance.__dict__ under a private name computed by
    __set_name__.

    E.g.,

    Construction with an explicit name:

        >>> SetOfStr(name="something")._name
        'something'
        >>>

    When bound to a class attribute, `__set_name__` replaces that name
    with the storage key derived from the attribute name:

        >>> class Example:
        ...     tags = SetOfStr(name="initial")
        >>> Example.tags is Example.__dict__["tags"]
        True
        >>> Example.tags._name
        '_tags'
        >>>

    An unset value reads as an empty set, without adding a key to the instance:

        >>> example = Example()
        >>> example.tags
        set()
        >>> example.__dict__
        {}
        >>>

    Assigning an iterable stores its normalized value on that instance:

        >>> example.tags = ["python", "docs"]
        >>> example.tags == {"python", "docs"}
        True
        >>> example.__dict__["_tags"] == {"python", "docs"}
        True
        >>>

    Values are per-instance:

        >>> other = Example()
        >>> other.tags
        set()
        >>>

    Assigning `None` stores an empty set:

        >>> example.tags = None
        >>> example.tags
        set()
        >>> "_tags" in example.__dict__
        True
        >>>

    Deleting a stored value makes the descriptor read as unset again.
    Deleting an already-unset value is also safe:

        >>> del example.tags
        >>> example.tags
        set()
        >>> del example.tags
        >>> example.tags
        set()
        >>>

    """

    def __init__(self, name: Union[str, None] = None) -> None:
        # optional human name, will be set by __set_name__
        self._name = name

    def __set_name__(self, owner: type[Any], name: str) -> None:
        # store the private attribute name to use on the instance
        self._name = f"_{name}"

    def __get__(
        self,
        instance: Optional[Any],  # noqa: ANN401 -- Dynamically typed at runtime
        owner: Optional[type[Any]] = None,
    ) -> Any:  # noqa: ANN401 -- Dynamically typed
        if instance is None:
            # Accessed on the class: return descriptor itself (useful for introspection)
            return self
        return instance.__dict__.get(self._name, set())

    def __set__(
        self,
        instance: Any,  # noqa: ANN401 -- Dynamically typed at runtime
        value: Optional[Union[Iterable[str], str, bytes]],
    ) -> None:
        # Accept None -> empty set
        # but, if value already a set-like, convert so we guarantee set[str]
        normalized = set() if value is None else _normalize_as_set(value)
        instance.__dict__[self._name] = normalized

    def __delete__(
        self,
        instance: Any,  # noqa: ANN401 -- Dynamically typed at runtime
    ) -> None:
        instance.__dict__.pop(self._name, None)


@dataclass
class Configuration(argparse.Namespace):
    """Configuration data container.

    E.g.,

        >>> import piplicenses.cli.config
        >>> from piplicenses.cli.config import Configuration
        >>> _config_example = Configuration()
        >>>

    """

    # enum-like values (may be None? until argparse sets them)
    from_: FromArg = FromArg.MIXED
    order: OrderArg = OrderArg.NAME
    format_: FormatArg = FormatArg.PLAIN

    # flags / booleans -- default to False (behave as if option omitted)
    summary: bool = False
    include_from_system: bool = False
    with_urls: bool = False
    if "6.0" in __version__:
        with_description: bool = False  # DEPRECIATED in v6.1+
    else:  # pragma: no cover
        with_descriptions: bool = False
    if "6.0" in __version__:
        with_license_file: bool = False  # DEPRECIATED in v6.1+
    with_license_files: bool = False  # added in v6.0
    with_authors: bool = False
    with_maintainers: bool = False  # added in v6.0
    if "6.0" in __version__:
        with_notice_file: bool = False  # DEPRECIATED in v6.1
    # removed no_license_path: bool = False  # DEPRECIATED in v6.1+
    with_license_paths: Optional[bool] = (
        None  # added in v6.0  -- see also global_paths
    )
    if "6.0." in __version__:
        # migration step 600-C-24-1
        no_file_paths: bool = False  # DEPRECIATED in v6.1+
    with_notice_paths: Optional[bool] = bool(
        True
        if "6.0" in __version__
        else None  # added in v6.0  -- see also global_paths
    )  # will normalize in v6.1
    # removed no_version: bool = False  # DEPRECIATED in v6.1+
    without_versions: bool = False
    filter_strings: bool = False
    partial_match: bool = False
    # string / optional values
    output_file: Optional[str] = None
    filter_code_page: Optional[str] = None
    # paths
    python: str = DEFAULT_PYTHON

    # new but un-implemented stuff
    # See https://github.com/poetry-in-the-code/pip-licenses/issues/375
    with_licenses: bool = True  # added in v6.0
    with_others: bool = False  # added in v6.0
    with_notices: bool = False  # added in v6.0
    with_notice_files: bool = False  # added in v6.0 (as boolean)
    with_other_files: bool = False  # added in v6.0 (as boolean)
    with_other_paths: Optional[bool] = (
        None  # added in v6.0  -- see also global_paths
    )
    with_authors_files: bool = False  # added in v6.0
    with_authors_paths: Optional[bool] = (
        None  # added in v6.0  -- see also global_paths
    )
    with_attribution_files: bool = False  # added in v6.0
    with_attribution_paths: Optional[bool] = (
        None  # added in v6.0  -- see also global_paths
    )
    with_legacy_files: bool = "6.0" in __version__  # added in v6.0
    with_legacy_paths: Optional[bool] = (
        None  # added in v6.0  -- see also global_paths
    )
    # global-defaults
    global_files: Optional[bool] = None  # added in v6.0
    global_paths: Optional[bool] = None  # added in v6.0

    # sequence values
    fail_on: Optional[set] = field(default_factory=set)
    allow_only: Optional[set] = field(default_factory=set)
    ignore_packages: set[str] = field(default_factory=set)
    packages: set[str] = field(default_factory=set)
    warn_on: set[str] = field(default_factory=set)
    allow_packages: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        # Ensure values passed via __init__ are normalized to sets. Dataclass __init__
        # will assign the provided values which will call our descriptor if the
        # descriptor replaces these attributes on the class (see module-level replacement
        # below). For safety (e.g., if descriptor replacement has not yet occurred),
        # normalize here too.
        # Accept None, lists, tuples, frozensets, etc.
        if not isinstance(self.ignore_packages, set):
            self.ignore_packages = self._normalize_to_set(self.ignore_packages)
        if not isinstance(self.packages, set):
            self.packages = self._normalize_to_set(self.packages)
        if (self.fail_on is not None) and not isinstance(self.fail_on, set):
            self.fail_on = self._normalize_to_set(self.fail_on)
        if (self.allow_only is not None) and not isinstance(
            self.allow_only, set
        ):
            self.allow_only = self._normalize_to_set(self.allow_only)
        if not isinstance(self.allow_packages, set):  # pragma: no cover
            self.allow_packages = self._normalize_to_set(self.allow_packages)
        if (self.warn_on is not None) and not isinstance(self.warn_on, set):
            self.warn_on = self._normalize_to_set(self.warn_on)
        self.validate()

    @staticmethod
    def _normalize_to_set(value: Union[Iterable[str], str, None]) -> set[str]:
        """Internal helper to normalize input as a set.

        E.g.,

        >>> _config_instance = Configuration()
        >>> _some_input = "foo; bar"
        >>> _norm_input = set({"foo", "bar"})
        >>> _config_instance._normalize_to_set(None) == set()
        True
        >>> _some_input != _norm_input
        True
        >>> _config_instance._normalize_to_set(_some_input) == _norm_input
        True
        >>>

        """
        if value is None:
            return set()
        return _normalize_as_set(value)

    @staticmethod
    def _serialize_to_semi_str(value: Union[Iterable[str], None]) -> str:
        """Internal helper to serialize a set as a semicolon delimited str.

        E.g.,

        >>> _config_instance = Configuration()
        >>> _norm_input = set({"foo", "bar"})
        >>> _semi_input = "foo; bar"  # unsorted
        >>> _semi_expected = "bar;foo"  # serialized (sorted)
        >>> _config_instance._serialize_to_semi_str(None) == ""
        True
        >>> _semi_input != _norm_input
        True
        >>> _semi_input != _semi_expected
        True
        >>> _config_instance._serialize_to_semi_str(_norm_input) == _semi_expected
        True
        >>> _config_instance._serialize_to_semi_str(_norm_input) != _semi_input
        True
        >>> _semi_expected == _config_instance._serialize_to_semi_str(
        ...     _config_instance._normalize_to_set(_semi_input)
        ... )
        True
        >>>

        """
        if value is None:
            return ""
        return _serialize_to_semi_str(value)

    @classmethod
    def from_namespace(cls, ns: argparse.Namespace) -> "Configuration":
        """
        Safely construct a Configuration from an argparse.Namespace (or
        anything compatible with vars()).

        E.g.,

        >>> from argparse import Namespace as Namespace
        >>> import piplicenses.cli.pseudo_choices
        >>> from piplicenses.cli.pseudo_choices import (
        ...     FormatArg,
        ...     FromArg,
        ...     OrderArg,
        ... )
        >>> _base_namespace = Namespace(from_=FromArg.MIXED,
        ...     allow_only=set(),
        ...     allow_packages=set(),
        ...     fail_on=set(),
        ...     filter_code_page=None,
        ...     filter_strings=False,
        ...     format_=FormatArg.PLAIN,
        ...     global_files=None,
        ...     global_paths=None,
        ...     ignore_packages=set(),
        ...     include_from_system=False,
        ...     no_file_paths=False,
        ...     order=OrderArg.NAME,
        ...     output_file=None,
        ...     packages=set(),
        ...     partial_match=False,
        ...     python=None,
        ...     summary=False,
        ...     warn_on=set(),
        ...     with_attribution_files=False,
        ...     with_attribution_paths=None,
        ...     with_authors_files=False,
        ...     with_authors_paths=None,
        ...     with_authors=False,
        ...     with_description=False,
        ...     with_legacy_files=True,
        ...     with_legacy_paths=None,
        ...     with_license_file=False,
        ...     with_license_files=False,
        ...     with_license_paths=None,
        ...     with_licenses=True,
        ...     with_maintainers=False,
        ...     with_notice_file=False,
        ...     with_notice_files=False,
        ...     with_notice_paths=None,
        ...     with_notices=False,
        ...     with_other_files=False,
        ...     with_other_paths=None,
        ...     with_others=False,
        ...     with_urls=False,
        ...     without_versions=False,
        ... )
        >>> _base_namespace is not None
        True
        >>> _base_config = Configuration.from_namespace(_base_namespace)
        >>> _base_config is not None
        True
        >>>

        """
        # vars(ns) will contain all attributes argparse set.
        # We pass them into the dataclass constructor. Extra keys are expected to
        # match the dataclass fields; argparse sets only known dests from add_argument.
        return cls(**vars(ns))

    def to_namespace(self) -> argparse.Namespace:
        """
        Convert back to a plain argparse.Namespace (useful if some APIs still
        expect Namespace instances).

        E.g.,

        >>> import piplicenses.cli.pseudo_choices
        >>> from piplicenses.cli.pseudo_choices import (
        ...     FormatArg,
        ...     FromArg,
        ...     OrderArg,
        ... )
        >>> _base_config = Configuration(from_=FromArg.MIXED,
        ...     order=OrderArg.NAME,
        ...     format_=FormatArg.PLAIN,
        ...     summary=False,
        ...     include_from_system=False,
        ...     with_urls=False,
        ...     with_description=False,
        ...     with_license_file=False,
        ...     with_license_files=False,
        ...     with_authors=False,
        ...     with_maintainers=False,
        ...     with_notice_file=False,
        ...     with_license_paths=None,
        ...     no_file_paths=False,
        ...     with_notice_paths=None,
        ...     without_versions=False,
        ...     filter_strings=False,
        ...     partial_match=False,
        ...     output_file=None,
        ...     filter_code_page=None,
        ...     with_licenses=True,
        ...     with_others=False,
        ...     with_notices=False,
        ...     with_notice_files=False,
        ...     with_other_files=False,
        ...     with_other_paths=None,
        ...     with_authors_files=False,
        ...     with_authors_paths=None,
        ...     with_attribution_files=False,
        ...     with_attribution_paths=None,
        ...     with_legacy_files=True,
        ...     with_legacy_paths=None,
        ...     global_files=None,
        ...     global_paths=None,
        ...     fail_on=set(),
        ...     allow_only=set(),
        ...     ignore_packages=set(),
        ...     packages=set(),
        ...     warn_on=set(),
        ...     allow_packages=set(),
        ... )
        >>> _base_config is not None
        True
        >>>
        >>> _base_config.to_namespace() is not None
        True
        >>>

        """
        ns = argparse.Namespace()
        for k, v in vars(self).items():
            setattr(ns, k, v)
        return ns

    def __substitute_attr__(self, name: str) -> str:
        """
        Provide canonicalized attribute names for this implementation.

        Namely those DEPRECIATED in v6.0+:
           * with_license_file --> with_license_files
           * with_notice_file --> with_notice_files
           * no_license_path / without_license_paths ( --> not with_license_paths )
           * no_file_paths / without_file_paths ( --> not global_paths )
        """
        # only handle if given a string
        if not isinstance(name, str):
            raise AttributeError(name) from TypeError(name)  # noqa: TRY004 -- it's both

        _with_descriptions_map = [
            "with_description",
            "with_descriptions"
            if "6.1" in __version__
            else "with_description",
        ]

        _with_license_files_map = [
            "with_license_file",
            "with_license_files"
            if "6.1" in __version__
            else "with_license_file",
        ]

        _with_notice_files_map = [
            "with_notice_file",
            "with_notice_files",
        ]

        _without_license_paths_map = [
            "no_license_path",
            "without_license_paths",
        ]

        _without_file_paths_map = [
            "no_file_paths",
            "without_file_paths",
        ]

        _without_version_map = [
            "no_version",
            "without_version",
            "without_versions",
        ]

        _ignore_packages_map = [
            "ignore_package",
            "ignore_packages",
        ]

        _fail_on_map = [
            "fail_on_str",
            "fail_on",
        ]

        _allow_only_map = [
            "allow_only_str",
            "allow_only",
        ]

        # UNUSED
        # _dynamic_file_policy_map = [
        #     "_resolved_file_policy",
        #     "file_policy",
        # ]

        _with_license_cat_map = [
            "with_license",
            "with_licenses",
        ]

        _pre_processed_name: str = name.strip().lower()

        for _mapping in (
            _with_descriptions_map,
            _with_license_files_map,
            _with_notice_files_map,
            _without_license_paths_map,
            _without_file_paths_map,
            _without_version_map,
            _ignore_packages_map,
            _fail_on_map,
            _allow_only_map,
            _with_license_cat_map,
        ):
            if _pre_processed_name in _mapping:
                # Heuristic: warn if in any thru last alias (penultimate)
                if (
                    not "6.0" in __version__
                ) and _pre_processed_name in _mapping[:-2]:
                    warnings.warn(
                        "Configuration attributes have changed, e.g.,"
                        f" {name} to {_mapping[-1]}. See "
                        "[GHI-349](https://github.com/poetry-in-the-code/"
                        "pip-licenses/issues/349)",
                        stacklevel=2,
                    )
                return _mapping[-1]
        # Otherwise fall-through
        return name

    def __getattr__(self, name: str) -> Any:  # noqa: ANN401 -- Dynamically typed at runtime
        """
        Provide stable fallbacks for attributes that might be missing entirely.

        - Known boolean flags return False
        - Known sequence fields return empty set for the set-backed fields
        - Otherwise return None
        """
        # Avoid infinite recursion for special attribute lookups
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)

        booleans = {
            "summary",
            "include_from_system",
            "with_authors",
            "with_maintainers",
            "with_urls",
            "with_description"
            if "6.0." in __version__
            else "with_descriptions",
            "with_license_files",
            "with_notice_files",
            "with_other",
            "with_other_files",
            "with_legacy_files",
            "with_legacy_paths",
            "with_notice_paths",  # will change in v6.1 to be normalized
            # "with_other_paths",  # optional bool
            # "global_paths",  # optional bool
            "filter_strings",
            "partial_match",
            "without_versions",
        }
        inversions = {
            "with_license",  # True by default (rather inverse is False by default)
            # "with_notice",  # True by default (rather inverse is False by default)
            # "with_other",  # True by default (rather inverse is False by default)
            # "with_legacy",  # True by default (rather inverse is False by default)
            # "with_legacy_files",  # True by default (rather inverse is False by default)
            # optionals
            "with_license_paths",  # True by default (rather inverse is False by default)
            # "with_author_paths",  # True by default (rather inverse is False by default)
            # "with_attribution_paths",  # True by default (rather inverse is False by default)
        }
        if "6.0" in __version__:
            booleans.remove("with_notice_paths")
            inversions.add("with_notice_paths")

        sets = {
            "ignore_packages",
            "packages",
            "allow_packages",
            "warn_on",
            "fail_on",
            "allow_only",
        }

        _normalized_name = self.__substitute_attr__(name)

        if _normalized_name in booleans:
            return False
        if _normalized_name in inversions:
            return True
        if _normalized_name in sets:
            return set()
        # Generic fallback
        return None

    def apply(self, **kwargs: Any) -> "Configuration":
        for key, value in kwargs.items():
            if not hasattr(self, key):
                raise AttributeError(f"Unknown configuration key: {key}")
            setattr(self, key, value)
        return self.validate()

    # example implementation (should actually use _format_config types instead, etc.)
    def validate(self) -> "Configuration":
        """
        Currently a no-op.
        """
        return self

    # example helper (might not be actually needed after _format_config)
    @staticmethod
    def _read_tristate(obj: Any, *names: str) -> Union[bool, None]:  # noqa: ANN401 -- Dynamically typed at runtime
        for name in names:
            if not hasattr(obj, name):
                continue
            value = getattr(obj, name, None)
            if value is None:
                continue
            return bool(value)
        return None

    # example helper (might not be actually needed after _format_config)
    @staticmethod
    def _coalesce_bool(*values: Union[bool, None]) -> Union[bool, None]:
        for value in values:
            if value is not None:
                return value
        return None

    # convenience accessor/mutator for ignore_packages
    @property
    def ignore_packages_set(self) -> set[str]:
        return set(self.ignore_packages or set())

    @ignore_packages_set.setter
    def ignore_packages_set(self, value: Union[Iterable[str], None]) -> None:
        self.ignore_packages = self._normalize_to_set(value)

    @property
    def packages_set(self) -> set[str]:
        return set(self.packages or set())

    @packages_set.setter
    def packages_set(self, value: Union[Iterable[str], None]) -> None:
        self.packages = self._normalize_to_set(value)

    @property
    def allow_packages_set(self) -> set[str]:
        return set(self.allow_packages or set())

    @allow_packages_set.setter
    def allow_packages_set(self, value: Union[Iterable[str], None]) -> None:
        self.allow_packages = self._normalize_to_set(value)

    @property
    def allow_only_set(self) -> set[str]:
        return set(self.allow_only or set())

    @allow_only_set.setter
    def allow_only_set(self, value: Union[Iterable[str], None]) -> None:
        self.allow_only = self._normalize_to_set(value)

    @property
    def fail_on_set(self) -> set[str]:
        return set(self.fail_on or set())

    @fail_on_set.setter
    def fail_on_set(self, value: Union[Iterable[str], None]) -> None:
        self.fail_on = self._normalize_to_set(value)

    @property
    def without_license_paths(self) -> bool:
        return self.with_license_paths is False

    @without_license_paths.setter
    def without_license_paths(self, value: Union[bool, None]) -> None:
        self.with_license_paths = value is False

    @property
    def without_notice_paths(self) -> bool:
        return self.with_notice_paths is False

    @without_notice_paths.setter
    def without_notice_paths(self, value: Union[bool, None]) -> None:
        self.with_notice_paths = value is False

    @property
    def without_other_paths(self) -> bool:
        return self.with_other_paths is False

    @without_other_paths.setter
    def without_other_paths(self, value: Union[bool, None]) -> None:
        self.with_other_paths = value is False

    # added in v6.0
    @property  # type: ignore[no-redef]
    def without_file_paths(self) -> bool:
        """ADDED in v6.0; Same as no_file_paths.

        Previous to v6.0 there was no standardization of what are now:
        with/without prefixes.

        Convenience inverse of global_paths.
        """
        _result: bool
        if self.global_paths is False:
            _result = True
        elif self.global_paths is None:
            _result = False
        else:
            _result = False
        return _result

    # added in v6.0
    @without_file_paths.setter
    def without_file_paths(self, value: Union[bool, None]) -> None:
        """ADDED in v6.0; Same as no_file_paths.

        Previous to v6.0 there was no standardization of what are now:
        with/without prefixes.

        Convenience inverse of global_paths.
        """
        if value is True:
            self.global_paths = False
        elif value is None:
            self.global_paths = None
        else:
            self.global_paths = True

    if "6.1" in __version__:  # pragma: no cover
        # DEPRECIATED in v6.0; use without_* instead.
        @property  # type: ignore[no-redef]
        def no_version(self) -> bool:
            """DEPRECIATED in v6.1; use without_versions instead."""
            warnings.warn(
                "DEPRECIATED in v6.1; use without_versions instead. "
                "See [GHI-375](https://github.com/poetry-in-the-code/"
                "pip-licenses/issues/375)",
                stacklevel=2,
            )
            return self.without_versions

        # DEPRECIATED in v6.0; use without_* instead.
        @no_version.setter
        def no_version(self, value: Union[bool, None]) -> None:
            """DEPRECIATED in v6.1; use without_versions instead."""
            warnings.warn(
                "DEPRECIATED in v6.1; use without_versions instead. "
                "See [GHI-375](https://github.com/poetry-in-the-code/"
                "pip-licenses/issues/375)",
                stacklevel=2,
            )
            self.without_versions = value is True

        # DEPRECIATED in v6.0; use inverted global_paths instead.
        @property  # type: ignore[no-redef]
        def no_file_paths(self) -> bool:
            """DEPRECIATED in v6.1; use inverted global_paths instead."""
            warnings.warn(
                "DEPRECIATED in v6.1; use !global_paths instead. "
                "See [GHI-375](https://github.com/poetry-in-the-code/"
                "pip-licenses/issues/375)",
                stacklevel=2,
            )
            return not self.global_paths

        # DEPRECIATED in v6.0; use inverted global_paths instead.
        @no_file_paths.setter
        def no_file_paths(self, value: Union[bool, None]) -> None:
            """DEPRECIATED in v6.1; use inverted global_paths instead."""
            warnings.warn(
                "DEPRECIATED in v6.1; use !global_paths instead.",
                stacklevel=2,
            )
            if value is True:
                self.global_paths = False
            elif value is None:
                self.global_paths = None
            else:
                self.global_paths = True

        # DEPRECIATED in v6.0; use without_* instead.
        @property  # type: ignore[no-redef]
        def no_license_path(self) -> bool:
            """DEPRECIATED in v6.1; use without_license_paths instead."""
            warnings.warn(
                "DEPRECIATED in v6.1; use without_license_paths instead.",
                stacklevel=2,
            )
            return self.without_license_paths

        # DEPRECIATED in v6.0; use without_* instead.
        @no_license_path.setter
        def no_license_path(self, value: Union[bool, None]) -> None:
            """DEPRECIATED in v6.1; use without_license_paths instead."""
            warnings.warn(
                "DEPRECIATED in v6.1; use without_license_paths instead.",
                stacklevel=2,
            )
            self.without_license_paths = value is True

        # DEPRECIATED in v6.0; use without_* instead.
        @property  # type: ignore[no-redef]
        def with_description(self) -> bool:
            """DEPRECIATED in v6.1; use with_descriptions instead."""
            warnings.warn(
                "DEPRECIATED in v6.1; use with_descriptions instead.",
                stacklevel=2,
            )
            return self.with_descriptions

        # DEPRECIATED in v6.0; use without_* instead.
        @with_description.setter
        def with_description(self, value: Union[bool, None]) -> None:
            """DEPRECIATED in v6.1; use with_descriptions instead."""
            warnings.warn(
                "DEPRECIATED in v6.1; use with_descriptions instead.",
                stacklevel=2,
            )
            self.with_descriptions = value is True

        # DEPRECIATED in v6.0; use with_*s instead.
        @property  # type: ignore[no-redef]
        def with_notice_file(self) -> bool:
            """DEPRECIATED in v6.1; use with_notice_files instead."""
            warnings.warn(
                "DEPRECIATED in v6.1; use with_notice_files instead.",
                stacklevel=2,
            )
            return self.with_notice_files

        # DEPRECIATED in v6.0; use with_*s instead.
        @with_notice_file.setter
        def with_notice_file(self, value: Union[bool, None]) -> None:
            """DEPRECIATED in v6.1; use with_notice_files instead."""
            warnings.warn(
                "DEPRECIATED in v6.1; use with_notice_files instead.",
                stacklevel=2,
            )
            self.with_notice_files = value is True

        # DEPRECIATED in v6.0; use with_*s instead.
        @property  # type: ignore[no-redef]
        def with_license_file(self) -> bool:
            """DEPRECIATED in v6.1; use with_license_files instead."""
            warnings.warn(
                "DEPRECIATED in v6.1; use with_license_files instead.",
                stacklevel=2,
            )
            return self.with_license_files

        # DEPRECIATED in v6.0; use with_*s instead.
        @with_license_file.setter
        def with_license_file(self, value: Union[bool, None]) -> None:
            """DEPRECIATED in v6.1; use with_license_files instead."""
            warnings.warn(
                "DEPRECIATED in v6.1; use with_license_files instead.",
                stacklevel=2,
            )
            self.with_license_files = value is True

    elif "6.0" in __version__:
        # DEPRECIATED in v6.0.1; use allow_only instead.
        @property
        def allow_only_str(self) -> str:
            if "6.0.0" not in __version__:  # pragma: no cover
                # e.g., target 6.0.1
                import warnings

                warnings.warn(
                    "WILL BE DEPRECIATED in v6.1; use allow_only instead. "
                    "This will be an error in the future. See "
                    "[GHI-349](https://github.com/poetry-in-the-code/"
                    "pip-licenses/issues/349)",
                    stacklevel=2,
                )
            return self._serialize_to_semi_str(self.allow_only or None)

        # DEPRECIATED in v6.0.1; use allow_only instead.
        @allow_only_str.setter
        def allow_only_str(
            self, value: Union[Iterable[str], str, None]
        ) -> None:
            if "6.0.0" not in __version__:  # pragma: no cover
                # e.g., target 6.0.1
                import warnings

                warnings.warn(
                    "WILL BE DEPRECIATED in v6.1; use allow_only instead. "
                    "This will be an error in the future. See "
                    "[GHI-349](https://github.com/poetry-in-the-code/"
                    "pip-licenses/issues/349)",
                    stacklevel=2,
                )
            self.allow_only = self._normalize_to_set(value)

        # DEPRECIATED in v6.0.1; use fail_on instead.
        @property
        def fail_on_str(self) -> str:
            if "6.0.0" not in __version__:  # pragma: no cover
                # e.g., target 6.0.1
                import warnings

                warnings.warn(
                    "WILL BE DEPRECIATED in v6.1; use fail_on instead. "
                    "This will be an error in the future. See "
                    "[GHI-349](https://github.com/poetry-in-the-code/"
                    "pip-licenses/issues/349)",
                    stacklevel=2,
                )
            return self._serialize_to_semi_str(self.fail_on or None)

        # DEPRECIATED in v6.0.1; use fail_on instead.
        @fail_on_str.setter
        def fail_on_str(self, value: Union[Iterable[str], str, None]) -> None:
            if "6.0.0" not in __version__:  # pragma: no cover
                # e.g., target 6.0.1
                import warnings

                warnings.warn(
                    "WILL BE DEPRECIATED in v6.1; use fail_on instead. "
                    "This will be an error in the future. See "
                    "[GHI-349](https://github.com/poetry-in-the-code/"
                    "pip-licenses/issues/349)",
                    stacklevel=2,
                )
            self.fail_on = self._normalize_to_set(value)

        @property  # type: ignore[no-redef]
        def no_version(self) -> bool:
            """DEPRECIATED in v6.1; use without_versions instead."""
            import warnings

            warnings.warn(
                "WILL BE DEPRECIATED in v6.1; use without_versions instead. "
                "This will be an error in the future. See "
                "[GHI-349](https://github.com/poetry-in-the-code/"
                "pip-licenses/issues/349)",
                stacklevel=2,
            )
            return self.without_versions

        # DEPRECIATED in v6.0; use without_* instead.
        @no_version.setter
        def no_version(self, value: Union[bool, None]) -> None:
            """DEPRECIATED in v6.1; use without_versions instead."""
            import warnings

            warnings.warn(
                "WILL BE DEPRECIATED in v6.1; use without_versions instead. "
                "This will be an error in the future. See "
                "[GHI-349](https://github.com/"
                "poetry-in-the-code/pip-licenses/issues/349)",
                stacklevel=2,
            )
            self.without_versions = value is True

        # DEPRECIATED in v6.0; use include_from_system instead.
        @property  # type: ignore[no-redef]
        def with_system(self) -> bool:
            """DEPRECIATED in v6.0; use include_from_system instead."""
            import warnings

            warnings.warn(
                "DEPRECIATED in v6.0; use include_from_system instead. "
                "This will be an error in the future. See "
                "[GHI-349](https://github.com/"
                "poetry-in-the-code/pip-licenses/issues/349)",
                stacklevel=2,
            )
            return self.include_from_system

        # DEPRECIATED in v6.0; use include_from_system instead.
        @with_system.setter
        def with_system(self, value: Union[bool, None]) -> None:
            """DEPRECIATED in v6.0; use include_from_system instead."""
            import warnings

            warnings.warn(
                "DEPRECIATED in v6.0; use include_from_system instead. "
                "This will be an error in the future. See "
                "[GHI-349](https://github.com/"
                "poetry-in-the-code/pip-licenses/issues/349)",
                stacklevel=2,
            )
            self.include_from_system = value is True

        @property  # type: ignore[no-redef]
        def no_file_paths(self) -> bool:
            """DEPRECIATED in v6.1; use without_versions instead.

            Previous to v6.0 there was no standardization of what are now:
            with/without prefixes.

            This will be an error in the future.
            """
            return self.without_file_paths

        # DEPRECIATED in v6.0; use without_file_paths instead.
        @no_file_paths.setter
        def no_file_paths(self, value: Union[bool, None]) -> None:
            """DEPRECIATED in v6.1; use without_versions instead.

            Previous to v6.0 there was no standardization of what are now:
            with/without prefixes.

            This will be an error in the future.
            """
            self.without_file_paths = value is True

        # changed in v6.0
        @property  # type: ignore[no-redef]
        def no_license_path(self) -> bool:
            """DEPRECIATED in v6.0; use without_license_paths instead

            Previous to v6.0 there was no standardization of what are now:
            with/without prefixes.
            """
            return self.with_license_paths is False

        # changed in v6.0
        @no_license_path.setter
        def no_license_path(self, value: Union[bool, None]) -> None:
            """DEPRECIATED in v6.0; use without_license_paths instead.

            Previous to v6.0 there was no standardization of what are now:
            with/without prefixes.
            """
            if value:
                self.with_license_paths = False

        # added in v6.0
        @property  # type: ignore[no-redef]
        def with_descriptions(self) -> bool:
            """ADDED in v6.0; Same as with_description.

            Previous to v6.0 there was no standardization of what are now:
            with/without prefixes.
            """
            return self.with_description

        # added in v6.0
        @with_descriptions.setter
        def with_descriptions(self, value: Union[bool, None]) -> None:
            """ADDED in v6.0; Same as with_description.

            Previous to v6.0 there was no standardization of what are now:
            with/without prefixes.
            """
            self.with_description = value is True


CustomNamespace = Configuration
"""DEPRECIATED in v6.0; use piplicenses.cli.config.Configuration instead."""


__all__ = [
    """Configuration""",
    """CustomNamespace""",  # DEPRECIATED in v6.0+
]
