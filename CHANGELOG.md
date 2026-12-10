# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- One catalog `ocpn-plugins.xml` for rullercompass_pi (NavTools), lop_pi and
  logshare_pi, at release `catalog` (#1).
- `ci/make_catalog.py` builds it from many plugin repos; one `--source` group
  per repo. Merged from the three copies in the plugin repos.
- `publish.yml`: runs on `repository_dispatch` (`plugin-released`), daily and
  on a manual start.
- `test.yml`: builder tests on each push and pull request.
