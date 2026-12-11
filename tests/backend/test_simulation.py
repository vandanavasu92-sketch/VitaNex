"""Offline tests for simulation control, scheduling and generated payloads."""

import unittest
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from unittest.mock import MagicMock, Mock, patch

from backend.services.simulation import (
    Configuration,
    build_slots,
    execute,
    local_connection,
    main,
    production_connection,
    reading_payload,
    run_batch,
    window_start,
)
from backend.services.simulation_storage import (
    StorageSample,
    estimate_growth,
    operator_project_storage,
    project_storage_decision,
    storage_decision,
)
from data.generators.monitoring_data import READING_CONTEXT_OPTIONS


NOW = datetime(2026, 12, 8, 12, 30, tzinfo=timezone.utc)


def schedule(**updates):
    row = {
        "schedule_id": 1, "plan_id": 1, "patient_id": 274, "vital_type_id": 2,
        "effective_from": NOW - timedelta(hours=4), "expected_source": "MANUAL",
        "device_id": None, "frequency_type": "INTERVAL", "interval_minutes": 60,
        "plan_start_date": NOW.date() - timedelta(days=20), "plan_end_date": None,
        "scheduled_time": None, "days_of_week": None, "grace_period_minutes": 30,
    }
    row.update(updates)
    return row


class SimulationPlanningTests(unittest.TestCase):
    def test_initial_uses_template_for_readings_only(self):
        start = window_start(True, NOW, NOW - timedelta(hours=1), timedelta(hours=12))
        readings, occurrences = build_slots([schedule()], start, NOW, True)
        dates = [due for _, due in readings]
        self.assertEqual(len(dates), 168)
        self.assertTrue(all(start <= due < NOW for due in dates))
        self.assertEqual(len(occurrences[1]), 4)
        self.assertTrue(all(due >= schedule()["effective_from"] for due in occurrences[1]))

    def test_daily_and_iso_weekday_respect_plan_boundaries(self):
        start = NOW - timedelta(days=7)
        schedules = [
            schedule(schedule_id=1, frequency_type="DAILY", scheduled_time=time(8),
                     plan_start_date=date(2026, 12, 4), plan_end_date=date(2026, 12, 6)),
            schedule(schedule_id=2, frequency_type="SPECIFIC_DAYS",
                     scheduled_time=time(8), days_of_week=[1]),
        ]
        readings, _ = build_slots(schedules, start, NOW, True)
        self.assertEqual([due.day for key, due in readings if key == 1], [4, 5, 6])
        self.assertEqual([due.day for key, due in readings if key == 2], [7])

    def test_recurring_downtime_cap_and_first_window(self):
        interval = timedelta(hours=12)
        self.assertEqual(window_start(False, NOW, None, interval), NOW - interval)
        self.assertEqual(window_start(False, NOW, NOW - timedelta(days=30), interval), NOW - 2 * interval)
        self.assertEqual(window_start(False, NOW, NOW - timedelta(hours=9), interval), NOW - timedelta(hours=9))

    def test_incremental_catchup_never_exceeds_24_hours(self):
        self.assertEqual(
            window_start(False, NOW, NOW - timedelta(days=4), timedelta(hours=24)),
            NOW - timedelta(hours=24),
        )

    def test_reading_payloads_and_contexts(self):
        for vital in range(1, 10):
            with self.subTest(vital=vital):
                row = schedule(vital_type_id=vital)
                payload = reading_payload(row, NOW)
                self.assertEqual(payload, reading_payload(row, NOW))
                for key, value in payload["contexts"].items():
                    self.assertIn(value, READING_CONTEXT_OPTIONS[vital][key])
                if vital == 1:
                    self.assertGreater(payload["systolic"], payload["diastolic"])
                elif vital == 8:
                    self.assertGreaterEqual(payload["total_steps"], 0)
                elif vital == 9:
                    self.assertLess(datetime.fromisoformat(payload["sleep_start"]), NOW)
                    self.assertEqual(datetime.fromisoformat(payload["sleep_end"]), NOW)
                else:
                    self.assertGreater(Decimal(payload["numeric_value"]), 0)

    def test_all_generation_profiles_pass_measurement_contract(self):
        due = datetime.now(timezone.utc) - timedelta(days=1)
        for vital in range(1, 10):
            for schedule_id in range(1, 65):
                with self.subTest(vital=vital, schedule=schedule_id):
                    # The worker builds and validates the same payload for either source.
                    reading_payload(schedule(vital_type_id=vital, schedule_id=schedule_id), due)
                    reading_payload(schedule(vital_type_id=vital, schedule_id=schedule_id,
                                             expected_source="DEVICE", device_id=1), due)


class SimulationControlsTests(unittest.TestCase):
    def test_environment_enable_cannot_override_database_disable(self):
        config = Configuration.from_environment({
            "SIMULATION_ENABLED": "true", "SIMULATION_END_DATE": NOW.date().isoformat(),
        })
        cur = Mock()
        cur.fetchone.side_effect = [
            {"restricted": True},
            {"locked": True},
            {"now": NOW, "database_execution_enabled": False},
        ]
        summary = {}
        storage_provider = Mock()
        reason = run_batch(cur, config, True, False, summary, storage_provider)
        self.assertEqual(reason, "database_execution_disabled")
        self.assertFalse(summary["database_execution_enabled"])
        storage_provider.assert_not_called()

    def test_disabled_and_expired_never_connect(self):
        connect = Mock()
        code, result = execute("incremental", False, {}, connect=connect)
        self.assertEqual((code, result["reason"]), (0, "simulation_disabled"))
        env = {"SIMULATION_ENABLED": "true", "SIMULATION_END_DATE": "2000-01-01"}
        code, result = execute("incremental", False, env, connect=connect)
        self.assertEqual((code, result["reason"]), (0, "simulation_expired"))
        connect.assert_not_called()

    def test_missing_end_date_and_production_never_connect(self):
        connect = Mock()
        env = {"SIMULATION_ENABLED": "true"}
        self.assertEqual(execute("incremental", False, env, connect=connect)[1]["reason"], "end_date_required")
        env["SIMULATION_TARGET"] = "production"
        self.assertEqual(execute("incremental", True, env, connect=connect)[1]["reason"], "production_supervision_required")
        connect.assert_not_called()

    def test_validation_and_remote_connection_rejection(self):
        connect = Mock()
        code, result = execute("incremental", False, {"SIMULATION_STORAGE_WARNING_MB": "NaN"}, connect=connect)
        self.assertEqual((code, result["reason"]), (1, "invalid_simulation_configuration"))
        connect.assert_not_called()
        with patch("backend.services.simulation.psycopg.connect") as driver:
            for host, name in (("db.example.net", "test"), ("127.0.0.1", "host=remote")):
                code, result = execute("incremental", True, {
                    "SIMULATION_DB_HOST": host, "SIMULATION_DB_NAME": name,
                    "SIMULATION_DB_USER": "test_user", "SIMULATION_DB_PASSWORD": "test",
                }, connect=local_connection)
                self.assertEqual((code, result["reason"]), (1, "invalid_local_database_configuration"))
            driver.assert_not_called()

    def test_expiration_is_inclusive_utc_date(self):
        config = Configuration.from_environment({
            "SIMULATION_ENABLED": "true", "SIMULATION_END_DATE": "2026-12-08",
        })
        self.assertIsNone(config.suspension(NOW, False))
        self.assertEqual(config.suspension(NOW + timedelta(days=1), False), "simulation_expired")


class ProductionSimulationTests(unittest.TestCase):
    def setUp(self):
        self.env = {
            "SIMULATION_TARGET": "production",
            "SIMULATION_ENABLED": "true",
            "SIMULATION_END_DATE": NOW.date().isoformat(),
            "SIMULATION_PRODUCTION_DB_HOST": "ep-test-fixture.us-east-2.aws.neon.tech",
            "SIMULATION_PRODUCTION_DB_NAME": "fixture_db",
            "SIMULATION_PRODUCTION_DB_USER": "vitanex_simulation_login",
            "SIMULATION_PRODUCTION_DB_PASSWORD": "fixture-password",
            "SIMULATION_PROJECT_STORAGE_MB": "773.125",
            "SIMULATION_PROJECT_STORAGE_MEASURED_AT": (NOW - timedelta(seconds=30)).isoformat(),
        }

    def test_transport_requires_verified_tls_and_channel_binding(self):
        with patch("backend.services.simulation.psycopg.connect") as driver:
            production_connection({**self.env, "PGSSLMODE": "disable", "PGHOSTADDR": "127.0.0.1"})
        self.assertEqual(driver.call_args.kwargs["host"], self.env["SIMULATION_PRODUCTION_DB_HOST"])
        self.assertEqual(driver.call_args.kwargs["hostaddr"], "")
        self.assertEqual(driver.call_args.kwargs["dbname"], "fixture_db")
        self.assertEqual(driver.call_args.kwargs["sslmode"], "verify-full")
        self.assertEqual(driver.call_args.kwargs["sslrootcert"], "system")
        self.assertEqual(driver.call_args.kwargs["channel_binding"], "require")
        self.assertEqual(driver.call_args.kwargs["gssencmode"], "disable")

    def test_invalid_production_destination_or_login_is_rejected(self):
        with patch("backend.services.simulation.psycopg.connect") as driver, \
             patch("backend.services.simulation.datetime", wraps=datetime) as clock:
            clock.now.return_value = NOW
            for key, value in (
                ("SIMULATION_PRODUCTION_DB_HOST", ""),
                ("SIMULATION_PRODUCTION_DB_HOST", "ep-test-pooler.region.aws.neon.tech"),
                ("SIMULATION_PRODUCTION_DB_HOST", "ep-test.region.aws.neon.tech,127.0.0.1"),
                ("SIMULATION_PRODUCTION_DB_NAME", ""),
                ("SIMULATION_PRODUCTION_DB_NAME", "host=other"),
                ("SIMULATION_PRODUCTION_DB_USER", "neondb_owner"),
            ):
                with self.subTest(key=key, value=value):
                    code, result = execute("initial-refresh", True, {**self.env, key: value}, supervised=True)
                    self.assertEqual((code, result["reason"]), (1, "invalid_production_database_configuration"))
            driver.assert_not_called()

    def test_mode_attestation_expiry_and_freshness_guards_precede_connection(self):
        cases = (
            ("incremental", False, {}, "production_supervision_required"),
            ("incremental", True, {"SIMULATION_PROJECT_STORAGE_MB": ""}, "storage_metric_unavailable_or_invalid"),
            ("incremental", True, {"SIMULATION_PROJECT_STORAGE_MEASURED_AT": "2026-12-08T12:27:59Z"},
             "storage_metric_unavailable_or_invalid"),
            ("incremental", True, {"SIMULATION_PROJECT_STORAGE_MB": "850"}, "storage_stop_threshold"),
            ("initial-refresh", False, {}, "production_supervision_required"),
            ("initial-refresh", True, {"SIMULATION_END_DATE": "2026-12-07"}, "simulation_expired"),
            ("initial-refresh", True, {"SIMULATION_PROJECT_STORAGE_MB": ""}, "storage_metric_unavailable_or_invalid"),
            ("initial-refresh", True, {"SIMULATION_PROJECT_STORAGE_MEASURED_AT": "2026-12-08T12:25:00Z"},
             "storage_metric_unavailable_or_invalid"),
            ("initial-refresh", True, {"SIMULATION_PROJECT_STORAGE_MB": "850"}, "storage_stop_threshold"),
        )
        connect = Mock()
        with patch("backend.services.simulation.datetime", wraps=datetime) as clock:
            clock.now.return_value = NOW
            for mode, supervised, override, expected in cases:
                with self.subTest(expected=expected):
                    _, result = execute(mode, False, {**self.env, **override},
                                        supervised=supervised, connect=connect)
                    self.assertEqual(result["reason"], expected)
        connect.assert_not_called()

    def test_operator_sample_rejects_invalid_or_future_values(self):
        self.assertEqual(operator_project_storage(self.env).bytes_used, 773_125_000)
        for amount in ("0", "NaN", "Infinity", "-1", "773 MB", "773.1234567"):
            with self.subTest(amount=amount):
                sample = operator_project_storage({**self.env, "SIMULATION_PROJECT_STORAGE_MB": amount})
                _, reason = project_storage_decision(sample, NOW, 0, Decimal(800), Decimal(850))
                self.assertEqual(reason, "storage_metric_unavailable_or_invalid")
        for value in ("2026-12-08T12:30:01Z", "2026-12-08T12:30:00", "2026-11-31T12:30:00Z"):
            with self.subTest(value=value):
                sample = operator_project_storage({**self.env, "SIMULATION_PROJECT_STORAGE_MEASURED_AT": value})
                _, reason = project_storage_decision(sample, NOW, 0, Decimal(800), Decimal(850))
                self.assertEqual(reason, "storage_metric_unavailable_or_invalid")

    def test_dry_run_checks_both_storage_sources_and_projected_growth(self):
        config = Configuration.from_environment(self.env)
        for label, sql_bytes, project_mb, seconds_old, expected, warning in (
            ("below thresholds", 760_000_000, 773, 30, None, False),
            ("project warning", 760_000_000, 800, 30, None, True),
            ("projected above project stop", 760_000_000, 849.9, 30, "projected_storage_stop_threshold", True),
            ("SQL above stop", 851_000_000, 773, 30, "storage_stop_threshold", True),
            ("SQL metric missing", 0, 773, 30, "storage_metric_unavailable_or_invalid", False),
            ("project metric aged during planning", 760_000_000, 773, 121, "storage_metric_unavailable_or_invalid", False),
        ):
            with self.subTest(label=label), patch("backend.services.simulation.datetime", wraps=datetime) as clock:
                clock.now.return_value = NOW
                cur = Mock()
                cur.fetchone.side_effect = [
                    {"restricted": True}, {"restricted": True},
                    {"now": NOW, "database_execution_enabled": False, "initial_end": None, "incremental_end": None},
                    {"pending": 0},
                ]
                cur.fetchall.side_effect = [[], []]
                sql_provider = Mock(return_value=StorageSample(sql_bytes, NOW, "postgres_database_size"))
                project = StorageSample(int(Decimal(str(project_mb)) * 1_000_000),
                                        NOW - timedelta(seconds=seconds_old), "operator_verified_project_storage")
                summary = {}
                reason = run_batch(cur, config, True, True, summary, sql_provider, project_storage=project)
                self.assertEqual(reason, expected)
                self.assertEqual(summary["storage_warning"], warning)
                sql_provider.assert_called_once_with(cur)
                self.assertIn("READ ONLY", cur.execute.call_args_list[0].args[0])
                self.assertNotIn("simulation.finish_batch", str(cur.execute.call_args_list))

    def test_production_thresholds_cannot_be_raised(self):
        for key, value in (("SIMULATION_STORAGE_WARNING_MB", "801"), ("SIMULATION_STORAGE_STOP_MB", "851")):
            _, result = execute("initial-refresh", True, {**self.env, key: value}, supervised=True)
            self.assertEqual(result["reason"], "invalid_simulation_configuration")

    def test_production_expiration_is_inclusive_and_cannot_be_extended(self):
        with patch("backend.services.simulation.datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime(2026, 12, 26, tzinfo=timezone.utc)
            for end, code, reason in (
                ("2026-12-25", 0, "simulation_expired"),
                ("2026-12-26", 1, "invalid_simulation_configuration"),
            ):
                connect = Mock()
                status, summary = execute("incremental", False, {**self.env, "SIMULATION_END_DATE": end},
                                          supervised=True, connect=connect)
                self.assertEqual((status, summary["reason"]), (code, reason))
                connect.assert_not_called()
        config = Configuration.from_environment({**self.env, "SIMULATION_END_DATE": "2026-12-25"})
        self.assertIsNone(config.suspension(datetime(2026, 12, 25, 23, 59, 59, tzinfo=timezone.utc), False))

    def test_supervised_cloud_modes_reuse_batch_and_connector(self):
        for mode, dry_run in (("initial-refresh", False), ("incremental", False), ("incremental", True)):
            with self.subTest(mode=mode, dry_run=dry_run), \
                 patch("backend.services.simulation.production_connection") as connector, \
                 patch("backend.services.simulation.run_batch", return_value=None) as batch, \
                 patch("backend.services.simulation.datetime", wraps=datetime) as clock:
                clock.now.return_value = NOW
                code, result = execute(mode, dry_run, self.env, supervised=True)
                self.assertEqual((code, result["status"]), (0, "success"))
                connector.assert_called_once_with(self.env)
                self.assertEqual(batch.call_args.args[2:4], (mode == "initial-refresh", dry_run))
                self.assertEqual(batch.call_args.kwargs["project_storage"].bytes_used, 773_125_000)

    def test_production_incremental_cli_requires_a_terminal_even_with_supervised_flag(self):
        for tty, dry_run in ((False, False), (False, True), (True, False), (True, True)):
            args = ["simulation", "incremental", "--supervised"] + (["--dry-run"] if dry_run else [])
            with self.subTest(tty=tty, dry_run=dry_run), \
                 patch("backend.services.simulation.sys.argv", args), \
                 patch("backend.services.simulation.sys.stdin.isatty", return_value=tty), \
                 patch("backend.services.simulation.os.environ", self.env), \
                 patch("backend.services.simulation.execute", return_value=(0, {})) as run, \
                 patch("builtins.print"):
                self.assertEqual(main(), 0)
                run.assert_called_once_with("incremental", dry_run, self.env, supervised=tty)


    def test_scheduled_requires_matching_production_context(self):
        env = {
            **self.env, "GITHUB_ACTIONS": "true",
            "GITHUB_EVENT_NAME": "schedule", "GITHUB_REF": "refs/heads/main",
        }
        for override in (
            {"GITHUB_ACTIONS": ""}, {"GITHUB_EVENT_NAME": "repository_dispatch"},
            {"GITHUB_REF": "refs/heads/other"}, {"SIMULATION_TARGET": "local"},
            {"SIMULATION_INTERVAL_HOURS": "24"},
        ):
            with self.subTest(override=override):
                connector = Mock()
                code, summary = execute("scheduled-incremental", False, {**env, **override}, connect=connector)
                self.assertEqual((code, summary["reason"]), (3, "production_scheduled_context_required"))
                connector.assert_not_called()

    def test_scheduled_bypasses_only_project_sampling_and_checks_client_tls(self):
        env = {
            **self.env, "SIMULATION_PROJECT_STORAGE_MB": "",
            "GITHUB_ACTIONS": "true", "GITHUB_EVENT_NAME": "schedule", "GITHUB_REF": "refs/heads/main",
        }
        for tls_active in (True, False):
            with self.subTest(tls_active=tls_active), \
                 patch("backend.services.simulation.production_connection") as connector, \
                 patch("backend.services.simulation.run_batch", return_value=None) as batch, \
                 patch("backend.services.simulation.datetime", wraps=datetime) as clock:
                clock.now.return_value = NOW
                connection = connector.return_value.__enter__.return_value
                connection.pgconn.ssl_in_use = tls_active
                code, summary = execute("scheduled-incremental", False, env)
                if tls_active:
                    self.assertEqual((code, summary["status"]), (0, "success"))
                    self.assertTrue(summary["client_tls_verified"])
                    self.assertTrue(batch.call_args.kwargs["scheduled"])
                    self.assertIsNone(batch.call_args.kwargs["project_storage"])
                else:
                    self.assertEqual((code, summary["reason"]), (1, "production_client_tls_required"))
                    batch.assert_not_called()

    def test_scheduled_preview_does_not_need_switch_or_project_sample(self):
        env = {
            **self.env, "SIMULATION_ENABLED": "false",
            "SIMULATION_PROJECT_STORAGE_MB": "", "GITHUB_ACTIONS": "true",
            "GITHUB_EVENT_NAME": "schedule", "GITHUB_REF": "refs/heads/main",
        }
        with patch("backend.services.simulation.production_connection") as connector, \
             patch("backend.services.simulation.run_batch", return_value=None) as batch, \
             patch("backend.services.simulation.datetime", wraps=datetime) as clock:
            clock.now.return_value = NOW
            connector.return_value.__enter__.return_value.pgconn.ssl_in_use = True
            code, summary = execute("scheduled-incremental", True, env)
        self.assertEqual((code, summary["status"]), (0, "success"))
        self.assertEqual(batch.call_args.args[2:4], (False, True))
        self.assertIsNone(batch.call_args.kwargs["project_storage"])

    def test_manual_dispatch_rejects_every_production_write_mode(self):
        env = {
            **self.env, "SIMULATION_ENABLED": "true",
            "VITANEX_SCHEDULED_SIMULATION_MODE": "write",
            "GITHUB_ACTIONS": "true", "GITHUB_EVENT_NAME": "workflow_dispatch",
            "GITHUB_REF": "refs/heads/main",
        }
        for mode in ("scheduled-incremental", "incremental", "initial-refresh"):
            with self.subTest(mode=mode):
                connector = Mock()
                code, summary = execute(mode, False, env,
                                        supervised=mode != "scheduled-incremental", connect=connector)
                self.assertEqual((code, summary["reason"]), (3, "production_manual_dispatch_read_only"))
                connector.assert_not_called()

    def test_manual_dispatch_preview_requires_default_branch_and_unexpired_cutoff(self):
        env = {
            **self.env, "SIMULATION_ENABLED": "false",
            "VITANEX_SCHEDULED_SIMULATION_MODE": "write",
            "SIMULATION_END_DATE": "2026-12-25", "SIMULATION_PROJECT_STORAGE_MB": "",
            "GITHUB_ACTIONS": "true", "GITHUB_EVENT_NAME": "workflow_dispatch",
            "GITHUB_REF": "refs/heads/main",
        }
        for ref, now, expected in (
            ("refs/heads/main", NOW, None),
            ("refs/heads/topic", NOW, "production_scheduled_context_required"),
            ("refs/tags/release", NOW, "production_scheduled_context_required"),
            ("refs/heads/main", datetime(2026, 12, 26, tzinfo=timezone.utc), "simulation_expired"),
        ):
            with self.subTest(ref=ref, now=now), \
                 patch("backend.services.simulation.production_connection") as connector, \
                 patch("backend.services.simulation.run_batch", return_value=None) as batch, \
                 patch("backend.services.simulation.datetime", wraps=datetime) as clock:
                clock.now.return_value = now
                connector.return_value.__enter__.return_value.pgconn.ssl_in_use = True
                code, summary = execute("scheduled-incremental", True, {**env, "GITHUB_REF": ref})
                if expected is None:
                    self.assertEqual((code, summary["status"]), (0, "success"))
                    self.assertEqual(batch.call_args.args[2:4], (False, True))
                    self.assertIsNone(batch.call_args.kwargs["project_storage"])
                else:
                    self.assertEqual(summary["reason"], expected)
                    connector.assert_not_called()

    def test_scheduled_expired_preview_never_connects_and_cutoff_is_inclusive(self):
        env = {
            **self.env, "SIMULATION_END_DATE": "2026-12-25",
            "GITHUB_ACTIONS": "true", "GITHUB_EVENT_NAME": "schedule", "GITHUB_REF": "refs/heads/main",
        }
        connector = Mock()
        with patch("backend.services.simulation.datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime(2026, 12, 26, tzinfo=timezone.utc)
            code, summary = execute("scheduled-incremental", True, env, connect=connector)
        self.assertEqual((code, summary["reason"]), (0, "simulation_expired"))
        connector.assert_not_called()

    def test_before_commit_deadline_recheck_rolls_back(self):
        env = {
            **self.env, "SIMULATION_END_DATE": "2026-12-25",
            "GITHUB_ACTIONS": "true", "GITHUB_EVENT_NAME": "schedule", "GITHUB_REF": "refs/heads/main",
        }
        connector = MagicMock()
        connector.return_value.__exit__.return_value = False
        before = datetime(2026, 12, 25, 23, 59, 59, tzinfo=timezone.utc)
        with patch("backend.services.simulation.run_batch", return_value=None), \
             patch("backend.services.simulation.datetime", wraps=datetime) as clock:
            clock.now.side_effect = [before, before + timedelta(seconds=1), before + timedelta(seconds=1)]
            code, summary = execute("scheduled-incremental", False, env, connect=connector)
        self.assertEqual((code, summary["reason"]), (1, "simulation_expired_during_batch"))
        self.assertIsNotNone(connector.return_value.__exit__.call_args.args[0])


class StorageTests(unittest.TestCase):
    def test_device_sync_storage_is_budgeted_per_device(self):
        self.assertEqual(estimate_growth(5, 5, 0, device_syncs=3) - estimate_growth(5, 5, 0), 6144)

    def decision(self, sample, growth=0):
        provider = Mock(return_value=sample)
        return storage_decision(provider(), NOW, growth, Decimal(800), Decimal(850))

    def test_warning_and_decimal_units(self):
        metrics, reason = self.decision(StorageSample(799_000_000, NOW, "test"), 1_000_000)
        self.assertIsNone(reason)
        self.assertEqual(metrics["storage_used_mb"], 799)
        self.assertEqual(metrics["projected_storage_mb"], 800)
        self.assertTrue(metrics["storage_warning"])

    def test_current_and_projected_stop(self):
        self.assertEqual(self.decision(StorageSample(850_000_000, NOW, "test"))[1], "storage_stop_threshold")
        self.assertEqual(self.decision(StorageSample(849_000_000, NOW, "test"), 1_000_000)[1], "projected_storage_stop_threshold")
        self.assertGreater(estimate_growth(5, 5, 5), estimate_growth(5, 5, 0))

    def test_unavailable_stale_or_invalid_data_stops(self):
        for sample in (
            None, StorageSample(0, NOW, "test"),
            StorageSample(1, NOW - timedelta(minutes=3), "test"),
            StorageSample(1, NOW + timedelta(minutes=3), "test"),
            StorageSample(1, NOW.replace(tzinfo=None), "test"),
        ):
            with self.subTest(sample=sample):
                self.assertEqual(self.decision(sample)[1], "storage_metric_unavailable_or_invalid")


if __name__ == "__main__":
    unittest.main()
