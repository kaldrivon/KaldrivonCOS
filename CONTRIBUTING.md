# Contributing

Rules that keep the project what it is:

1. **Standards only.** New data sources must have a published specification. No product APIs, no UI scraping, no
   vendor-name branches in the core. Record the specification and clause in `docs/STANDARDS-MATRIX.md`.
2. **Read-only.** Never add PATCH/PUT or other writes toward a producer. The connector's own subscription
   lifecycle is the only exception and stays opt-in.
3. **No fake data.** Missing is missing. Tests use synthetic fixtures labelled as such; never present mock results
   as interoperability evidence.
4. **Docs with code.** Update `docs/` (and regenerate `docs/METRICS-CATALOG.md`, dashboards, charm assets) in the
   same change. The handbook describes the real code.
5. **Nothing internal in what operators see.** Dashboards, alert rules (summaries, descriptions), charm status
   messages and action results are read by people who may not have this repository: no links into it, no file
   names from `docs/`, no gap or proposal numbers, no test-run references, no product names of a test peer. Give
   the operator hint itself in plain words. `tools/check_docs.py` checks the alert rules for repository links.

Before a pull request:

```bash
python3 -m pytest                                   # connector
(cd charm && python3 -m pytest tests/unit)          # charm
python3 dashboards/build_dashboards.py && python3 dashboards/check_queries.py
python3 charm/sync_assets.py --check
python3 tools/gen_metrics_catalog.py --check
python3 tools/check_docs.py
promtool check rules alert-rules/smo-observability.rules && promtool test rules alert-rules/tests/rules_test.yml
python3 tools/build_handbook.py                     # handbook HTML + PDF (needs pandoc, wkhtmltopdf)
```

## Customer releases

`release/` holds the whole customer pack and nothing else: `USER-GUIDE.md` and `RELEASE-NOTES.md` (written for
customers, updated by hand when a release is requested), and `install.sh` and `LICENSE` (copied by the tool). Keep it
small and plain; nothing from `docs/` is copied in. To refresh the copies, check the pack and build
`dist/kaldrivon-smo-observability-<version>.zip`:

```bash
python3 tools/make_release.py
```

CI runs `python3 tools/make_release.py --check`: it fails on repository links or paths, internal document names,
gap/proposal/test numbers, commit ids, unfinished text, or an `install.sh` that differs from
`deployment/lab/install-lab.sh`. When a change is user-visible, update `release/USER-GUIDE.md` in the same change
if it describes that behaviour.

Commits: imperative subject line; one logical change per commit.
