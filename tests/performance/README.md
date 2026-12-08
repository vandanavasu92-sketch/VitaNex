# VitaNex – Member 1 performance benchmark

Prepared for the integrated PostgreSQL schema. Table and index counts are
collected at execution time instead of being hard-coded. **Do not run until the
latest team integration has passed regression tests.** Use local synthetic data
only. These files do not contain measured results.

## Run from repository root (PowerShell)

1. Merge latest changes, apply database migrations, run existing regression suites, and review `queries.json`/the CASES list against actual API and worker SQL. Stop FastAPI and workers to reduce interference. Confirm local Docker container, credentials and at least 3 GB free space. Do not run against production/Neon. The runner assumes `postgres` can connect inside the container without interactive authentication; otherwise use your existing local credential setup (never commit passwords).
2. Audit only (does not create a clone):
   `python tests/performance/run_performance_tests.py --confirm-local-synthetic --audit-only`
3. Create a new clone and benchmark:
   `python tests/performance/run_performance_tests.py --confirm-local-synthetic --prepare --source vitanex --runs 7`
   Refuses to overwrite an existing clone. A failed restore can leave a database requiring manual review. If a verified current clone already exists, replace `--prepare` with `--reuse-verified-clone`. Do not use stale clones after changes. The clone remains available for inspection.
4. Open `performance_results/<timestamp>/comparison.csv`, `queries.json`, audit files and JSON execution plans. Do not commit raw database dumps, credentials or sensitive output. Review plans before accepting performance conclusions.

## Method
- Current configuration vs selected secondary index removed (where applicable), single-column, composite and partial candidates. Other indexes remain. Unique/integrity indexes are not dropped. Each index change is transactional and rolled back. No role or RLS settings changed. `ANALYZE` runs on the clone only. Original audit is read-only, but consumes resources and may increment monitoring counters.
- One warm-up and seven measured EXPLAIN ANALYZE BUFFERS runs per configuration; median execution/planning time and buffers, index bytes, scan operators and index names. Fixed order, warm-cache-oriented, not a cold-cache or concurrent load benchmark. Index creation warms cache too. Repeat experiments to assess noise.
- The SQL catalog is copied from the integrated API/service query shapes and
  records its source file. IDs and date cutoffs are synthetic fixture values;
  confirm they still return useful rows before accepting conclusions.
- Patient and clinician plans execute under the matching RLS role and identity
  context. The service query uses the worker role. Each index variant also
  checks a result multiset fingerprint, not only a row count.
- API latency, database execution time, scratch-table write cost and concurrent
  Docker/psql startup measurements are different workloads and must be reported
  separately.
- No live database execution was performed during preparation. Python syntax checked only. SQL schema compatibility and actual runtime still need local verification.

## Extended suite (consolidated)
Run `python tests/performance/run_all_performance_tests.py --confirm-local-synthetic --prepare --source vitanex --runs 7` after integration. This runs index comparisons, scratch-table write and mixed-status experiments, concurrent database client tests, reviewed RLS cases and the offline HTML report. Stop normal API/workers before database benchmarks. The runner refuses an existing target with `--prepare`; use `--reuse-verified-clone` only after manually confirming freshness. Do not run tests simultaneously.

`benchmark_extra.py` consolidates write/mixed/concurrent/RLS/API modes. All modes require --confirm-local-synthetic and --output PATH. Write and mixed tests use transaction-local temporary tables and do not exercise actual application constraints/triggers/RLS; mixed statuses are simulated, not clinical state transitions. Concurrent database tests measure end-to-end Docker/psql startup plus query time, not persistent pool throughput. P95 uses nearest rank and is descriptive only with small sample counts.

The RLS example contains own/foreign patient and vital-reading checks for both
roles. Review its fixture assumptions before execution. The API suite remains a
separate opt-in step because it needs a separately running local API explicitly
connected to the clone. Review `api_config.example.json`, provide short-lived
tokens through environment variables, and run it only after database tests.
Only local HTTP and GET endpoints are permitted; errors cause a nonzero exit.
Never use real credentials or a production URL.

Report: `python tests/performance/generate_performance_report.py performance_results/<run>` generates report.html from existing CSVs, including partial results if a suite stops. Timing comparisons are exploratory; confirm actual queries, returned IDs, query predicates, role context, workload and repeatability before claiming improvements. No database runtime testing has been done here.

## Integrated clinical extension
PERF-11–23 add clinical list and worker read snapshots. Candidate indexes are additive for these cases; existing indexes remain. Use `--cases PERF-11 PERF-12` for a focused smoke run. Use `--reuse-verified-clone --source vitanex_latest_test` only after verifying clone freshness. Fixed fixture IDs and dates are illustrative; inspect zero-row warnings and choose representative authorized fixtures before interpreting results. PERF-22 preserves the application's nonunique due-date ordering; a fingerprint mismatch can indicate ties at the LIMIT boundary and requires review, not suppression. Mixed notification scratch workloads simulate SENT/READ timestamps and match inbox filter/order, not full API projections or joins. Concurrent vital history uses patient role context. No live SQL execution was performed in preparing this update.
