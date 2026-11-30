# Phase 4: GCP Cost Modeling, Billing Safety & Risk Analysis

- **Date:** 2026-11-18
- **Branch:** `feature/gcp-deployment`
- **Document Version:** 1.2.0 (Firebase Blaze Plan Billing Correction & Nuanced Cost Dimensions)
- **Cost Verdict:** **EXPECTED ₹0 WITH BILLING AND AVAILABILITY RISK**
- **Strict Compliance Statement:** ₹0 is an operational target, **never a guarantee**. No resource configuration mathematically guarantees zero cost. Cloud providers may alter terms or billing rules, free-tier quotas are aggregated across all projects on the billing account, and budget alerts do not throttle or halt spending.

---

## 1. Verified GCP Always Free Allowances & Official Documentation Citations

All allowances below have been verified against official Google Cloud pricing documentation as of **November 2026**:

### 1.1 Google Cloud Run (Request-Based Billing & Independent Dimensions)
- **Official Documentation:** [Google Cloud Run Pricing](https://cloud.google.com/run/pricing) (Accessed: 2026-11-18)
- **Always Free Monthly Allowance (Tier 1 Regions, e.g. `us-central1`):**
  - **Requests:** 2.0 million requests per month free.
  - **vCPU-Seconds:** **180,000 vCPU-seconds** per month free (~50 hours of continuous 1-vCPU processing).
  - **Memory (GiB-Seconds):** **360,000 GiB-seconds** per month free (~100 hours of 1 GiB or ~200 hours of 512 MiB processing).
  - **Internet Egress:** 1.0 GB outbound data transfer free per month (from North America).
- **Independent Billing Dimensions:**
  - CPU and memory are billed as **independent dimensions** ($0.00002400/vCPU-s and $0.00000250/GiB-s).
  - While 512 MiB consumes $0.5\text{ GiB-sec}$ per second of execution, 1 GiB consumes $1.0\text{ GiB-sec}$ per second.
  - Moving from 512 MiB to 1 GiB **is not guaranteed to have zero additional cost**: if vCPU-seconds exceed the 180,000 allowance, or if idle/concurrency allocations extend container active time, running at 1 GiB consumes memory quota at double the rate of 512 MiB, increasing overage liability.
- **Billing Account Aggregation:** These allowances are pooled across **all projects** sharing the same Google Cloud Billing Account.

### 1.2 Google Cloud Build
- **Official Documentation:** [Cloud Build Pricing](https://cloud.google.com/build/pricing) (Accessed: 2026-11-18)
- **Always Free Monthly Allowance:**
  - **Build Minutes:** **2,500 build-minutes per month** free across the billing account.
  - **Eligible Machine Type:** Applicable strictly to **`e2-standard-2`** instances running in the **default worker pool**.
  - **Overage Rate:** $0.003–$0.006 per build-minute for `e2-standard-2` once the 2,500-minute pool is exhausted.

### 1.3 Google Cloud Secret Manager
- **Official Documentation:** [Secret Manager Pricing](https://cloud.google.com/secret-manager/pricing) (Accessed: 2026-11-18)
- **Always Free Monthly Allowance:**
  - **Active Secret Versions:** **6 active secret versions** free across the billing account.
  - **Access Operations:** **10,000 access operations** free per month across the billing account.
  - **Overage Rate:** $0.06 per active secret version per month; $0.03 per 10,000 access operations.

### 1.4 Google Artifact Registry (Storage & Sizing Estimates)
- **Official Documentation:** [Artifact Registry Pricing](https://cloud.google.com/artifact-registry/pricing) (Accessed: 2026-11-18)
- **Always Free Monthly Allowance:**
  - **Storage:** **0.5 GiB-month (512 MiB)** free storage aggregated across the billing account.
  - **Overage Rate:** $0.10 per GiB-month for storage exceeding 0.5 GiB.
- **Image Size Estimation & Retention Caveat:**
  - Local backend container is 619 MB uncompressed, which compresses to `[ESTIMATED]` **~170–190 MiB** in Artifact Registry.
  - Retaining 2 revisions (`keep-count=2`) is estimated at ~$2 \times 180\text{ MiB} \approx 360\text{ MiB}$ (0.35 GiB).
  - **No Guarantee:** It **cannot be guaranteed that two images will definitely fit within 0.5 GiB**. Actual storage depends on Google Artifact Registry layer compression formats and deduplication across revisions. Image sizes remain estimates until empirically measured.

### 1.5 Firebase Hosting (Blaze Plan with No-Cost Usage Allowances, NOT Spark)
- **Official Documentation:** [Firebase Pricing Plans](https://firebase.google.com/docs/projects/billing/firebase-pricing-plans) (Accessed: 2026-11-18)
- **Automatic Blaze Upgrade:** Cloud Run requires an active Cloud Billing account. Linking billing to the shared Google Cloud project **automatically upgrades the Firebase project to the Blaze (Pay as you go) plan**. It is not possible to run Firebase Hosting on the Spark plan within a project that has billing enabled.
- **No-Cost Usage Allowances on Blaze:**
  - **Storage:** **10 GB** static storage free per project.
  - **Data Transfer (Egress):** **360 MB/day** (~10.8 GB/month) free.
- **Critical Billing Exposure & Overage Pricing:**
  - Unlike the Spark plan (which strictly hard-caps transfer when limits are reached without charging), the **Blaze plan automatically bills usage beyond the no-cost allowances**.
  - Storage overage: **$0.026/GB/month**.
  - Data transfer overage: **$0.15/GB**.
  - Overage risk: Unanticipated traffic spikes or automated scraping could exceed 360 MB/day, generating out-of-pocket charges.

### 1.6 External API Usage: OpenAI / OpenRouter
- **Documentation:** [OpenAI Pricing](https://openai.com/api/pricing) / [OpenRouter Pricing](https://openrouter.ai/docs#models)
- **Billing Notice:** External LLM and embedding API calls (`OPENAI_API_KEY`) operate under a completely separate billing arrangement from Google Cloud. If using paid models (e.g. `openai/text-embedding-3-small` or paid chat models), charges are billed directly by OpenAI or OpenRouter. Using `openrouter/free` models avoids model fees but is subject to third-party availability and rate limits.

---

## 2. Realistic Cost Modeling for Document Copilot

| Component | Provisioned / Expected Usage | Free Tier Allowance | Utilization of Free Tier | Expected Monthly Cost |
|---|---|---|---|---|
| **Cloud Run vCPU** | ~1,000 vCPU-seconds | 180,000 vCPU-sec | 0.55% | **₹0.00** |
| **Cloud Run Memory (512 MiB)** | ~500 GiB-seconds | 360,000 GiB-sec | 0.14% | **₹0.00** |
| **Cloud Run Requests** | ~500 requests | 2,000,000 requests | 0.03% | **₹0.00** |
| **Artifact Registry Storage** | `[ESTIMATED]` ~0.35 GiB (2 revisions) | 0.50 GiB (512 MiB) | ~70.0% | **₹0.00 (Pending Measurement)** |
| **Secret Manager Versions** | Exactly 2 active versions | 6 active versions | 33.3% | **₹0.00** |
| **Cloud Build (e2-standard-2)** | ~5 build-minutes | 2,500 build-min / mo | 0.20% | **₹0.00** |
| **GCP Internet Egress** | ~15 MB | 1,000 MB (1 GB) | 1.50% | **₹0.00** |
| **Firebase Hosting (Blaze)** | ~200 MB / mo | 10,800 MB / mo (360 MB/day) | 1.85% | **₹0.00 (Overage Risk)** |
| **Supabase Free DB & Auth** | ~25 MB DB, <50 users | 500 MB DB, 50k MAUs | 5.00% | **₹0.00** |
| **TOTAL EXPECTED** | - | - | - | **₹0.00 / month (Target)** |

---

## 3. Explicit Cost Safety Realities & Risk Register

To ensure production engineering rigor, the following operational realities are explicitly recognized:

1. **`max-instances` Is NOT a Spending Cap:**
   Configuring `max-instances=2` limits concurrency and bounds maximum throughput, but it does **not cap total spend**. Two instances running continuously under sustained traffic can consume up to 2 * 3,600 * 24 * 30 = 5,184,000 vCPU-seconds in a month, exceeding the 180,000 free vCPU-second limit. Scale-to-zero (`min-instances=0`) ensures idle instances do not run, but active traffic drives billing.
2. **Budget Alerts Do NOT Halt or Throttle Services:**
   Google Cloud Billing Budgets send email notifications at configured thresholds (e.g. 50%, 90%, 100% of ₹1.00). **They do not terminate instances, revoke network access, or disable APIs.** Services continue to run and accumulate charges until manually stopped by the operator.
3. **Shared Quotas Across Billing Account:**
   Free-tier allowances for Secret Manager (6 versions), Artifact Registry (0.5 GiB), Cloud Run (180k vCPU-sec, 360k GiB-sec), and Cloud Build (2,500 min) are pooled across **all projects linked to the same billing account**. Any consumption by other projects directly reduces the available headroom for Document Copilot.
4. **Network Egress Charges Beyond 1 GB:**
   Internet egress from `us-central1` is free for the first 1 GB/month. If unexpected traffic surges cause egress to exceed 1 GB, subsequent data transfer is billed at $0.12/GB (~₹10/GB).
5. **Firebase Blaze Plan Bandwidth Overage Risk:**
   Because Cloud Run requires a billing account, the project runs on the Blaze plan. Firebase Hosting provides no-cost allowances (10 GB storage, 360 MB/day egress), but does **not hard-cap**. If an automated scanner, crawler, or malicious actor triggers traffic exceeding 360 MB in a day, Firebase automatically bills data transfer at $0.15/GB.
6. **Independent Memory Dimension Billing & Sizing Risk (512 MiB vs. 1 GiB):**
   Upgrading Cloud Run to 1 GiB doubles memory consumption rate ($1.0\text{ GiB-sec/s}$ vs. $0.5\text{ GiB-sec/s}$). While 1 GiB is technically within the 360,000 GiB-second free tier assuming normal traffic, moving from 512 MiB to 1 GiB is **never guaranteed to have zero additional cost**. If request volume surges or instances remain warm, memory quota burns down twice as fast, increasing exposure to $0.00000250/GiB-s charges.
7. **Artifact Registry Layer Compression & Retention Uncertainty:**
   Two image revisions are estimated at ~360 MiB (`keep-count=2`), but **cannot be guaranteed to fit within 0.5 GiB (512 MiB)** until actual compressed layer storage is empirically measured in GCP Artifact Registry. If layer deduplication fails or image complexity increases, two revisions could exceed 512 MiB, incurring $0.10/GiB-mo storage fees.
8. **Logging Ingestion & Storage:**
   Cloud Logging includes 50 GiB/month of free ingestion. While Document Copilot produces minimal structured logs (<50 MB/mo), runaway debug loops or verbose logging can consume quota.
9. **Secret Version Accumulation:**
   If secrets are rotated without deleting deprecated versions, exceeding 6 active versions triggers a recurring fee of $0.06/month per version (~₹5.00/mo).
10. **External LLM / Embedding Charges:**
    OpenAI and OpenRouter API calls are billed independently of Google Cloud. A valid, funded payment method or promotional credits on OpenRouter/OpenAI are required if paid models are invoked.

---

## 4. Defense-in-Depth Cost Management Strategy

Because mathematical guarantees are impossible in cloud environments, Document Copilot adopts a multi-layered defense strategy:

```
Layer 1: Architecture Choice
  └── Static assets offloaded to Firebase Hosting on Blaze plan with no-cost allowances (10 GB storage, 360 MB/day transfer).
  └── Artifact Registry stores backend container only (not frontend).

Layer 2: Hard Resource Boundaries
  └── min-instances=0: True scale-to-zero during inactivity.
  └── max-instances=2: Prevents runaway horizontal scaling during traffic spikes.
  └── timeout=300s: Prevents stuck requests from consuming compute.

Layer 3: Storage Pruning
  └── keep-count=2 on Artifact Registry: Retains current and 1 previous image ([ESTIMATED] ~360 MiB total),
      preserving rollback capability while targeting 512 MiB limit (subject to empirical measurement in Phase 6).

Layer 4: Continuous Telemetry
  └── ₹1.00 threshold budget notification alert configured in Phase 4.
  └── Manual review of billing dashboard before and after recruiter demonstration sessions.
```
