# Workspace Guidelines: Document Copilot GCP Deployment

This file defines the mandatory operational constraints and guidelines for all agents and contributors working in this repository during the GCP deployment project.

## Operational Rules & Boundaries

1. **Preserve Existing Behavior:** This repository contains an existing, functional application. Do not break or degrade working application behavior.
2. **Branch Isolation:** All deployment work must remain strictly on `feature/gcp-deployment`. Never touch, merge into, or deploy directly from the production branch (`product-ui`).
3. **Environment & Data Isolation:** Never access, use, or connect to production secrets, production data, production databases, or production object storage.
4. **Strict Zero-Cost Budget:** Budget is ₹0/month out-of-pocket. Do not enable paid resources or upgrade billing tiers. Never provision billable cloud resources without explicit user approval.
5. **Evidence-Based Reasoning:** Claims must be grounded in repository or system evidence. Explicitly distinguish between `[VERIFIED]`, `[PROPOSED]`, and `[UNKNOWN]`.
6. **Phase Discipline:** Execute work strictly one phase at a time. Stop and review at the end of each phase before proceeding.
7. **Read State First:** Read deployment state files in `deployment/` before beginning any phase or resuming work.
8. **Credential Safety:** Never commit secrets, credentials, API keys, or `.env*` environment files.
9. **Quality Gate:** Review git diffs and execute relevant tests before proposing commits.
