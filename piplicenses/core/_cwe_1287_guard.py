# vim:fenc=utf-8 ff=unix ft=python ts=4 sw=4 sts=4 si et

# pip-licenses.core._cwe_1287_guard
#
# MIT License
#
# Copyright (c) 2026-2027 Mr. Walls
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

# ruff: file-ignore[ANN401,]

"""Utilities for CWE-1287 guard decorators.

Not part of any public API. Most of these helpers are not part of any API.
The only internal API from this is `validate_cwe_1287_args`.
See [CWE-1287](https://cwe.mitre.org/data/definitions/1287.html).
See [GHI-492](https://github.com/poetry-in-the-code/pip-licenses/issues/492).

"""

from functools import wraps
from inspect import Parameter, signature
from typing import Any, Callable, TypeVar, cast

# See https://github.com/poetry-in-the-code/pip-licenses/issues/360
F = TypeVar("F", bound=Callable[..., Any])


def _raise_cwe_1287_argument(name: str) -> None:
    """Raise the validation error for a falsey argument.

    This helper does not test a value itself. Callers should invoke it only
    after testing the value, so an object's truthiness is evaluated once.

    Not part of any public API.

    Args:
        name: A diagnostic label used in the error message.

    E.g.,

        >>> _raise_cwe_1287_argument(name="req_param_name")
        Traceback (most recent call last):
        ...
        ValueError: [CWE-1287] argument 'req_param_name' may not be falsey.
        >>>

    """
    raise ValueError(
        f"[CWE-1287] argument {name!r} may not be falsey."
    ) from None


def _raise_on_cwe_1287(value: Any, name: str = "value") -> None:
    """Raise `ValueError` if `value` is falsey.

    Not part of any public API.

    Args:
        value: The value to test. Its truthiness is evaluated once.
        name: A diagnostic label used in the error message.

    Raises:
        ValueError: If `value` is falsey. The exception is raised without
            chaining an underlying exception.

    E.g.,

        >>> def demo(required_value: str) -> bool:
        ...     _raise_on_cwe_1287(
        ...         value=required_value,
        ...         name="required_value"
        ...     )
        ...     return True
        >>> demo("input")
        True
        >>> demo("")
        Traceback (most recent call last):
        ...
        ValueError: [CWE-1287] argument 'required_value' may not be falsey.
        >>> demo("")
        Traceback (most recent call last):
        ...
        ValueError: [CWE-1287] argument 'required_value' may not be falsey.
        >>>

    """
    if not value:
        _raise_cwe_1287_argument(name)


def validate_cwe_1287_args(func: F) -> F:
    """Decorate a function to reject falsey explicitly supplied arguments.

    Each supplied positional or keyword parameter is checked. For variadic
    parameters, each value in `*args` and each value in `**kwargs` is
    checked individually. The parameter name, and the item's index or key
    for variadic parameters, is included in the `ValueError` diagnostic.

    Omitted parameters are not checked, even if their default values are
    falsey. Normal Python argument-binding errors are raised before
    validation. The wrapped function is called only if validation succeeds.

    Args:
        func: The callable to decorate. It must support signature
            introspection via `inspect.signature`.

    Returns:
        The decorated callable, with its original metadata preserved by
        `functools.wraps`.

    Raises:
        ValueError: If a supplied argument value is falsey.
        TypeError: If the call does not satisfy the function's signature.

    E.g.,

        >>> @validate_cwe_1287_args
        ... def process(data: str, *, mode: str) -> bool:
        ...     return True
        >>> process("input", mode="fast")
        True
        >>> process("", mode="fast")
        Traceback (most recent call last):
        ...
        ValueError: [CWE-1287] argument 'data' may not be falsey.
        >>>

        >>> @validate_cwe_1287_args
        ... def complex_demo(data: str, extra_data: str, *, mode: str) -> bool:
        ...     return True
        >>> complex_demo("hello", " world", mode="complex")
        True
        >>> complex_demo("partial", None, mode="complex")
        Traceback (most recent call last):
        ...
        ValueError: [CWE-1287] argument 'extra_data' may not be falsey.
        >>>

        >>> @validate_cwe_1287_args
        ... def defaults(value="fallback", *, enabled=True):
        ...     return value, enabled
        >>> defaults()
        ('fallback', True)
        >>> defaults(enabled=False)
        Traceback (most recent call last):
        ...
        ValueError: [CWE-1287] argument 'enabled' may not be falsey.

        >>> @validate_cwe_1287_args
        ... def collect(first, *items, option="default", **extras):
        ...     return first, items, option, extras
        >>> collect("start")
        ('start', (), 'default', {})
        >>> collect("start", "one", "two", option="fast", color="blue")
        ('start', ('one', 'two'), 'fast', {'color': 'blue'})
        >>> collect("start", "")
        Traceback (most recent call last):
        ...
        ValueError: [CWE-1287] argument 'items[0]' may not be falsey.
        >>> collect("start", "one", second=None)
        Traceback (most recent call last):
        ...
        ValueError: [CWE-1287] argument "extras['second']" may not be falsey.

        >>> @validate_cwe_1287_args
        ... def no_arguments():
        ...     return "called"
        >>> no_arguments()
        'called'
        >>> no_arguments(unexpected=True)
        Traceback (most recent call last):
        ...
        TypeError: ...

        >>> @validate_cwe_1287_args
        ... def requires_two(first, second):
        ...     return first, second
        >>> requires_two("only-one")
        Traceback (most recent call last):
        ...
        TypeError: ...
        >>> requires_two("one", "two", "extra")
        Traceback (most recent call last):
        ...
        TypeError: ...

    """
    # Inspect once at decoration time rather than on every function call.
    sig = signature(func)

    # Cache the variadic parameter names. This avoids looking up each
    # parameter's kind in sig.parameters for every call.
    var_positional_name = None
    var_keyword_name = None

    for parameter in sig.parameters.values():
        if parameter.kind is Parameter.VAR_POSITIONAL:
            var_positional_name = parameter.name
        elif parameter.kind is Parameter.VAR_KEYWORD:
            var_keyword_name = parameter.name

    @wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        """Bind and validate this call before invoking the wrapped function."""
        # Use Signature.bind so Python's normal argument-binding rules and
        # TypeError behavior are preserved.
        bound = sig.bind(*args, **kwargs)
        for name, value in bound.arguments.items():
            if name == var_positional_name:
                # Check each *args item and build its diagnostic label only
                # if that item is falsey.
                for index, item in enumerate(value):
                    if not item:
                        _raise_cwe_1287_argument(f"{name}[{index}]")
            elif name == var_keyword_name:
                # Check each **kwargs value; the key identifies the argument.
                for key, item in value.items():
                    if not item:
                        _raise_cwe_1287_argument(f"{name}[{key!r}]")
            else:
                # A regular parameter is reported by its parameter name.
                _raise_on_cwe_1287(value, name)
        # Validation succeeded; preserve the original call's arguments.
        return func(*args, **kwargs)

    return cast(F, wrapper)  # keep mypy happy


__all__ = [
    """validate_cwe_1287_args""",
]
