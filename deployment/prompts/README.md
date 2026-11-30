# Deployment Phase Prompts

This directory contains executable Markdown prompts for each phase of the Document Copilot GCP deployment project, along with a resumption/reconciliation prompt.

## Execution Model
- Prompts are self-contained instructions intended to be manually invoked phase-by-phase.
- Each prompt specifies objectives, inputs, execution steps, acceptance criteria, and stopping conditions.
- Always check and update `deployment/PROJECT_STATE.md` and `deployment/PHASE_STATUS.md` during execution.

## Index of Prompts
1. `PHASE_00_BOOTSTRAP.md` - Repository safety, branch isolation, and project scaffolding.
2. `PHASE_01_AUDIT.md` - Technical audit of existing application, dependencies, and deployment.
3. `PHASE_02_ARCHITECTURE_AND_COST.md` - Target architecture, region selection, and free-tier cost modeling.
4. `PHASE_03_LOCAL_READINESS.md` - Containerization, local Docker/Compose verification, and environment templates.
5. `PHASE_04_GCP_FOUNDATION.md` - GCP project initialization, IAM, Artifact Registry, and budget limits.
6. `PHASE_05_DATABASE_AND_STORAGE.md` - Persistence strategy, database provisioning, and migrations.
7. `PHASE_06_BACKEND_DEPLOYMENT.md` - Cloud Run backend deployment and health check verification.
8. `PHASE_07_FRONTEND_DEPLOYMENT.md` - Frontend build, deployment (Cloud Run / Firebase Hosting), and ingress.
9. `PHASE_08_VERIFICATION_AND_HANDOVER.md` - End-to-end testing, observability, and handover documentation.
10. `RESUME_RECONCILE.md` - Protocol for safely resuming or reconciling state after interruptions.
