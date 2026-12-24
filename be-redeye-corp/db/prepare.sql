-- 초기화 계정으로 실행. 기존 역할의 암호나 권한은 변경하지 않음.
\set ON_ERROR_STOP on
\getenv app_password DB_PASSWORD
BEGIN;
SELECT NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'redeye_app') AS new_role \gset
\if :new_role
    CREATE ROLE redeye_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD :'app_password';
    CREATE SCHEMA poc AUTHORIZATION redeye_app;
    SELECT format('ALTER ROLE redeye_app IN DATABASE %I SET search_path = poc', current_database()) \gexec
\else
    DO $$
    BEGIN
        IF NOT EXISTS (
            SELECT FROM pg_roles r JOIN pg_namespace n ON r.oid = n.nspowner
            WHERE r.rolname = 'redeye_app' AND n.nspname = 'poc' AND r.rolcanlogin
              AND NOT (r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolbypassrls OR r.rolreplication)
        ) THEN
            RAISE EXCEPTION 'Existing role/schema mismatch. Check redeye_app and poc.';
        END IF;
    END $$;
\endif
COMMIT;
