# Phase 04: GCP Foundation & IAM Setup

## Purpose
Initialize GCP project configuration, enable strictly required APIs, configure budget alerts and quota boundaries, set up Artifact Registry, and configure least-privilege IAM service accounts with explicit user confirmation at every step.

## Acceptance Criteria
- Verified GCP project ID, active billing account, and user authentication.
- Explicit user approval obtained before enabling any GCP services or creating resources.
- Minimum necessary GCP APIs enabled (e.g. Cloud Run, Artifact Registry, Secret Manager).
- Artifact Registry repository created in target region within free tier limits.
- Least-privilege IAM service account configured for deployment runtime.
- Budget alert / notification channel configured to enforce ₹0 threshold.
- Foundation setup steps recorded in `deployment/CHANGELOG.md` and evidence stored in `deployment/evidence/`.
