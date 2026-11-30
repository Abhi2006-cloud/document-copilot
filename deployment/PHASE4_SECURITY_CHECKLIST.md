# Phase 4: GCP Security Checklist & Least-Privilege Architecture

- **Date:** 2026-11-18
- **Branch:** `feature/gcp-deployment`
- **Document Version:** 1.2.0 (Firebase Blaze Plan Alignment & Cost Dimension Bounds)
- **Scope:** Security foundation, IAM permissions, network boundaries, container security, and secret handling.
- **Related Documents:**
  - Plan: [PHASE4_GCP_FOUNDATION_PLAN.md](file:///Users/abhisuryawanshi/DCopilot/deployment/PHASE4_GCP_FOUNDATION_PLAN.md)
  - Cost & Safety: [PHASE4_COST_ANALYSIS.md](file:///Users/abhisuryawanshi/DCopilot/deployment/PHASE4_COST_ANALYSIS.md)
  - Architecture: [OPTION_B_REVISED_RLS_DESIGN.md](file:///Users/abhisuryawanshi/DCopilot/deployment/architecture/OPTION_B_REVISED_RLS_DESIGN.md)

---

## 1. Project & Administrative Isolation

- [ ] **Dedicated GCP Project:** The project used for this deployment is newly created and isolated from any production workloads or existing infrastructure.
- [ ] **Zero Production Secret Exposure:** Production Railway and production Supabase credentials are not present in any deployment configuration, `.env` file, or command parameter.
- [ ] **No Cross-Project IAM Inheritances:** The project does not inherit organization-level policies or permissive default service account bindings (`<project-number>-compute@developer.gserviceaccount.com` has its default editor permissions revoked or unused).

---

## 2. Service Account & IAM Least-Privilege Matrix

To adhere strictly to the principle of least privilege, Document Copilot creates a dedicated, unprivileged runtime service account:

### 2.1 Service Account Definition
- **Account Name:** `dcopilot-runner`
- **Email:** `dcopilot-runner@<project-id>.iam.gserviceaccount.com`
- **Description:** Runtime identity for Document Copilot Cloud Run backend service.

### 2.2 Permissions Matrix

| Identity | Role | Scope | Purpose |
|---|---|---|---|
| `dcopilot-runner` | `roles/secretmanager.secretAccessor` | **Resource-level only** (`DATABASE_URL`, `OPENAI_API_KEY`) | Allows Cloud Run to read the 2 secret values on container startup. |
| `dcopilot-runner` | `roles/logging.logWriter` | Project-level (automatic default) | Allows container to write structured JSON logs to Cloud Logging. |
| **Deployer** (User Account) | `roles/run.admin` | Project-level | Create, update, and manage Cloud Run revisions. |
| **Deployer** (User Account) | `roles/artifactregistry.admin` | Project-level | Create repositories, push images, configure cleanup policies. |
| **Deployer** (User Account) | `roles/secretmanager.admin` | Project-level | Create and version secrets. |
| **Deployer** (User Account) | `roles/iam.serviceAccountUser` | Scoped to `dcopilot-runner` | Allows deployer to assign `dcopilot-runner` to the Cloud Run service. |

### 2.3 Prohibited Permissions & Anti-Patterns
- ❌ **NO Project-Level Secret Accessor:** `dcopilot-runner` MUST NOT have `roles/secretmanager.secretAccessor` at the project level.
- ❌ **NO Editor / Owner Roles:** Neither service accounts nor build pipelines should possess `roles/editor` or `roles/owner`.
- ❌ **NO Cloud SQL Admin:** Database is hosted on Supabase; Cloud SQL APIs and permissions must remain disabled.
- ❌ **NO Storage Admin:** Application stores files in PostgreSQL; Cloud Storage admin permissions must remain disabled.

---

## 3. Network & Ingress Security

### 3.1 Cloud Run Ingress Settings
- **Ingress Policy:** `all` (Allow direct internet traffic).
- **Justification:** Required for global recruiters and interviewers to access the FastAPI backend API and SSE streaming endpoints without requiring a paid Cloud Load Balancer or custom reverse proxy.
- **DDoS / Flood Protection:** Guarded by `max-instances=2` and `concurrency=80` to prevent runaway compute or cost spikes.

### 3.2 Cloud Run Egress Settings
- **Egress Policy:** Default Public Internet Gateway over IPv4.
- **Justification:** Direct connection to Supabase Session Pooler (`aws-0-us-east-1.pooler.supabase.com:5432`) and OpenRouter/OpenAI API endpoints.
- ❌ **NO Serverless VPC Access Connector / Cloud NAT:** Avoided because VPC Access Connectors require dedicated underlying VM instances that bill continuous baseline charges (~$35–$45/month), violating the strict ₹0 budget target.

### 3.3 CORS Configuration
- **Allowed Origins (`ALLOWED_ORIGINS`):**
  - Cloud Run CORS middleware strictly validates browser origins.
  - Production values allowed: `https://<firebase-project-id>.web.app`, `https://<firebase-project-id>.firebaseapp.com`.
  - Wildcard (`*`) origins are prohibited when credentials (`allow_credentials=True`) are enabled.

---

## 4. Container & Runtime Security

- [x] **Non-Root Execution:** Verified in Phase 3. Container executes as unprivileged user `appuser` (UID 10001, GID 10001).
- [x] **Minimal Attack Surface:** Multi-stage Dockerfile verified in Phase 3. Package managers (`uv`, `uvx`), compilers, and intermediate wheel caches are completely removed from the runner stage.
- [x] **Read-Only Code Base:** Source code and virtual environment inside `/app` are owned by `appuser:appgroup` with no external world-writable permissions.
- [ ] **Liveness Probe Separation:** Cloud Run startup and liveness probes query `/health` (in-memory endpoint), preventing cold-start failure or database lock contention during instance scaling.

---

## 5. Secret Management & Credential Hygiene

- [x] **No Hardcoded Secrets:** `git grep` audits confirmed zero API keys, passwords, or service-role keys committed to version control.
- [x] **Clean Templates:** `backend/.env.example` provides safe placeholders with zero real secrets.
- [ ] **Runtime Secret Delivery:** Secrets are mounted directly from Secret Manager into Cloud Run container environment variables using native Secret Manager integration (`secretKeyRef`).
- [ ] **Log Scrubbing:** Application logs emitted via `structlog` must never print the raw `DATABASE_URL` (which contains the pooler password) or JWT tokens.

---

## 6. Security Sign-off Checklist for Phase 4

| Check Item | Requirement | Verification Method | Status |
|---|---|---|---|
| Project Isolation | Dedicated GCP Project ID | Operator attestation | Pending Operator Input |
| Secret Accessor Scope | Scoped strictly to 2 application secrets | `gcloud secrets get-iam-policy` | Planned for Phase 5 |
| Non-Root Container | Process runs as UID 10001 | Docker execution receipt | **Verified in Phase 3** |
| Zero Paid Resources | No Cloud SQL, No VPC Connectors, No Load Balancers | API inspection | Planned for Phase 4/5 |
| Ingress Hardening | `max-instances=2`, `min-instances=0` | Service YAML inspection | Planned for Phase 6 |
| CORS Whitelist | Restricted to Firebase Hosting origin | Config audit | Planned for Phase 6/7 |
