# Phase 05: Database & Persistence Strategy

## Purpose
Provision and configure the non-production database, vector extension (`pgvector`), and any required storage assets under the zero-cost budget constraint, and run initial schema migrations.

## Acceptance Criteria
- Database instance provisioned or connected strictly adhering to ₹0/month budget constraint.
- `pgvector` extension and required indexes verified.
- Schema migrations executed cleanly (via Alembic) against the non-production database.
- Verification that zero production data or production credentials are used.
- Migration and connectivity validation receipts logged in `deployment/evidence/`.
- Updated status recorded in `deployment/PHASE_STATUS.md`.
