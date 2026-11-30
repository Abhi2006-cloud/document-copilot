# Deployment Evidence Directory

This directory stores raw command outputs, audit traces, CLI execution logs, and verification artifacts gathered during deployment phases.

## Guidelines
- Store non-volatile command outputs and verification receipts here.
- Sanitize all tokens, passwords, private keys, and secrets before writing to this directory.
- Name files descriptively by phase, e.g.:
  - `phase01_audit_findings.json`
  - `phase06_health_check_curl.txt`
