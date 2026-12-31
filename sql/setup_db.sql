-- One-time database setup. Run as the postgres superuser:
--   & "C:\Program Files\PostgreSQL\18\bin\psql.exe" -U postgres -h localhost -f sql\setup_db.sql
-- Safe to re-run: every statement checks whether the object already exists.

-- Ask for the new role's password in your own terminal (it never goes through chat or a file).
\prompt 'Choose a password for the job_scraper role: ' job_pw

-- Dedicated login role for the pipeline. Not a superuser, so it can only touch its own database.
-- format(... %L) quotes the password safely as a SQL literal.
SELECT format('CREATE ROLE job_scraper LOGIN PASSWORD %L', :'job_pw')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'job_scraper')
\gexec

-- Separate database so nothing touches your other Postgres data.
SELECT 'CREATE DATABASE job_scraper OWNER job_scraper'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'job_scraper')
\gexec

\connect job_scraper

-- One schema per ELT stage.
CREATE SCHEMA IF NOT EXISTS raw     AUTHORIZATION job_scraper;  -- payloads exactly as received
CREATE SCHEMA IF NOT EXISTS staging AUTHORIZATION job_scraper;  -- dbt: renamed and typed per source
CREATE SCHEMA IF NOT EXISTS marts   AUTHORIZATION job_scraper;  -- dbt: final tables for the dashboard
