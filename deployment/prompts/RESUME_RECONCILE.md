# Resumption & Reconciliation Protocol

## Purpose
Safely resume deployment operations after a break, session restart, or unexpected interruption. Verify repository, Git, and cloud state against local tracking documents before making any changes.

## Execution Checklist
1. **Git State Verification:**
   - Confirm current branch is `feature/gcp-deployment`.
   - Ensure working tree contains no uncommitted application code modifications.
   - Verify upstream/remote tracking status.
2. **Project State Check:**
   - Read `GEMINI.md` to refresh operational constraints and ₹0 budget rules.
   - Read `deployment/PROJECT_STATE.md` and `deployment/PHASE_STATUS.md` to identify the last completed phase and the current active phase.
3. **Cloud Resource Check:**
   - Run read-only CLI commands (`gcloud run services list`, etc.) to verify what cloud resources actually exist versus what is documented.
   - Verify that no unexpected billable resources are running.
4. **Reconciliation:**
   - If drift exists between code, state files, and cloud resources, update `deployment/PROJECT_STATE.md` and log discrepancies in `deployment/RISKS_AND_BLOCKERS.md`.
   - Obtain user approval on the reconciled state before proceeding with the next phase task.
