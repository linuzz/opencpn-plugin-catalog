# opencpn-plugin-catalog

One custom OpenCPN plugin catalog (`ocpn-plugins.xml`) for the plugins of
[linuzz](https://github.com/linuzz). Each device adds this one catalog and
gets every plugin listed in [sources.txt](sources.txt):

| Plugin in OpenCPN | Repo |
|---|---|
| NavTools | [rullercompass_pi](https://github.com/linuzz/rullercompass_pi) |
| LOP | [lop_pi](https://github.com/linuzz/lop_pi) |
| LogShare | [logshare_pi](https://github.com/linuzz/logshare_pi) |

For each plugin, the catalog lists the build of `main` (release `latest`) and
the build of each open pull request (pre-release `pr-<N>`), on the four
targets: Windows (msvc-wx32), Ubuntu, Flatpak and Android arm64.

## Catalog URL

```
https://github.com/linuzz/opencpn-plugin-catalog/releases/download/catalog/ocpn-plugins.xml
```

The repo is public, so OpenCPN downloads the catalog and the tarballs without
sign-in. GitHub answers with a redirect; OpenCPN follows it.

## Set up a device

1. **Options → Plugins → Settings...**, **Plugin Catalog** box.
2. Under **Select plugin catalog**, choose **custom**, paste the URL above and
   tap **Done**.
3. Tap **Update Plugin Catalog: custom**.
4. Choose a plugin and **Install...** (or **Update** / **Update to <version>**).

On Windows, **Settings...** only opens in expert mode: add `CatalogExpert=1`
under `[PlugIns]` in `C:\ProgramData\opencpn\opencpn.ini` (OpenCPN closed,
editor as administrator).

The custom catalog hides the official plugins. Switch back to **master** to
see them.

Test a plugin on a device only from this catalog, never with **Import
plugin**: an imported plugin only gets **Update**, and it can hide the plugin
from the catalog.

## How the catalog is built

[`publish.yml`](.github/workflows/publish.yml) runs:

- when a plugin repo's CI sends `repository_dispatch` (type `plugin-released`)
  after its release step;
- every day at 05:17 UTC, as a backup;
- on a manual start (**Actions → Publicar o catálogo → Run workflow**).

Each run rebuilds the whole catalog from the releases of every repo in
`sources.txt`. It never edits the catalog in place. If a step fails, the last
published catalog stays. A repo with no `latest` release or no tarballs is
left out with a warning; the other repos stay listed.

[`ci/make_catalog.py`](ci/make_catalog.py) reads `metadata.xml` from each
tarball, checks the file name and `tarball-url`, writes a sha256 per tarball,
drops builds of closed pull requests and writes the catalog as UTF-8 (Win32
metadata is Windows-1252).

## Add a plugin repo

1. Add a line `<owner>/<repo> <tarball-prefix>` to `sources.txt`. The prefix
   is the start of each tarball name: `<prefix>-<version>..._<target>.tar.gz`.
2. In the plugin repo, add the secret `CATALOG_DISPATCH_TOKEN`: a fine-grained
   token with access to this repo only, permission **Contents: Read and
   write**.
3. In the plugin repo's CI, add a job after the release jobs that sends the
   dispatch:

   ```yaml
   notify-catalog:
     needs: [release, pr-release]
     if: >-
       !cancelled() && !failure() && github.ref_type != 'tag' &&
       (github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository)
     runs-on: ubuntu-24.04
     timeout-minutes: 10
     permissions: {}
     steps:
       - name: Avisar o catálogo
         env:
           GH_TOKEN: ${{ secrets.CATALOG_DISPATCH_TOKEN }}
         run: |
           if [ -z "${GH_TOKEN}" ]; then
             echo "::warning::CATALOG_DISPATCH_TOKEN ausente; o catálogo atualiza na execução diária."
             exit 0
           fi
           gh api repos/linuzz/opencpn-plugin-catalog/dispatches \
             -f event_type=plugin-released \
             -f "client_payload[repository]=${GITHUB_REPOSITORY}" \
             -f "client_payload[run_url]=${GITHUB_SERVER_URL}/${GITHUB_REPOSITORY}/actions/runs/${GITHUB_RUN_ID}" \
             || echo "::warning::o aviso ao catálogo falhou; o catálogo atualiza na execução diária."
   ```

   The plugin repo still deletes the `pr-<N>` pre-release of a closed pull
   request itself: this repo's token cannot write there.

## Test

```
python -I tests/test_make_catalog.py
```

It prints `make_catalog ok`. CI runs it on each push and pull request
([`test.yml`](.github/workflows/test.yml)).

## License

GPL v2. See [LICENSE](LICENSE).
