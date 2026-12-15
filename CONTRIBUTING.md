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

Before a pull request:

```bash
python3 -m pytest                                   # connector
(cd charm && python3 -m pytest tests/unit)          # charm
python3 dashboards/build_dashboards.py && python3 dashboards/check_queries.py
python3 charm/sync_assets.py --check
python3 tools/gen_metrics_catalog.py --check
python3 tools/check_docs.py
python3 tools/build_handbook.py                     # handbook HTML + PDF (needs pandoc, wkhtmltopdf)
```

Commits: imperative subject line; one logical change per commit.
