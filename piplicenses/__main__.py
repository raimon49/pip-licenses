#!/usr/bin/env python
# vim:fenc=utf-8 ff=unix ft=python ts=4 sw=4 sts=4 si et

# pip-licenses.__main__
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
piplicenses.__main__

The main entry-point to pip-licenses.

Usage to be documented. See the README.md for now.

"""

from typing import (
    Any,  # See https://github.com/poetry-in-the-code/pip-licenses/issues/360
)

from . import (
    __pkgname__,
    __summary__,
    __version__,
)
from .cli import (
    Configuration,
    create_parser,
    sys,  # just need sys.stderr and sys.argv
)
from .cli._argparse_bridge import argparse  # just need argparse.Namespace
from .output import (
    create_output_string,
    create_warn_string,
    save_if_needs,
)

# placeholder for other main entry point stuff E.g.,
# __module__ = "pip-licenses"

# --- normalize overrides into dict ---


def add_overrides(
    input_dict: dict[str, Any],
    obj: Any,  # noqa: ANN401 -- Dynamically typed at runtime
) -> dict[str, Any]:
    """Normalize overrides into dict.

    BETA: SUBJECT TO SUDDEN CHANGE. Utility to help override configurations
    when invoking `main`.

    TBD: This could allow use-cases like wrapping and extending pip-licenses.
    Still unclear if this is actually useful yet.
    See [GHI 81](https://github.com/poetry-in-the-code/pip-licenses/issues/81).

    Arguments:
     - input_dict: dict -- Optional input dictionary to override
                           (e.g., from previous calls).
     - obj -- The overrides, can be a namespace.

    Returns:
        dict: a dictionary of the overrides.
    """
    _override_dict: dict[str, Any] = input_dict or {}
    if obj is None:
        return _override_dict
    if isinstance(obj, dict):
        _override_dict.update(obj)
    elif isinstance(obj, argparse.Namespace):
        _override_dict.update(vars(obj))
    else:
        # object with attributes
        _override_dict.update(vars(obj))
    return _override_dict


def main(*args: Any, **kwargs: Any) -> int:
    """Run pip-licenses and return its exit status.

    The main function of `pip-licenses`. Typically just invoked with no
    arguments.

    By default, command-line arguments are read from `sys.argv[1:]`.

    Experimentally,
    The function also supports passing an argument list directly, adding extra
    command-line flags, and supplying configuration overrides.
    See [GHI 81](https://github.com/poetry-in-the-code/pip-licenses/issues/81).

    Supported call styles:
      * `main()`                           -> CLI argv (default; stable)
      * `main(argv=[...])`                 -> CLI argv override (split command-line arguments)
      * `main(flags=[...])`                -> extra argv tokens (dashed flags)
      * `main(overrides={...})`            -> merge overrides (over CLI/flags)
      * `main(**values)`                   -> treated as overrides too (configuration dict-like)
    Also supports (mix & match):
      * main(["--from", "meta", ...])      -> argv passed positionally

    The `argv`, `flags`, and `overrides` keyword arguments are reserved
    for these specific purposes and are removed before remaining keyword
    arguments are interpreted as configuration overrides. Positional
    arguments are accepted only as a single list or tuple when `argv` is
    not also provided.

    However, this implementation remains experimental when passing arguments
    at this time.

    Configuration precedence
    ------------------------
    Values are combined in this order, from lowest to highest precedence:

    1. Parsed command-line arguments, including any appended `flags`.
    2. Values from `overrides`.
    3. Remaining keyword arguments.

    The merged values are passed to `Configuration`. This function does not
    currently perform a separate validation pass on the overrides before
    constructing that configuration. Said another way: The internal behavior
    of overrides is inherently undefined at this time.

    Output and exit status
    ----------------------
    The output is generated using the merged configuration and saved when an
    output file is configured. If generation completes successfully, the
    output is printed to standard output. Any warnings are printed to
    standard error.

    Returns:
        `0` when no warning string is produced. If warnings are produced,
        returns `0` when `__version__` contains `"6.0."` and `2`
        otherwise. (e.g., Warning behavior is expected to change in v6.1+)

    Raises:
        TypeError: If positional arguments do not match the supported
            positional form.
        SystemExit: If argument parsing or output generation terminates the
            process. Positive exit codes raised during output generation are
            re-raised with an error message and exit code; non-positive codes
            are re-raised as the corresponding exit code.

    Examples (Documentation WIP):
        Run with the current process arguments:

            main()

        Parse an explicit argument list:

            main(argv=["--from", "meta"])

        Append flags to the current process arguments:

            main(flags=["--format", "markdown"])

        Override parsed configuration values:

            main(argv=["--format", "plain"], overrides={"format": "json"})

        Pass an argument list positionally:

            main(["--from", "meta"])
    """
    argv = kwargs.pop("argv", None)
    flags = kwargs.pop("flags", None)
    overrides = kwargs.pop("overrides", None)

    # If first positional arg looks like argv list/tuple of strings, accept it.
    if args:
        # simplest/most predictable: only allow a single positional argv-like argument
        if (
            argv is None
            and len(args) == 1
            and isinstance(args[0], (list, tuple))
        ):
            argv = list(args[0])
        else:
            raise TypeError(
                "main(*args, **kwargs) only supports: "
                "main(), main(argv=[...]), main(flags=[...]), main(overrides=...), "
                "or main([...]) as a single positional argv argument."
            ) from None

    if argv is None:
        argv = sys.argv[1:]  # mimic original pre-v6.0 behavior
        # (heuristic assumption that __name__ is sys.argv[0])

    if flags:
        argv = list(argv) + list(flags)
    parser = create_parser()
    cli_args = parser.parse_args(args=argv)

    # BETA: handle v6.0+ overrides
    overrides_parsed_as_dict: dict[str, Any] = {}
    if overrides:
        overrides_parsed_as_dict = add_overrides(
            overrides_parsed_as_dict, overrides
        )
    # any remaining kwargs are also treated as overrides
    overrides_parsed_as_dict.update(kwargs)

    # TODO: validate overrides

    # merge (CLI first, then overrides win)
    merged = dict(vars(cli_args))
    merged.update(overrides_parsed_as_dict)

    # TODO: re-validate merged
    _config: Configuration = Configuration(**merged)

    exit_code: int = 0
    try:
        output_string = create_output_string(_config)

        output_file = (
            str(_config.output_file) if _config.output_file else None
        )  # normalize as string -- https://github.com/poetry-in-the-code/pip-licenses/issues/389
        save_if_needs(output_file, output_string)

        # prior to v6.0.0b7 this exception was an actual sys.exit(int) call,
        # but as part of GHI-316 all sys.exit(int) calls were refactored
        # to raise SystemExit exceptions that can be caught and handled
        # eventually
    except SystemExit as _abort:
        exit_code = _abort.code if isinstance(_abort.code, int) else 1
        err_msg: str = (
            next((s for s in _abort.args if isinstance(s, str)), "")
            or f"{_abort.args}"  # e.g., if default or None then describe
        )
        ext_code: int = next((i for i in _abort.args if isinstance(i, int)), 0)
        if isinstance(ext_code, int):
            exit_code = ext_code
        # The rest of this condition is defensive: But may not actually be needed.
        elif ext_code is None:  # pragma: no cover
            exit_code = 0
        else:  # pragma: no cover
            exit_code = 1
        if exit_code > 0:
            _fallback: str = "Unspecified failure. (ref: Regression-ghi-389)"
            raise SystemExit(
                err_msg or _fallback,  # type: ignore[attr-defined]
                exit_code,
            ) from _abort
            # GHI: 389 -- instead of just `raise` which loses some details
        else:
            raise SystemExit(exit_code) from None  # mimic pre-v6.0 behavior

    if exit_code < 1:
        print(output_string)
    # TODO: use warnings
    # TODO: define exit_code value(s?) for warnings (2 is arbitrary)
    warn_string = create_warn_string(_config)
    if warn_string:
        print(warn_string, file=sys.stderr)
        return 0 if "6.0." in __version__ else 2
    return 0


__all__ = [
    #    """__doc__""",
    #    """__file__""",
    #    """__loader__""",
    #    """__name__""",
    #    """__package__""",
    #    """__path__""",
    """__pkgname__""",
    #    """__spec__""",
    """__summary__""",
    """__version__""",
    """main""",
]


if __name__ == "__main__":  # pragma: no cover
    main()
