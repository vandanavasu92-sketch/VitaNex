BEGIN READ ONLY;
DO $$ BEGIN IF current_database() <> 'vitanex_performance_test' THEN RAISE EXCEPTION 'Wrong database'; END IF; END $$;
SELECT current_database(),pg_size_pretty(pg_database_size(current_database()));
SELECT count(*) AS tables FROM pg_stat_user_tables WHERE schemaname='public';
SELECT count(*) AS indexes,count(*) FILTER (WHERE NOT i.indisvalid OR NOT i.indisready) AS invalid FROM pg_index i JOIN pg_class c ON c.oid=i.indrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public';
SELECT 'patient' AS table_name,count(*) FROM public.patient UNION ALL SELECT 'vital_reading',count(*) FROM public.vital_reading UNION ALL SELECT 'scheduled_reading_occurrence',count(*) FROM public.scheduled_reading_occurrence UNION ALL SELECT 'reading_context',count(*) FROM public.reading_context UNION ALL SELECT 'notification',count(*) FROM public.notification;
SELECT count(*) AS policies FROM pg_policies WHERE schemaname='public';
COMMIT;
