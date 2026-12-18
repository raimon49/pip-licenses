# How to contribute

## Design policy

The design policy of `pip-licenses` is as follows.

* Try to adhere to [S.O.L.I.D.](https://en.wikipedia.org/wiki/SOLID) principles

### Key Components

```mermaid
block-beta
  columns 3
  in(["in"])
  space
  out(["out"])
  block:cli["piplicenses.cli"]
    config
    pseudoChoices
  end
  block:core["piplicenses.core"]
   space
  end
  block:output["piplicenses.output"]
    json
    csv
    plainVertical
  end
  cli --> core
  core --> output
```

* Key Components by focus:
  * `piplicense.cli.*` -- Focus on the command-line input/parsing interface
  * `piplicenses.core.*` -- Focus only on gathering/auditing license information from Python packages installed in user's environment.
  * `piplicenses.output.*` -- Focus only on outputting license information of Python packages installed in user's environment.
  * `piplicenses.__init__.py` -- Focus only on imports and publishing an A.P.I.

### Compatibility

* Support Python 3.9 and later.
* External packages that depend on runtime are [prettytable](https://pypi.org/project/prettytable/) and [tomli](https://pypi.org/project/tomli/) only.
    * Expect to be able to use [importlib\_metadata](https://importlib_metadata.readthedocs.io/) APIs in `piplicenses.core`.
* Use builtins (e.g., `os`/`Paths`/`sys`/`io`/etc.) to avoid OS incompatibilities when needed.

## Setup

1. Fork this repository on your GitHub account.
2. Create a branch to represent changes.
    * Branch name does **NOT** need `feature/` prefix. Because git-flow is configured differently for maintainers.
3. Create a new venv environment and Install package for development via `make setup` .
    * Dependencies are managed by [PEP-735 groups](https://packaging.python.org/en/latest/specifications/dependency-groups/#dependency-groups).
    * If you want to add dependency packages for development, edit [the correct entry in pyproject.toml](https://github.com/poetry-in-the-code/pip-licenses/blob/next/pyproject.toml) file and re-run `make un-setup; make setup` .
    * If you want to install the code under development, run `make local-install` .
    * If you want to test the code under development before pushing, run `make local-ci-check`

## Implementation and testing

* `pip-licenses` always measures code coverage for code quality. If you implement a new feature, please also write new unit tests in `tests/` (caveat: historically these have gone in [test\_piplicenses.py](https://github.com/poetry-in-the-code/pip-licenses/blob/master/test_piplicenses.py).
    * Tests can be run directly with `make test` (or as mentioned, `make local-ci-check` for end-to-end).
* Code conventions follow the [PEP 8](https://www.python.org/dev/peps/pep-0008/).
    * You can lint the code by running `make lint` .
    * You can try automated formatting the code by running `make update-style` .
      (This automation may not always be successful, and my still fail to pass linting.)
* Send pull request to "next" branch. Maintainer(s) may adjust PRs to the appropriate development branch as relevant.

## Maintaining README examples

> [!CAUTION]
> ### Security notice: running example automation
>
> The scripts under `docs/examples/` and `docs/scripts/` are executable code.
> For example, generating an example may run `./docs/scripts/gen_output.sh`,
> which in turn invokes other project tooling. Running these scripts can
> execute shell commands and Python code, modify files, and use your
> network connection. As with any code, their behavior may change as the
> repository changes.
>
> [Full GHI-373 Advisory](https://github.com/poetry-in-the-code/pip-licenses/issues/373#issuecomment-7569878958)
>
> These examples are provided to demonstrate project usage, not as a security sandbox.
> Review and assess the commands and dependencies before running them.

The example scripts check the resolved Python interpreter path, even inside a
virtual environment. Use a system interpreter under `/usr` or `/opt`, or a
Homebrew Python framework installation.

Run the example generator from the repository root. Pass the example number,
topic, and, if needed to select a single script, its name suffix. For example,
regenerate the basic usage example with:

```bash
bash docs/scripts/gen_output.sh 01 basic usage
```

The generator writes a raw `.txt` transcript and a formatted `.md` snippet
next to the example script. Review the snippet before using it to update
`README.md`. Some scripts demonstrate options that aren't shown in the README.
Use a separate checkout if you need to keep your development environment,
because the generator cleans up the checkout's virtual environment.

Run the example checks on their own with the local package and example
dependencies installed:

```bash
make setup-testing setup-examples
source "venv/$(basename "$(git rev-parse --show-toplevel)")/bin/activate"
python -m unittest tests.test_readme_examples -v
```

## Security policy

If you find a significant vulnerability, or evidence of one, please report it privately.

* We prefer that you use the
[GitHub mechanism for privately reporting a vulnerability](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing/privately-reporting-a-security-vulnerability#privately-reporting-a-security-vulnerability).
Under the
[main repository's security tab](https://github.com/poetry-in-the-code/pip-licenses/security), click
"Report a vulnerability" to open the advisory form.
