# Final integrated local benchmark

Extract into the VitaNex repository root. Adds two files; does not replace the previous runner or historical results. Stop local API/workers to reduce interference. Docker and rutgers_postgresql must be running. The script uses its image to launch an isolated container, with no host port or production connection.

Combined run:
```powershell
python tests/performance/run_final_loading_comparison.py --confirm-local-synthetic --scales 750 1500 3000 --runs 7
```

Loading-only run (three independent full-scale loads, then cleanup):
```powershell
python tests/performance/run_final_loading_comparison.py --confirm-local-synthetic --load-only
```

Prefer combined run to reuse the optimized load for the queries. Each loading configuration starts with empty application tables and identical generated core CSVs. Clinical SQL includes current timestamps and may produce different clinical records across independent loads; counts are recorded. Loader wall times include client startup, and the core loader's internal ANALYZE and audits; consult loader logs for SQL load_seconds and clinical_load_seconds. Schema template creation and index configuration (removal) are separate; these are not index build timings. The query stages use a single unchanged dataset per scale, derived from the optimized full load, and retain mandatory unique/constraint indexes. Smaller scales are subsets, not separate loading-time experiments. The fresh generation seed is the project's existing seed.

Files: loading.csv, load_counts.json, index_inventory.csv, storage.csv, measurements.csv, per-table CSVs, plans, validation.json and logs. A query fingerprint mismatch or empty result requires review. Seven measured executions per query follow a warm-up. PERF-03/04 and PERF-23 SQL updated from current source; remaining catalog snapshots still require source validation. No Neon, write, concurrency or RLS comparison changes in this package. Runtime has not been tested here (Docker unavailable). Prior smoke-test results remain untouched.
