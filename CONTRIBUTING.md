# Contributing

This is a community project with one maintainer. Bug reports, results from environments that have not been tested
yet, and pull requests are welcome. [SUPPORT.md](SUPPORT.md) says what is supported and what was tested.

## Reporting a bug

Open an [issue](https://github.com/sorinplaton/vcf-ops-nsx-federation-mp/issues/new/choose) with:

- the versions of the pack, NSX and VCF Operations;
- the output of `install/diagnostics.py`, which only reads from VCF Operations and prints no credential (remove
  host names if you need to);
- what you expected and what happened, and the adapter log lines around it if you have them
  ([docs/OPERATIONS.md](docs/OPERATIONS.md#troubleshooting) says where the log is).

A vulnerability is reported privately, never in an issue: see [SECURITY.md](SECURITY.md).

## Changing the code

The adapter is `pack/app/adapter.py` and `pack/app/nsxclient.py`. The alert definitions, dashboards, groups, views
and `docs/FEATURES*.md` are generated: change `tools/gen_*.py`, not the generated files, and run the generators.

Before a pull request, run what CI runs, on Python 3.11 (the version of the adapter image):

```bash
pip install --no-deps -r pack/image-requirements.txt
pip install --require-hashes -r .github/test-requirements.txt
for g in alerts dashboards groups views features; do python tools/gen_$g.py; done
git diff --exit-code pack/content docs/FEATURES.md docs/FEATURES.fr.md
ruff check --select E9,F pack/app install tools tests
python -m pytest -q tests
```

The tests need no NSX and no VCF Operations: they replay an anonymised recording of a lab federation
(`tests/fixtures/`). A change that adds an NSX call adds its answer to the fixtures. Record it with
`tools/record_fixture.py` or build it from the NSX API reference, and say which in the pull request.

Rules the project keeps:

- The adapter only sends GET requests to NSX.
- Object keys and metric names do not change, so that an upgrade keeps every object and its history. A change
  that has to rename one says so in `CHANGELOG.md`.
- A change of behaviour comes with a test, and a guide that changes in English changes in French too.
- A release is cut by the maintainer from a `v*` tag ([docs/RELEASE.md](docs/RELEASE.md)); a pull request never
  changes the version alone.

## Licence

Contributions are accepted under the MIT licence of the project ([LICENSE](LICENSE)).
