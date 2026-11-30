# Phase 02: Architecture, Sizing & Cost Modeling

## Purpose
Design the target GCP deployment architecture that satisfies the recruiter-facing demo objective while strictly adhering to the ₹0/month out-of-pocket budget constraint and preserving existing application functionality.

## Acceptance Criteria
- Identification of lowest-cost technically compatible GCP region(s) supporting required free-tier services.
- Detailed component architecture specification (Compute: Cloud Run scale-to-zero, Container Registry: Artifact Registry free tier, Ingress/CDN options).
- Database and persistence architecture defined (evaluating free-tier options for Postgres and `pgvector`).
- Written cost model demonstrating ₹0 out-of-pocket budget compliance.
- Architecture specification and topology diagrams added to `deployment/architecture/`.
- Decisions recorded in `deployment/DECISIONS.md`.
- Architecture plan presented to user for explicit review and sign-off.
