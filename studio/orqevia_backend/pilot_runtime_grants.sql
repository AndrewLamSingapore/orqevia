-- Run as migration owner or DBA ONLY in the dedicated Studio database.
-- oq_runtime must already exist: LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
-- NOINHERIT NOBYPASSRLS, with no role memberships or ownership.
BEGIN;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON SCHEMA public FROM oq_runtime;
GRANT USAGE ON SCHEMA public TO oq_runtime;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM oq_runtime;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM oq_runtime;
GRANT SELECT ON auth_user TO oq_runtime;
GRANT UPDATE (last_login) ON auth_user TO oq_runtime;
GRANT SELECT, INSERT, UPDATE, DELETE ON django_session TO oq_runtime;
GRANT SELECT, INSERT, UPDATE, DELETE ON workspace_application TO oq_runtime;
GRANT SELECT, INSERT, DELETE ON workspace_applicationversion TO oq_runtime;
GRANT USAGE ON SEQUENCE workspace_application_id_seq, workspace_applicationversion_id_seq TO oq_runtime;
COMMIT;
