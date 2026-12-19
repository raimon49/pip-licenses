## CHANGELOG

### 6.0.3

* Improved `--summary` output: keep the columns in `Count`, `License` order, so the header matches the rows in every output format, see PR #495 & PR #504
* Fixes regression: Fall back to searching the package files for license texts when no `License-File` is declared, see GHI #469

### 6.0.2

* Discovered and fixed for CWE-22 when handling malicious RECORD metadata while searching for licenses, see PR #484
* Fixed regression: Fix for disruptive regression in output not selecting compatibility fields
* Improved readability and test coverage of help text slightly
* Added Initial contributor notes on new example automation, resolving GHI #479
* improved handling of multiple authors in output
* Other minor project upkeep (version bump, etc.)

### 6.0.1

* Fixes regression: Keep the order of multiple licenses stable in the output, see PR #464
* Other minor project upkeep (improved stability for CodeQL scanning, etc.)

### 6.0.0

* Added a JSON Schema for v6 output (WIP)
* Improved support of multiple file-paths for HTML resolving GHI #239
* Implemented support of file-paths for most formats
* Improved handling of multiple license files in a single package
* Works-around empty-wheel builds, resolving GHI #384
  * Implements basic non-empty verification for build logic, closing GHI #265
* Warn on stderr when no packages are found, closing GHI #426
* Fix for regression bug around zealously strict matching of `--allow-only`, resolving GHI #364
* Back-ported some improved `--filter-string` behavior from kiriseu's fork
* Added `--warn-on` to report matching package licenses to stderr without failing (supports `--partial-match`), closing GHI #411
* Improved v6 flag migration and compatibility for file/path-related CLI options
* Normalized toggle handling and output-field logic for license, notice, and other file paths
* Improved config parsing for allow/fail and legacy serialized values
* Improved support for more flexible argument/config parsing of allow/fail inputs
* Implemented new flags (WIP GHI #242)
  * `--no-file-paths` and related forms are migrating to the standardized `without-*` configuration
  * normalized `--with` versus `--without` flag style
* Added `--without-authors` to complement `--with-authors`
* Added `--without-maintainers` to complement `--with-maintainers`
* Added `--without-urls` to complement `--with-urls`
* Added `--without-descriptions` to complement `--with-descriptions`
* ~Added `--with-version` to complement `--without-version`~
* Added `--with-versions` to complement `--without-versions` (note: _superseding `--with-version` from earlier betas_)
  * `--no-version` is deprecated in favor of `--without-versions`.
* Added `--simple-match` to complement `--partial-match`
* Replaced `--with-system` with `--include-system` & `--ignore-system`
* Added new CLI short options for `--fail-on` (`-F`) and `--allow-only` (`-A`).
* Compatibility for python v3.15.2+ (v3.15.0-3.15.1 are incompatible and will remain unsupported)
* Alignment with [PEP-749](https://peps.python.org/pep-0749) and deprecated use of `typing.TYPE_CHECKING` conditions
* Some Alignment with [PEP-589](https://peps.python.org/pep-0589) (WIP)
* Improved stability of internal API, to pave the way for an up-coming public API
* Refactored most of the codebase to be more modular, closing GHI #316
  * Resolved various new & related, test-coverage gaps closing GHI #365 & GHI #366
* Resolved import regressions, closing GHI #379
* Fixed `normalize_version` dropping implicit post-release numbers, closing GHI #439
* Fixed priority logic regression from v5.5.x that lead to non-determinant ordering of multiple-source results, (WIP GHI #309), and possibly resolving? (GHI #330 - needs new testing)
  * Fixed the `--from=all` flag
* Added a initial public JSON Schema describing pip-licenses v6 JSON output.
* Removed `setuptools` and `wheel` from the built-in system-package list.
* Aligned project with [PEP-735](https://peps.python.org/pep-0735) (no-longer mislabels groups as extras)
  * Removed Dependabot lockfile handling for the root development environment.
  * Updated development dependencies and packaging metadata
* Updated GitHub Actions dependency installation and reduced unnecessary token permissions.
* Improved release providence log transparency
* Improved Dockerfile
  * Prototyped building docker-image in CI/CD, resolving GHI #387
* Started to improve examples in documentation through reproducible automation, closing GHI #354.
  * Added some new tooling to support new automations.
  * Reconfigured build to exclude much of the new developer automation (to keep distribution clean)
* Updated various portions of the README document, closing GHI #328
* Bumped automated examples
* Fixed multiple typographical errors
* Expanded documentation and example reproducibility checks.
* Implemented migration warnings to aid new feature adoption.
* Added extensive stdlib `unittest` coverage for migration compatibility and new features.
* Fixed multiple regressions in tests due to recent version bumps, closing GHI #337 & GHI #338
* Updated testing in CI to resolve python3.9 coverage regressions
* Various small improvements to test-code (GHI #423 test coverage, etc.)
* Updated existing license and package tests for the modern python environment.
* Fixed multiple possible security vulnerability:
  * [CVE-2026-102937 env-side-channel](https://github.com/advisories/GHSA-x78j-v8h9-3j2q) via improved environment sanitation.
  * [CWE-295 (from pypi-publish)](https://github.com/advisories/GHSA-5xjx-3w67-w9x9) via PR #430
* Resolved/Reviewed multiple false positives including:
  * [CVE-2026-4539 reDoS](https://github.com/advisories/GHSA-5239-wwwm-4pmq)
  * [CVE-2026-44432 Leak](https://github.com/advisories/GHSA-mf9v-mfxr-j63j)
  * [CVE-2026-44431](https://github.com/advisories/GHSA-qccp-gfcp-xxvc)
* Resolved/Reviewed multiple false positives including:
  * [CVE-2026-59890 normalization-collision](https://github.com/advisories/GHSA-h35f-9h28-mq5c)
  * [CWE-295 emSign-compromise](https://github.com/advisories/GHSA-6q48-6c7w-9gw2)
  * [CVE-2026-97687 SSL-Spoof](https://github.com/advisories/GHSA-8988-9cw3-xx77)
  * [CVE-2026-102930 venv-mitm](https://github.com/advisories/GHSA-94p9-xgh2-xp45)
  * [CVE-2026-102925 venv-reuse](https://github.com/advisories/GHSA-p58f-9548-mpm2)
  * [CVE-2026-102938 CRLF-injection](https://github.com/advisories/GHSA-9h9j-4vrj-gf7g)

### 5.5.5

* Updated cc lines and officially made note of change in maintainers

### 5.5.4

* Expanded typing annotations through-out codebase
* Configured `prek`/`pre-commit` for CI linting and local developer workflows
* Additional configuration following v5.5.2's migration of linters
  * Fine tune ruff to enforce typing and black style opinions (Code style remains PEP-8 aligned)
  * Cleanup/gitignore for ruff
* Fixed a typo in previous changelog

### 5.5.3

* Aligned parsing logic with [PEP 753](https://peps.python.org/pep-0753/)
* Refactored to better leverage f-strings to improve performance slightly
* Fixed various warnings in tests
* Got rid of historical Python 3.5 left-overs

### 5.5.2

* Added support for multi-line allow-only and fail-on arguments
  * Relaxed parsing of most whitespace around semicolon delimiter
* Added simple `SECURITY.md` policy document
* Fixed a duplication behavior in output when a package was found at multiple paths (e.g., symlinks)
* Fixed issue where lowercase license filenames were ignored
* Improved project `Makefile` stability for developers
* Migrated from the linters black and isort to ruff
  * Code style remains PEP-8 aligned, but should be slightly more readable.
  * Linting configuration remains in `pyproject.toml`
* Updated `CONTRIBUTORS.md` guide with related changes

### 5.5.1

* Fixed typographical issue in README examples, closing GHI #209.
* Fixed typographical issue in docstring found by codespell.
* Aligned Project URLs in `pyproject.toml` with [PEP 753](https://peps.python.org/pep-0753/)
* Brought `pyproject.toml` (e.g., packaging metadata) into alignment with [PEP 639](https://peps.python.org/pep-0639/) and related packaging guidance.
  * Improved `MANIFEST.in` to `setuptools-scm` build logic with better filtering, closing GHI #266
* Fixed a regression in linting via `black` by deprecating support for python 3.9, closing GHI #264
  * Applied `black 26.1.0`suggestions to codebase, closing GHI #269

### 5.5.0

* Replace dependency on `tomli` with builtin `tomllib` for Python 3.11
* Added support for `License-Expression` metadata field, see [PEP 639](https://peps.python.org/pep-0639/)
* Added `--from=expression` option
* Breaking change: The `--from=all` output now includes the `License-Expression` value
* Fixed KeyError with `--partial` and `--allow-only` if a license matches multiple allowed licenses.
* Declare support for Python 3.13 and 3.14
* Added RST/Sphinx workflow example for `--with-license-file` option in documentation

### 5.0.0

* Dropped support Python 3.8
* Clarified support for Python 3.12
* Migration pyproject.toml about this package
* Breaking changes
    * Implicitly depends on tomli library since version 4.5.0

### 4.5.1

* Fixes "tomli" to be output only with `--with-system` option

### 4.5.0

* Implement new feature pyproject.toml support

### 4.4.0

* Implement new option `--partial-match`

### 4.3.4

* Maintain to pass test with wcwidth>=0.2.10

### 4.3.3

* Always terminate `--allow-only` and `--fail-on` messages with a newline
* Always terminate files created with `--output-file` with a newline

### 4.3.2

* Better handling extracting URLs from `Project-URL`

### 4.3.1

* Fix to treat package names as normalized as in [PEP 503](https://peps.python.org/pep-0503/) with `--packages` and `--ignore-packages` option

### 4.3.0

* Implement new option `--no-version`

### 4.2.0

* Implement new option `--with-maintainers`
* Implement new option `--python`
* Allow version spec in `--ignore-packages` parameters
* When the `Author` field is `UNKNOWN`, the output is automatically completed from `Author-email`
* When the `home-page` field is `UNKNOWN`, the output is automatically completed from `Project-URL`

### 4.1.0

* Support case-insensitive license name matching around `--fail-on` and `--allow-only` parameters

### 4.0.3

* Escape unicode output (to e.g. `&#123;`) in the html output

### 4.0.2

* Add type annotations and code formatter

### 4.0.1

* Fix "pip-licenses" is missing in output of `pip-licenses --with-system` option

### 4.0.0

* Support for Python 3.11
* Dropped support Python 3.7
* Migrate Docker base image from Alpine to Debian 11-slim
* Breaking changes
    * Does not work with PTable and depends on prettytable
    * Depend on importlib\_metadata rather than pip

### 3.5.5

* Search for path defined in [PEP 639](https://peps.python.org/pep-0639/) with `--with-license-file` option
* Dropped support Python 3.6

### 3.5.4

* Skip directories when detecting license files

### 3.5.3

* Support pip 21.3 or later

### 3.5.2

* Ignore spaces around `--fail-on` and `--allow-only` parameters

### 3.5.1

* Fix the order in which multiple licenses are output

### 3.5.0

* Handle multiple licenses better with options `--fail-on` and `--allow-only`
* Small change in output method for multiple licenses, change the separator from comma to semicolon
    * Up to 3.4.0: `Python Software Foundation License, MIT License`
    * 3.5.0 or later: `Python Software Foundation License; MIT License`

### 3.4.0

* Implement new option `--packages`

### 3.3.1

* Fix license summary refer to `--from` option

### 3.3.0

* Improves the readability of the help command

### 3.2.0

* Implement new option `--from=all`
* Change license notation under [SPDX license identifier](https://spdx.org/licenses/) style

### 3.1.0

* Implement new option for use in continuous integration
    * `--fail-on`
    * `--allow-only`

### 3.0.0

* Dropped support Python 3.5
* Clarified support for Python 3.9
* Migrate package metadata to `setup.cfg`
* Breaking changes
    * Change default behavior to `--from=mixed`

### 2.3.0

* Implement new option for manage unicode characters
    * `--filter-strings`
    * `--filter-code-page`

### 2.2.1

* Fixed the file that is selected when multiple matches are made with `LICENSE*` with run `--with-license-file`

### 2.2.0

* Implement new option `--with-notice-file`
* Added to find British style file name `LICENCE` with run `--with-license-file`

### 2.1.1

* Suppress errors when opening license files

### 2.1.0

* Implement new option `--format=plain-vertical`
* Support for outputting license file named `COPYING *`

### 2.0.1

* Better license file open handling in Python 3

### 2.0.0

* Dropped support Python 2.7
* Breaking changes
    * Removed migration path to obsolete options
        * `--from-classifier`
        * `--format-markdown`
        * `--format-rst`
        * `--format-confluence`
        * `--format-html`
        * `--format-json`
* Implement new option `--no-license-path`

### 1.18.0

* Supports compatibility to work with either PTable or prettytable

### 1.17.0

* Implement new option `--output-file`
* Clarified support for Python 3.8

### 1.16.1

* Add a help text for `--format=json-license-finder` option

### 1.16.0

* Implement new option `--format=json-license-finder`

### 1.15.2

* Read license file works well with Windows

### 1.15.1

* Skip parsing of license file for packages specified with `--ignore-packages` option

### 1.15.0

* Implement new option `--format=csv`

### 1.14.0

* Implement new option `--from=mixed` as a mixed mode

### 1.13.0

* Implement new option `--from=meta`, `from=classifier`
* Dropped support Python 3.4

### 1.12.1

* Fix bug
    * Change warning output to standard error

### 1.12.0

* Supports execution within Docker container
* Warning of deprecated options
* Fix bug
    * Ignore `OSI Approved` string with multiple licenses

### 1.11.0

* Implement new option `--with-license-file`

### 1.10.0

* Implement new option `--with-description`

### 1.9.0

* Implement new option `--summary`

### 1.8.0

* Implement new option `--format-json`
* Dropped support Python 3.3

### 1.7.1

* Fix bug
    * Support pip 10.x

### 1.7.0

* Implement new option `--format-confluence`

### 1.6.1

* Fix bug
    * Support display multiple license with `--from-classifier` option
* Improve document
    * Add section of 'Uninstallation' in README

### 1.6.0

* Implement new option `--format-html`

### 1.5.0

* Implement new option `--format-rst`

### 1.4.0

* Implement new option `--format-markdown`
* Include LICENSE file in distribution package

### 1.3.0

* Implement new option `--ignore-packages`

### 1.2.0

* Implement new option `--from-classifier`

### 1.1.0

* Improve document
    * Add ToC to README document
    * Add a information of dependencies

### 1.0.0

* First stable release version

### 0.2.0
* Implement new option `--order`
    * Default behavior is `--order=name`

### 0.1.0

* First implementation version
    * Support options
        * `--with-system`
        * `--with-authors`
        * `--with-urls`
