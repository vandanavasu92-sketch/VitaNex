BEGIN READ ONLY;
SELECT c.relname, s.n_live_tup, c.reltuples::bigint AS planner_estimate, s.last_analyze FROM pg_class c JOIN pg_stat_user_tables s ON s.relid=c.oid WHERE s.schemaname='public';
SELECT table_name,column_name,data_type FROM information_schema.columns WHERE table_schema='public' ORDER BY table_name,ordinal_position;
SELECT status,count(*) FROM public.notification GROUP BY status;
SELECT status,count(*) FROM public.scheduled_reading_occurrence GROUP BY status;
SELECT rolname,rolsuper,rolbypassrls,rolcanlogin FROM pg_roles WHERE rolname LIKE 'vitanex%';
COMMIT;
