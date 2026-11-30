# Phase 06: Backend Deployment & Health Verification

## Purpose
Build, push, and deploy the FastAPI backend container to GCP Cloud Run, configure runtime environment variables securely via Secret Manager, and verify operational health.

## Acceptance Criteria
- Backend container image built and pushed to Artifact Registry.
- Cloud Run service deployed with scale-to-zero configuration (min instances = 0) to avoid idle cost.
- Secure environment injection using Secret Manager or Cloud Run env vars without commiting secrets.
- Backend health check (`/health` or `/docs`) returns HTTP 200 OK.
- Database connectivity and API functionality validated via synthetic test query.
- Cloud Run logs and deployment outputs captured in `deployment/evidence/`.
- User review and acceptance before proceeding to frontend deployment.
