-- =============================================================================
-- Document Copilot: Supabase Operator Database Setup Script
-- Target: Production Supabase PostgreSQL 15+
-- Project Ref: pmlsaeajgwdmheciuvgz
-- Runtime Connection Username: dcopilot_app.pmlsaeajgwdmheciuvgz
-- Execution Context: Supabase Dashboard SQL Editor (runs as 'postgres')
-- Role: Must be run once by project administrator before deploying backend
-- =============================================================================

-- 1. Create dedicated non-superuser login role with fail-closed password guard
--
-- CRITICAL OPERATOR INSTRUCTIONS:
-- 1. Replace 'REPLACE_WITH_OPERATOR_GENERATED_STRONG_PASSWORD' below with a secure
--    random password (32+ characters, alphanumeric and symbols).
-- 2. Store this password securely for injection into GCP Secret Manager as APP_DATABASE_URL.
-- 3. If the role 'dcopilot_app' already exists, this script validates its security
--    attributes (LOGIN, NOSUPERUSER, NOBYPASSRLS, NOINHERIT) WITHOUT resetting or
--    rotating the existing password, preventing accidental runtime outages on rerun.
DO $$
DECLARE
    -- Supply the secure random password here:
    v_password text := 'REPLACE_WITH_OPERATOR_GENERATED_STRONG_PASSWORD';
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'dcopilot_app') THEN
        -- Fail closed if operator forgot to replace the placeholder or password is too short (< 32 chars)
        IF v_password = 'REPLACE_WITH_OPERATOR_GENERATED_STRONG_PASSWORD' OR length(v_password) < 32 THEN
            RAISE EXCEPTION 'SAFETY ABORT: Operator must replace v_password with a secure password (>= 32 chars) before executing this script.';
        END IF;

        EXECUTE format(
            'CREATE ROLE dcopilot_app WITH LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT;',
            v_password
        );
        RAISE NOTICE 'Role dcopilot_app created successfully with NOINHERIT and NOBYPASSRLS.';
    ELSE
        -- If role already exists, enforce security attributes WITHOUT modifying/rotating the existing password
        ALTER ROLE dcopilot_app WITH
            LOGIN
            NOSUPERUSER
            NOCREATEDB
            NOCREATEROLE
            NOBYPASSRLS
            NOINHERIT;
        RAISE NOTICE 'Role dcopilot_app already exists. Verified security attributes without altering existing password.';
    END IF;
END $$;

-- 2. Grant role membership in authenticated (authorizes SET LOCAL ROLE authenticated)
GRANT authenticated TO dcopilot_app;

-- 3. Schema Usage & Defensive Creation Prevention
GRANT USAGE ON SCHEMA public TO dcopilot_app;
REVOKE CREATE ON SCHEMA public FROM dcopilot_app;

-- 4. Defensive Privileges Revocation
-- dcopilot_app has zero direct table or sequence permissions; all access occurs
-- only after executing 'SET LOCAL ROLE authenticated' within transaction scope.
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM dcopilot_app;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM dcopilot_app;

-- 5. Verification Query
-- Displays role configuration in the Supabase SQL Editor Results panel.
SELECT
    r.rolname,
    r.rolcanlogin,
    r.rolinherit,
    r.rolsuper,
    r.rolbypassrls,
    ARRAY(
        SELECT b.rolname
        FROM pg_auth_members m
        JOIN pg_roles b ON m.roleid = b.oid
        WHERE m.member = r.oid
    ) AS member_of
FROM pg_roles r
WHERE r.rolname = 'dcopilot_app';
