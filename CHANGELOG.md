# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- `--json` before or after any subcommand, with structured JSON errors on stderr.
- `vidaa completion bash` and `vidaa completion zsh`, generated from the live CLI.

## [0.2.0] - 2026-12-13

### Added

- Key-normalisation tests (#2).
- An 82% coverage gate in CI (#2).
- Python 3.13 support, with 3.11, 3.12, and 3.13 on the CI matrix (#2).
- Release tooling: this changelog, and a workflow that builds an sdist and wheel and creates a GitHub Release when a matching `v*` tag is pushed. Packages are not published to PyPI.

## [0.1.0] - 2026-12-05

### Added

- Packaged VIDAA MQTT library and CLI (#1).

[Unreleased]: https://github.com/Svonja06/vidaa-remote/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/Svonja06/vidaa-remote/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/Svonja06/vidaa-remote/releases/tag/v0.1.0
