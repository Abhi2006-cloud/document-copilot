# Phase 00: Bootstrap & Protective Setup

## Purpose
Safely isolate the deployment workflow on a dedicated Git branch, establish persistent repository operational instructions, initialize project memory and tracking files, and record all fixed deployment constraints without modifying existing application code or cloud resources.

## Acceptance Criteria
- Verified current production branch using remote configuration and git history.
- Branch `feature/gcp-deployment` created from the verified production branch.
- Root `GEMINI.md` created with core operational and zero-cost constraints.
- Project tracking files (`PROJECT_STATE.md`, `PHASE_STATUS.md`, `CHANGELOG.md`, `DECISIONS.md`, `RISKS_AND_BLOCKERS.md`) initialized.
- Evidence, prompt, and architecture directories established.
- No existing application files, Dockerfiles, or production configurations modified.
- User review and approval obtained before committing.
