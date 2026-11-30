# Phase 01: Existing Deployment & Architecture Audit

## Purpose
Systematically inspect and document the current application stack, dependencies, runtime requirements, existing deployment configuration, environment variables, and external service integrations to inform GCP target architecture without altering any working application code.

## Acceptance Criteria
- Full audit of backend dependencies, FastAPI routes, and ASGI runtime configuration.
- Full audit of frontend build configuration, environment variables, and client requirements.
- Verification and documentation of existing database schema, vector extension usage (`pgvector`), and migration mechanisms (Alembic).
- Verification of authentication and external storage provider integrations.
- Audit evidence collected and stored in `deployment/evidence/`.
- `deployment/PROJECT_STATE.md` updated with verified facts replacing `[UNKNOWN]` markers.
- Phase 1 findings documented and presented for user review before proceeding.
