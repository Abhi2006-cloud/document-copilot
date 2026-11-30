# Document Copilot — Technical Architecture & Project Overview

This document provides a comprehensive, ground-truth architectural analysis of the **Document Copilot** codebase. Every section is based strictly on the implemented code, configuration files, schemas, and tests in this repository.

---

## 1. Project Summary

### 1.1 Name & Purpose
- **Project Name:** Document Copilot (`DCopilot`)
- **Repository Package Names:** `document-copilot-backend` (v0.1.0) and `document-copilot-frontend` (v0.1.0)
- **Primary Purpose:** An internal AI research assistant designed for investment analysts at Driftwood Capital (a fictional independent investment research firm) to query SEC 10-K filings using plain English and receive factually grounded answers with verified, interactive citations down to the verbatim SEC text passage and EDGAR source URL.

### 1.2 Problem It Solves
- **Intake Bottleneck:** Financial analysts spend considerable time reading 100+ page SEC 10-K and 10-Q reports to extract key figures, segment revenue breakdowns, and risk disclosures.
- **Hallucination Risk:** Off-the-shelf generative LLMs hallucinate financial metrics, confuse fiscal years, or cite unverified web information. Document Copilot forces strict grounding by combining hybrid semantic + lexical retrieval with a deterministic Grounding Validator that cross-checks all inline claims against the underlying database chunks before rendering citations.

### 1.3 Target Users
- Investment analysts, equity research associates, and portfolio managers querying annual corporate disclosures (covering AAPL, MSFT, NVDA, AMZN, and GOOGL).

### 1.4 Current Status
- **Backend Service:** **Fully Working.** All 44 automated tests pass (`pytest` passes 44/44 in 8.8s). Hybrid retrieval, Reciprocal Rank Fusion (RRF), PydanticAI tool calling, JWT validation, and the grounding validator are fully implemented and tested.
- **Frontend SPA:** **Fully Working.** Production build succeeds (`tsc -b && vite build` succeeds in 1.24s). Reactive chat interface, Supabase email auth, thread management, inline bracketed citation rendering `[N]`, and the interactive citation inspection drawer are fully functional.
- **Database & Migrations:** **Fully Working.** Alembic revisions `001_initial_schema` and `002_rls_policies` declare all 6 tables, pgvector HNSW indexing, PostgreSQL generated `tsvector` columns, and 14 Row-Level Security (RLS) policies.
- **Data Ingestion:** **Fully Working.** Local EDGAR downloader (`data/download.py`) and ingestion CLI (`backend/ingest/ingest_corpus.py`) support batch HTML parsing, section-aware chunking, vector embedding, and idempotent upserts.
- **Partially Built / Broken Parts:** None found broken. Streaming token output over Server-Sent Events (SSE) is not yet implemented (responses are returned synchronously upon turn completion via HTTP POST).

---

## 2. Tech Stack

### 2.1 Backend Stack & Libraries

| Category | Technology | Version | Purpose in Codebase |
|---|---|---|---|
| **Runtime** | Python | `>=3.12` | Core backend runtime environment |
| **Framework** | FastAPI | `0.146.0` | High-performance ASGI REST API framework (`backend/app/main.py`) |
| **ASGI Server** | Uvicorn (`[standard]`) | `0.54.0` | Production ASGI web server running FastAPI |
| **AI / Agent Engine** | PydanticAI | `2.57.0` | Type-safe LLM agent orchestration with native dependency injection (`RunContext`) |
| **Data Validation** | Pydantic / Pydantic Settings | `2.14.1` / `2.16.0` | Strict data validation and environment configuration (`backend/app/config.py`) |
| **Database ORM** | SQLAlchemy | `2.1.5` | Declarative models and session management (`backend/app/database/models.py`) |
| **Database Migrations** | Alembic | `1.20.0` | Database schema migrations and RLS DDL (`backend/alembic/`) |
| **Postgres Driver** | Psycopg (`[binary]`) | `3.3.6` | Modern async/sync PostgreSQL driver |
| **Vector Extension** | pgvector | `0.5.1` | Python SQLAlchemy binding for `pgvector` data type and `<=>` operator |
| **LLM & Embeddings SDK**| OpenAI Python SDK | `3.35.1` | Universal client for OpenAI / OpenRouter endpoints |
| **Auth & DB Client** | Supabase Python SDK | `2.33.0` | JWT verification and async Supabase client helper (`backend/app/database/supabase.py`) |
| **HTTP Client** | HTTPX | `0.28.1` | Outbound HTTP requests for embeddings and tests |
| **Structured Logging** | Structlog | `26.1.0` | Structured JSON and contextual logging (`backend/app/main.py`) |
| **Testing** | Pytest | `9.1.1` | Unit and integration test suite (`backend/tests/`) |
| **Linter / Formatter** | Ruff | `0.17.1` | Fast Python code linting and formatting |
| **Build Backend** | Hatchling | `1.32.4` | PEP 517 build backend for wheel distribution |
| **Package Manager** | Astral `uv` | Latest | High-speed dependency resolver and virtual environment manager (`uv.lock`) |

### 2.2 Frontend Stack & Libraries

| Category | Technology | Version | Purpose in Codebase |
|---|---|---|---|
| **Runtime & Bundler** | Vite | `^6.1.0` | Fast dev server with Hot Module Replacement and production bundler |
| **Framework** | React / React-DOM | `^18.3.1` | Single-Page Application UI library |
| **Language** | TypeScript | `~5.7.2` | Static type checking and strict compiler guarantees |
| **Routing** | React Router DOM | `^7.1.5` | Installed routing dependency (app root conditionally switches Auth/Chat views) |
| **Styling** | Tailwind CSS / Vite Plugin | `^4.0.6` | Utility-first CSS styling using Vite Tailwind v4 integration |
| **Class Utilities** | `clsx` + `tailwind-merge` | `^2.1.1` / `^3.0.1` | Conditional styling helper function `cn()` (`frontend/src/lib/utils.ts`) |
| **Icons** | Lucide React | `^0.475.0` | Clean financial terminal iconography (`FileText`, `ShieldCheck`, `Bot`, `User`, etc.) |
| **Auth & Client SDK** | `@supabase/supabase-js` | `^2.48.1` | Browser authentication listener and token session manager |
| **Package Manager** | pnpm | `v12.18.0` / Latest | Fast, space-efficient Node package manager (`pnpm-lock.yaml`) |

### 2.3 Database, Hosting, and Third-Party Services
- **Primary Database:** Supabase PostgreSQL with `pgvector` extension (storing vector embeddings, user profiles, chat threads, messages, citations, source filings, and generated text search vectors).
- **Authentication Service:** Supabase Auth (Email + Password signup and session token issuance).
- **LLM Provider:** OpenRouter API (`https://openrouter.ai/api/v1`) using `openrouter/free` (or direct OpenAI API).
- **Embedding Provider:** OpenAI API (`text-embedding-3-small` generating 1536-dimensional vectors via OpenRouter or direct OpenAI).
- **Data Source:** SEC EDGAR system (`data.sec.gov/submissions/` and `www.sec.gov/Archives/edgar/data/`).
- **Hosting / Deployment Target:** Railway (multi-stage Docker containers with dynamic `$PORT` bindings: backend runs FastAPI on Python 3.12 slim; frontend serves static assets via Nginx on Alpine).

---

## 3. Folder Structure

```text
DCopilot/
├── AGENTS.md                          # Master instructions and conventions for coding agents
├── README.md                          # Project documentation and quickstart instructions
├── PROJECT_UNDERSTANDING.md           # Architecture deep-dive and technical interview guide
├── data/                              # SEC dataset management and scripts
│   ├── download.py                    # Standalone script to download SEC 10-K HTML filings via EDGAR
│   ├── README.md                      # Guidance on filing formats and rate limits
│   └── downloads/                     # Downloaded filings directory (HTML files gitignored)
│       └── manifest.json              # Catalog index of all downloaded 10-K filings with accession numbers
├── docs/                              # Project specifications and runbooks
│   ├── architecture.md                # System architectural blueprint and data flow specifications
│   ├── client-brief.md                # Driftwood Capital client brief and requirements
│   └── guides/                        # Operational guides
│       ├── backend-setup.md           # Backend environment configuration and runbook
│       ├── frontend-setup.md          # Frontend guidelines and component notes
│       ├── supabase-setup.md          # Supabase project initialization and RLS guidance
│       └── deployment.md              # Railway production deployment instructions
├── backend/                           # FastAPI service and retrieval engine
│   ├── pyproject.toml                 # Backend dependencies, tools, and pytest configurations
│   ├── uv.lock                        # Pinned dependency lockfile
│   ├── alembic.ini                    # Database migration configuration
│   ├── Dockerfile                     # Multi-stage production container definition for FastAPI
│   ├── alembic/                       # Database migration environment
│   │   ├── env.py                     # Alembic configuration importing SQLAlchemy models & settings
│   │   ├── script.py.mako             # Alembic migration script template
│   │   └── versions/                  # Versioned DDL migration scripts
│   │       ├── 001_initial_schema.py  # DDL for 6 tables, pgvector, HNSW, tsvector, and GIN indexes
│   │       └── 002_rls_policies.py    # DDL for 14 Row-Level Security policies
│   ├── app/                           # Core FastAPI application package
│   │   ├── __init__.py                # Package initialization
│   │   ├── config.py                  # Pydantic Settings singleton (single source of truth for env vars)
│   │   ├── main.py                    # FastAPI app entrypoint, CORS configuration, /health endpoint
│   │   ├── api/                       # API router and request/response models
│   │   │   ├── __init__.py            # Package initialization
│   │   │   ├── schemas.py             # Pydantic DTOs for threads, messages, and citations
│   │   │   └── threads.py             # REST endpoints for threads and chat turn execution
│   │   ├── auth/                      # Authentication dependencies and schemas
│   │   │   ├── __init__.py            # Package initialization
│   │   │   ├── dependencies.py        # Supabase Bearer JWT verification and profile synchronization
│   │   │   └── schemas.py             # AuthenticatedUser schema
│   │   ├── chat/                      # Chat orchestration pipeline
│   │   │   ├── __init__.py            # Package initialization
│   │   │   └── orchestrator.py        # Coordinates turn execution: persistence -> agent -> validator -> citations
│   │   ├── assistant/                 # PydanticAI agent configuration and tools
│   │   │   ├── __init__.py            # Package initialization
│   │   │   ├── agent.py               # Document copilot agent definition & search_sec_filings tool
│   │   │   ├── deps.py                # DocumentAgentDeps runtime dependency injection container
│   │   │   ├── instructions.py        # System prompt enforcing strict grounding and refusal guidelines
│   │   │   └── outputs.py             # GroundedAnswer and CitationReference schemas
│   │   ├── grounding/                 # Citation verification and hallucination defense
│   │   │   ├── __init__.py            # Package initialization
│   │   │   └── validator.py           # GroundingValidator linking inline [N] markers to database chunk UUIDs
│   │   ├── retrieval/                 # Hybrid search and ranking algorithms
│   │   │   ├── __init__.py            # Package initialization
│   │   │   ├── fusion.py              # Reciprocal Rank Fusion (RRF) algorithm implementation
│   │   │   ├── queries.py             # Raw pgvector cosine distance (<=>) and FTS ts_rank queries
│   │   │   ├── retriever.py           # DocumentRetriever coordinator executing hybrid search
│   │   │   └── schemas.py             # RetrievalFilter and SourcePassage schemas
│   │   ├── ingest/                    # Document parsing and chunking modules
│   │   │   ├── __init__.py            # Package initialization
│   │   │   ├── parser.py              # SECHTMLParser (stdlib) stripping XBRL/HTML and splitting Item sections
│   │   │   ├── chunker.py             # DocumentChunker splitting text into 500-token section-aware chunks
│   │   │   ├── embedder.py            # EmbeddingGenerator producing batch embeddings with retry logic
│   │   │   ├── loader.py              # Manifest loader and SEC filing ingestion orchestrator
│   │   │   └── schemas.py             # ParsedDocument and ChunkData schemas
│   │   └── database/                  # SQLAlchemy models and database sessions
│   │       ├── __init__.py            # Package initialization
│   │       ├── models.py              # SQLAlchemy declarative models for all 6 database tables
│   │       ├── session.py             # Database engine, connection pool, and get_db session dependency
│   │       ├── chats.py               # CRUD functions for threads, messages, and citations
│   │       ├── documents.py           # CRUD functions for source documents and document chunks
│   │       └── supabase.py            # Async Supabase client factories (anon and service-role)
│   ├── ingest/                        # Corpus ingestion CLI
│   │   └── ingest_corpus.py           # CLI tool to batch parse, chunk, embed, and store SEC filings
│   ├── evals/                         # Live evaluation suite
│   │   └── grounding_eval.py          # End-to-end evaluation script testing factual, comparative, and refusal queries
│   └── tests/                         # Pytest automated test suite (44 tests)
│       ├── test_config.py             # Validates Settings, env loading, and CORS parsing
│       ├── test_auth.py               # Tests JWT validation, 401 unauthorized, and bearer parsing
│       ├── test_ingest.py             # Tests HTML cleaning, table parsing, and section splitting
│       ├── test_embedder.py           # Tests embedding batching, dimension validation, and retry logic
│       ├── test_fusion.py             # Tests Reciprocal Rank Fusion mathematical ranking properties
│       ├── test_retriever.py          # Tests hybrid retrieval and citation header generation
│       ├── test_agent.py              # Tests agent tool invocation and passage accumulation
│       ├── test_grounding.py          # Tests GroundingValidator on matching and out-of-bounds citations
│       ├── test_quality_grounding.py  # Tests anti-hallucination checks and multi-firm attribution
│       ├── test_threads.py            # Tests thread and message CRUD, cascading deletes, and isolation
│       └── test_main.py               # Tests /health endpoint and CORS headers
└── frontend/                          # Vite + React Single-Page Application
    ├── package.json                   # Dependencies, build scripts, and metadata
    ├── pnpm-lock.yaml                 # Pinned pnpm dependency lockfile
    ├── pnpm-workspace.yaml            # PNPM workspace configuration
    ├── tsconfig.json                  # Strict TypeScript compiler options
    ├── vite.config.ts                 # Vite bundler configuration with @ path alias and Tailwind plugin
    ├── Dockerfile                     # Multi-stage Docker build (Node.js builder -> Nginx runner)
    ├── nginx.conf.template            # Nginx template with SPA fallback routing and dynamic $PORT
    ├── index.html                     # HTML root template
    └── src/                           # Application source code
        ├── main.tsx                   # React DOM mount point
        ├── App.tsx                    # Root application component with auth state listener
        ├── index.css                  # Tailwind CSS v4 directives and custom scrollbar styling
        ├── lib/                       # Frontend utilities and API clients
        │   ├── env.ts                 # Validated environment variables (fails fast on missing config)
        │   ├── supabase.ts            # Supabase browser client singleton
        │   ├── http.ts                # Native fetch client with automatic Bearer JWT injection and ApiError
        │   ├── api.ts                 # Strongly typed API client methods for threads and messages
        │   ├── types.ts               # Domain TypeScript interfaces matching backend DTOs
        │   └── utils.ts               # cn() class merger and formatDate() date formatter
        ├── pages/                     # Primary route views
        │   ├── AuthPage.tsx           # Analyst Sign In and Registration form
        │   └── ChatPage.tsx           # Primary research workspace coordinating Sidebar, ChatPane, Drawer
        └── components/                # Reusable UI component modules
            ├── layout/
            │   └── Navbar.tsx         # Brand header with Driftwood Capital logo, badge, and sign-out button
            └── chat/
                ├── Sidebar.tsx        # Conversation thread history list, new thread button, deletion
                ├── ChatPane.tsx       # Message list, interactive [N] citation badges, prompt input box
                └── CitationDrawer.tsx # Slide-out inspection drawer displaying verbatim SEC passage and EDGAR link
```

---

## 4. Features (Complete List)

| Feature | Description | Implementation Files | Status |
|---|---|---|---|
| **SEC Filing Downloader** | Downloads 10-K filings for AAPL, MSFT, NVDA, AMZN, and GOOGL from SEC EDGAR via submissions API. Writes `manifest.json`. | [data/download.py](file:///Users/abhisuryawanshi/DCopilot/data/download.py) | **Complete** |
| **XBRL/HTML Parsing** | Strips inline XBRL, CSS, scripts, and XML markup while preserving structural Markdown tables and paragraph breaks. | [backend/app/ingest/parser.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/ingest/parser.py) | **Complete** |
| **Section-Aware Chunking** | Detects standard 10-K Item headings (Item 1, Item 1A, Item 7, etc.) and chunks within section boundaries with 75-token overlap. | [backend/app/ingest/chunker.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/ingest/chunker.py) | **Complete** |
| **Batch Embedding Generation** | Generates 1536-dimension embeddings in batches of 32 with retry logic and dimension verification. | [backend/app/ingest/embedder.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/ingest/embedder.py) | **Complete** |
| **Corpus Ingestion CLI** | Command-line utility to parse, chunk, embed, and idempotently upsert filings into Supabase Postgres. | [backend/ingest/ingest_corpus.py](file:///Users/abhisuryawanshi/DCopilot/backend/ingest/ingest_corpus.py) | **Complete** |
| **Hybrid Retrieval** | Combines dense vector cosine search (`<=>`) with PostgreSQL full-text search (`websearch_to_tsquery`) against generated `tsvector`. | [backend/app/retrieval/queries.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/retrieval/queries.py), [backend/app/retrieval/retriever.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/retrieval/retriever.py) | **Complete** |
| **Reciprocal Rank Fusion (RRF)**| Merges disparate vector and full-text ranked lists using $RRF(d) = \sum \frac{w_i}{k + \text{rank}_i(d)}$ with $k=60$. | [backend/app/retrieval/fusion.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/retrieval/fusion.py) | **Complete** |
| **PydanticAI Research Agent** | Agent configured with system trust contract and tool `search_sec_filings` to retrieve passages. | [backend/app/assistant/agent.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/assistant/agent.py), [backend/app/assistant/instructions.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/assistant/instructions.py) | **Complete** |
| **Grounding Validator** | Parses regex `\[(\d+)\]`, checks that citations map to actually retrieved passages, flags out-of-bounds hallucinations, and attaches chunk UUIDs. | [backend/app/grounding/validator.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/grounding/validator.py) | **Complete** |
| **Turn Orchestration** | Coordinates user message storage, agent invocation, grounding validation, and atomic citation persistence. | [backend/app/chat/orchestrator.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/chat/orchestrator.py) | **Complete** |
| **Thread & Message History** | Full CRUD for research threads and chronological message histories. | [backend/app/database/chats.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/database/chats.py), [backend/app/api/threads.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/api/threads.py) | **Complete** |
| **Row-Level Security (RLS)** | 14 Postgres RLS policies restricting thread, message, and citation access to the owner while making filings readable to all authenticated users. | [backend/alembic/versions/002_rls_policies.py](file:///Users/abhisuryawanshi/DCopilot/backend/alembic/versions/002_rls_policies.py) | **Complete** |
| **Supabase Authentication** | Email & password registration and login via Supabase Auth with Bearer token issuance. | [frontend/src/pages/AuthPage.tsx](file:///Users/abhisuryawanshi/DCopilot/frontend/src/pages/AuthPage.tsx), [backend/app/auth/dependencies.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/auth/dependencies.py) | **Complete** |
| **Interactive Research Terminal**| Research chat workspace with message list, auto-scroll, empty-state suggested queries, and auto-expanding input box. | [frontend/src/components/chat/ChatPane.tsx](file:///Users/abhisuryawanshi/DCopilot/frontend/src/components/chat/ChatPane.tsx) | **Complete** |
| **Inline Interactive Badges** | Parses `[N]` references in assistant messages into clickable green badges. | [frontend/src/components/chat/ChatPane.tsx](file:///Users/abhisuryawanshi/DCopilot/frontend/src/components/chat/ChatPane.tsx#L47-L79) | **Complete** |
| **Citation Inspection Drawer** | Slide-out side drawer displaying filing metadata (ticker, company, fiscal year, section), verbatim passage excerpt, and link to SEC EDGAR. | [frontend/src/components/chat/CitationDrawer.tsx](file:///Users/abhisuryawanshi/DCopilot/frontend/src/components/chat/CitationDrawer.tsx) | **Complete** |
| **Auto Thread Titling** | Automatically updates the thread title on the first user query based on query content. | [backend/app/chat/orchestrator.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/chat/orchestrator.py#L67-L70), [frontend/src/pages/ChatPage.tsx](file:///Users/abhisuryawanshi/DCopilot/frontend/src/pages/ChatPage.tsx#L133-L141) | **Complete** |
| **Streaming Responses (SSE)** | Streaming tokens live to the frontend. | Not implemented in code (POST endpoint waits for full completion). | **Not implemented / Future Roadmap** |

---

## 5. Screens / Pages / Routes

The frontend is structured as a Single-Page Application (SPA). Rather than multiple browser page reloads, [src/App.tsx](file:///Users/abhisuryawanshi/DCopilot/frontend/src/App.tsx) inspects the Supabase authentication session state and switches views conditionally.

```mermaid
flowchart TD
    Boot([App Mount]) --> CheckSession{Has Active Supabase Session?}
    CheckSession -- No --> AuthPage[AuthPage: /]
    CheckSession -- Yes --> ChatPage[ChatPage: /]
    AuthPage -->|Sign in / Register| ChatPage
    ChatPage -->|Sign out| AuthPage
    ChatPage -->|Select Citation [N]| Drawer[CitationDrawer Slide-over]
```

### 5.1 Route Details

| URL Route | Screen Component | Rendered View & Capabilities |
|---|---|---|
| `/` (Unauthenticated) | [AuthPage](file:///Users/abhisuryawanshi/DCopilot/frontend/src/pages/AuthPage.tsx) | - Toggle between **Analyst Sign In** and **Create Analyst Account** forms.<br/>- Work Email and Password inputs.<br/>- Form validation and Supabase error alert cards.<br/>- Submits credentials via `supabase.auth.signInWithPassword` or `supabase.auth.signUp`. |
| `/` (Authenticated) | [ChatPage](file:///Users/abhisuryawanshi/DCopilot/frontend/src/pages/ChatPage.tsx) | - Top **Navbar** showing firm brand, grounded badge, analyst email, and Sign Out button.<br/>- Left **Sidebar** listing previous research conversations with a "New Research Thread" button and delete buttons.<br/>- Center **ChatPane** displaying conversational turns, loading indicators, empty-state suggested queries, and the textarea composer.<br/>- Right **CitationDrawer** (opens when any `[N]` citation badge is clicked) displaying verbatim filing excerpts and SEC EDGAR links. |

---

## 6. UI Components

### 6.1 Reusable Components Summary

| Component | File Path | Props | Where Used |
|---|---|---|---|
| `Navbar` | [src/components/layout/Navbar.tsx](file:///Users/abhisuryawanshi/DCopilot/frontend/src/components/layout/Navbar.tsx) | `userEmail?: string \| null` | Top of [ChatPage.tsx](file:///Users/abhisuryawanshi/DCopilot/frontend/src/pages/ChatPage.tsx) |
| `Sidebar` | [src/components/chat/Sidebar.tsx](file:///Users/abhisuryawanshi/DCopilot/frontend/src/components/chat/Sidebar.tsx) | `threads: Thread[]`<br/>`activeThreadId: string \| null`<br/>`onSelectThread: (id: string) => void`<br/>`onCreateThread: () => void`<br/>`onDeleteThread: (id: string) => void`<br/>`isLoading: boolean` | Left rail of [ChatPage.tsx](file:///Users/abhisuryawanshi/DCopilot/frontend/src/pages/ChatPage.tsx) |
| `ChatPane` | [src/components/chat/ChatPane.tsx](file:///Users/abhisuryawanshi/DCopilot/frontend/src/components/chat/ChatPane.tsx) | `messages: Message[]`<br/>`isLoading: boolean`<br/>`onSendMessage: (content: string) => Promise<void>`<br/>`onSelectCitation: (citation: Citation) => void`<br/>`activeThreadTitle?: string \| null` | Center viewport of [ChatPage.tsx](file:///Users/abhisuryawanshi/DCopilot/frontend/src/pages/ChatPage.tsx) |
| `CitationDrawer` | [src/components/chat/CitationDrawer.tsx](file:///Users/abhisuryawanshi/DCopilot/frontend/src/components/chat/CitationDrawer.tsx) | `citation: Citation \| null`<br/>`onClose: () => void` | Slide-out overlay on [ChatPage.tsx](file:///Users/abhisuryawanshi/DCopilot/frontend/src/pages/ChatPage.tsx) |

### 6.2 Styling Approach
- **Engine:** Tailwind CSS v4 using the official `@tailwindcss/vite` plugin.
- **Theme Palette:** Dark institutional financial terminal aesthetic:
  - Deep slate backgrounds: `bg-slate-950`, `bg-slate-900`, `bg-slate-850`.
  - Borders: Subdued slate boundaries (`border-slate-800`, `border-slate-700`).
  - Brand Accents: Emerald green highlighting grounded evidence and citations (`bg-emerald-600`, `text-emerald-400`, `border-emerald-800`).
  - Monospace Data Display: Numbers, ticker symbols, and accession codes rendered with `font-mono`.
- **CSS Utility:** [src/lib/utils.ts](file:///Users/abhisuryawanshi/DCopilot/frontend/src/lib/utils.ts) exports `cn(...inputs)` which merges Tailwind classes cleanly using `clsx` and `tailwind-merge`.

---

## 7. Backend / API

The FastAPI service exposes a REST API mounted at `/` and `/api/threads`. All API endpoints except `/health` require an `Authorization: Bearer <token>` header containing a valid Supabase Auth JWT.

### 7.1 Endpoints Table

| Method | Path | Request Body | Response Body | Auth Required | Description |
|---|---|---|---|---|---|
| **GET** | `/health` | None | `{"status": "ok"}` | No | Liveness health check for Railway and load balancers. |
| **GET** | `/api/threads` | None | `list[ThreadResponse]` | Yes | Lists all research threads owned by the authenticated user, ordered by `updated_at` DESC. |
| **POST** | `/api/threads` | `ThreadCreateRequest` (`{"title": str \| null}`) | `ThreadResponse` (Status 201) | Yes | Creates a new chat thread for the authenticated user. |
| **GET** | `/api/threads/{thread_id}` | None | `ThreadResponse` | Yes | Retrieves a single thread by UUID. Returns 404 if not found or unauthorized. |
| **PATCH** | `/api/threads/{thread_id}` | `ThreadUpdateRequest` (`{"title": str}`) | `ThreadResponse` | Yes | Updates a thread's title and updates `updated_at`. Returns 404 if not found. |
| **DELETE**| `/api/threads/{thread_id}` | None | None (Status 204) | Yes | Deletes a thread and cascades deletion to all messages and citations. |
| **GET** | `/api/threads/{thread_id}/messages`| None | `list[MessageResponse]` | Yes | Returns chronological message history for the thread with eager-loaded citations. |
| **POST** | `/api/threads/{thread_id}/messages`| `MessageCreateRequest` (`{"content": str}`) | `MessageResponse` (Status 201) | Yes | Submits a query, persists user turn, runs hybrid search & agent, validates grounding, and returns assistant message with citations. |

### 7.2 Middleware & Controllers
- **CORS Middleware:** Configured in [backend/app/main.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/main.py#L26-L32) using `CORSMiddleware`. Allowed origins are dynamically parsed from `settings.cors_origins` (defaults to `http://localhost:5173`).
- **Trailing Slash Redirects:** Disabled (`redirect_slashes=False`) to prevent CORS preflight drops on HTTP redirects.
- **Dependency Injection:**
  - `get_db` ([backend/app/database/session.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/database/session.py#L24)): Yields a scoped SQLAlchemy session from `SessionLocal`.
  - `get_current_user` ([backend/app/auth/dependencies.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/auth/dependencies.py#L20)): Validates the Supabase Bearer token via `supabase.auth.get_user(token)` and synchronizes a row in `profiles`.

---

## 8. Database & Data Models

Database schema definitions are managed declaratively in [backend/app/database/models.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/database/models.py) and applied to PostgreSQL via Alembic migrations.

### 8.1 Entity Relationship Diagram

```mermaid
erDiagram
    profiles ||--o{ chat_threads : "owns"
    chat_threads ||--o{ chat_messages : "contains"
    chat_messages ||--o{ message_citations : "cites"
    source_documents ||--o{ document_chunks : "chunked into"
    document_chunks ||--o{ message_citations : "referenced by"

    profiles {
        uuid id PK
        varchar email UK
        timestamptz created_at
    }

    chat_threads {
        uuid id PK
        uuid user_id FK
        varchar title
        timestamptz created_at
        timestamptz updated_at
    }

    chat_messages {
        uuid id PK
        uuid thread_id FK
        varchar role
        text content
        jsonb message_json
        bigint position
        timestamptz created_at
    }

    message_citations {
        uuid id PK
        uuid message_id FK
        uuid chunk_id FK
        jsonb citation_metadata
        text excerpt
        integer citation_index
        timestamptz created_at
    }

    source_documents {
        uuid id PK
        varchar accession_number UK
        varchar ticker
        varchar company_name
        varchar form_type
        varchar filing_date
        varchar report_date
        text source_url
        text content_markdown
        jsonb filing_metadata
        timestamptz ingested_at
    }

    document_chunks {
        uuid id PK
        uuid document_id FK
        integer chunk_index
        text chunk_text
        integer token_count
        vector embedding
        tsvector search_vector
        jsonb chunk_metadata
        timestamptz created_at
    }
```

### 8.2 Table Specifications

1. `profiles`:
   - `id` (`UUID`, PK): Exactly mirrors `auth.users.id` from Supabase Auth.
   - `email` (`VARCHAR(320)`, Unique, Not Null): User email address.
   - `created_at` (`TIMESTAMPTZ`, Default `now()`).
2. `chat_threads`:
   - `id` (`UUID`, PK, Default `uuid_generate_v4()`).
   - `user_id` (`UUID`, FK `profiles.id` ON DELETE CASCADE, Indexed).
   - `title` (`VARCHAR(512)`, Nullable): Title of the research session.
   - `created_at` / `updated_at` (`TIMESTAMPTZ`, Default `now()`).
3. `chat_messages`:
   - `id` (`UUID`, PK).
   - `thread_id` (`UUID`, FK `chat_threads.id` ON DELETE CASCADE, Indexed).
   - `role` (`VARCHAR(16)`, Not Null): `"user"` or `"assistant"`.
   - `content` (`TEXT`, Not Null): Message text body.
   - `message_json` (`JSONB`, Nullable): Raw AI-SDK / Pydantic message representation.
   - `position` (`BIGINT`, Not Null): 1-based sequential position index within the thread.
   - `created_at` (`TIMESTAMPTZ`, Default `now()`).
   - Index: `ix_chat_messages_thread_position` on `(thread_id, position)`.
4. `message_citations`:
   - `id` (`UUID`, PK).
   - `message_id` (`UUID`, FK `chat_messages.id` ON DELETE CASCADE, Indexed).
   - `chunk_id` (`UUID`, FK `document_chunks.id` ON DELETE SET NULL, Indexed, Nullable).
   - `citation_metadata` (`JSONB`, Not Null): Denormalized ticker, filing date, section name.
   - `excerpt` (`TEXT`, Nullable): Verbatim text snippet cited by the assistant.
   - `citation_index` (`INTEGER`, Not Null): Integer matching the `[N]` badge in the answer.
   - `created_at` (`TIMESTAMPTZ`, Default `now()`).
5. `source_documents`:
   - `id` (`UUID`, PK).
   - `accession_number` (`VARCHAR(40)`, Unique, Not Null): SEC EDGAR accession number.
   - `ticker` (`VARCHAR(16)`, Not Null, Indexed): Stock ticker (e.g., `AAPL`).
   - `company_name` (`VARCHAR(256)`, Nullable): Legal corporate entity name.
   - `form_type` (`VARCHAR(16)`, Not Null): Filing type (e.g., `10-K`).
   - `filing_date` / `report_date` (`VARCHAR(20)`, Nullable): ISO date strings.
   - `source_url` (`TEXT`, Nullable): SEC EDGAR source archive URL.
   - `content_markdown` (`TEXT`, Nullable): Clean Markdown representation of the filing.
   - `filing_metadata` (`JSONB`, Not Null): Additional metadata (CIK, character counts, local paths).
   - `ingested_at` (`TIMESTAMPTZ`, Default `now()`).
   - Index: `ix_source_documents_ticker_form` on `(ticker, form_type)`.
6. `document_chunks`:
   - `id` (`UUID`, PK).
   - `document_id` (`UUID`, FK `source_documents.id` ON DELETE CASCADE, Indexed).
   - `chunk_index` (`INTEGER`, Not Null): 0-indexed position within the filing.
   - `chunk_text` (`TEXT`, Not Null): Clean passage text.
   - `token_count` (`INTEGER`, Nullable): Estimated token length.
   - `embedding` (`vector(1536)`, Nullable): Dense OpenAI vector embedding.
   - `search_vector` (`tsvector`, Nullable): PostgreSQL generated column (`GENERATED ALWAYS AS (to_tsvector('english', chunk_text)) STORED`).
   - `chunk_metadata` (`JSONB`, Not Null): Metadata envelope (ticker, section, dates).
   - `created_at` (`TIMESTAMPTZ`, Default `now()`).
   - Indexes:
     - `ix_document_chunks_embedding_hnsw`: HNSW index using `vector_cosine_ops` ($m=16, ef\_construction=64$).
     - `ix_document_chunks_search_vector_gin`: GIN index on `search_vector`.
     - `ix_document_chunks_metadata_gin`: GIN index on `chunk_metadata`.
     - `ix_document_chunks_document_index`: Composite index on `(document_id, chunk_index)`.
     - `uq_document_chunks_doc_idx`: Unique constraint preventing duplicate chunks per document.

### 8.3 Migrations
- Migration tool: Alembic.
- Versions located in [backend/alembic/versions/](file:///Users/abhisuryawanshi/DCopilot/backend/alembic/versions/):
  - `001_initial_schema.py`: Creates `vector` extension, all 6 tables, HNSW index, generated `tsvector`, and GIN indexes.
  - `002_rls_policies.py`: Creates 14 PostgreSQL Row-Level Security policies.

---

## 9. State Management & Data Flow

```mermaid
sequenceDiagram
    autonumber
    actor Analyst as Analyst (Browser)
    participant UI as React SPA (ChatPage)
    participant API as FastAPI Backend (/api/threads)
    participant DB as Supabase Postgres
    participant Agent as PydanticAI (document_agent)
    participant LLM as OpenAI / OpenRouter

    Analyst->>UI: Types query & presses Enter
    UI->>UI: Append optimistic user message to local state
    UI->>API: POST /api/threads/{id}/messages (Bearer JWT)
    API->>DB: get_current_user & verify profile
    API->>DB: INSERT into chat_messages (role="user")
    API->>Agent: document_agent.run(query, deps)
    Agent->>API: Execute tool search_sec_filings(query)
    API->>DB: Dense vector (<=>) & Lexical FTS (ts_rank)
    DB-->>API: Candidate chunks
    API->>API: Merge via Reciprocal Rank Fusion (RRF)
    API-->>Agent: Formatted source passages with headers [1], [2]
    Agent->>LLM: Complete prompt with evidence
    LLM-->>Agent: GroundedAnswer (text + citations)
    API->>API: GroundingValidator.validate(answer, retrieved_passages)
    API->>DB: INSERT into chat_messages (role="assistant")
    API->>DB: INSERT into message_citations (metadata, excerpts, chunk_ids)
    DB-->>API: Persisted records
    API-->>UI: Return MessageResponse (JSON)
    UI->>UI: Append assistant message, parse [N] badges
    Analyst->>UI: Clicks [1] badge
    UI->>UI: Open CitationDrawer with verbatim excerpt & EDGAR link
```

### 9.1 Data Flow Details
1. **Frontend Local State:** Managed using React `useState` hooks inside [src/pages/ChatPage.tsx](file:///Users/abhisuryawanshi/DCopilot/frontend/src/pages/ChatPage.tsx). Holds `threads`, `activeThreadId`, `messages`, `activeCitation`, and boolean flags `isLoadingThreads` and `isGeneratingTurn`. No external Redux or Zustand stores are required.
2. **HTTP Layer:** [src/lib/http.ts](file:///Users/abhisuryawanshi/DCopilot/frontend/src/lib/http.ts) intercepts every outbound call, retrieves the active session access token from Supabase Auth (`supabase.auth.getSession()`), and attaches `Authorization: Bearer <token>`.
3. **Optimistic Updates:** In `handleSendMessage`, the user prompt is rendered in the message thread immediately with a temporary ID (`temp-${Date.now()}`) before the network call completes.
4. **Backend Processing:**
   - The user message is persisted to `chat_messages` before agent execution.
   - PydanticAI executes the agent turn with injected `DocumentAgentDeps`.
   - The tool `search_sec_filings` performs hybrid search over `document_chunks`, running both pgvector cosine distance and full-text search, merging them using Reciprocal Rank Fusion.
   - The `GroundingValidator` parses all `[N]` references, ensures they map to actual retrieved passages, flags any hallucinations, and resolves the database `chunk_id` for each citation.
   - The assistant message and resolved citations are saved to the database and returned to the UI as a `MessageResponse`.

---

## 10. Authentication & Authorization

### 10.1 Authentication Method
- Handled via **Supabase Auth** using email and password.
- Browser client initialized in [frontend/src/lib/supabase.ts](file:///Users/abhisuryawanshi/DCopilot/frontend/src/lib/supabase.ts) with `persistSession: true` and `autoRefreshToken: true`.
- Top-level listener `supabase.auth.onAuthStateChange` in [src/App.tsx](file:///Users/abhisuryawanshi/DCopilot/frontend/src/App.tsx) handles sign-in, sign-out, and token rotation events.

### 10.2 Backend Authorization
- FastAPI dependency `get_current_user` in [backend/app/auth/dependencies.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/auth/dependencies.py) checks the `Authorization: Bearer <token>` header on every protected route.
- Validates token against Supabase Auth via `await supabase.auth.get_user(token)`.
- If the token is missing, expired, or invalid, returns `401 Unauthorized` with `WWW-Authenticate: Bearer`.
- Automatically ensures a record exists in `profiles` matching the Supabase `auth.users.id`.

### 10.3 Row-Level Security (RLS)
The database enforces 14 PostgreSQL RLS policies ([backend/alembic/versions/002_rls_policies.py](file:///Users/abhisuryawanshi/DCopilot/backend/alembic/versions/002_rls_policies.py)):
- `profiles`: Users can SELECT, INSERT, and UPDATE only rows where `auth.uid() = id`.
- `chat_threads`: Users can SELECT, INSERT, UPDATE, and DELETE only rows where `auth.uid() = user_id`.
- `chat_messages`: Users can SELECT, INSERT, and DELETE messages only if the parent thread belongs to `auth.uid()`.
- `message_citations`: Users can SELECT and INSERT citations only if the linked message and thread belong to `auth.uid()`.
- `source_documents` & `document_chunks`: Read-only access (`SELECT`) granted to all authenticated users; direct modifications blocked.

---

## 11. Configuration & Environment

Configuration is strictly centralized. Application code does not call `os.getenv` or `process.env` directly.

### 11.1 Backend Environment Variables ([backend/app/config.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/config.py))

| Variable Name | Required | Default Value | Purpose |
|---|---|---|---|
| `SUPABASE_URL` | **Yes** | None | Supabase project URL (`https://<ref>.supabase.co`). |
| `SUPABASE_ANON_KEY` | **Yes** | None | Supabase anonymous public key. |
| `SUPABASE_SERVICE_ROLE_KEY` | **Yes** | None | Supabase service-role secret key for backend tasks. |
| `DATABASE_URL` | **Yes** | None | Direct `postgresql://` connection string for SQLAlchemy & Alembic. |
| `OPENAI_API_KEY` | **Yes** | None | API key for OpenRouter or OpenAI. |
| `OPENAI_BASE_URL` | No | `https://openrouter.ai/api/v1` | Base URL for OpenAI-compatible client. |
| `OPENAI_CHAT_MODEL` | No | `openrouter/free` | Chat model identifier supporting tool calling. |
| `OPENAI_EMBEDDING_MODEL` | No | `openai/text-embedding-3-small`| Embedding model identifier. |
| `OPENAI_EMBEDDING_DIMENSIONS`| No | `1536` | Embedding vector dimensions (must match pgvector schema). |
| `AGENT_MAX_TOOL_CALLS` | No | `5` | Maximum tool calls the agent may execute per turn. |
| `AGENT_MAX_ITERATIONS` | No | `6` | Maximum agent reasoning iterations per turn. |
| `RETRIEVAL_MAX_CHUNKS` | No | `8` | Maximum chunks retrieved per query. |
| `RETRIEVAL_MAX_NEIGHBORS` | No | `2` | Neighboring chunks fetched for context expansion. |
| `LLM_MAX_OUTPUT_TOKENS` | No | `1024` | Maximum tokens generated per assistant turn. |
| `HTTP_TIMEOUT_SECONDS` | No | `60.0` | Timeout in seconds for outbound HTTP calls. |
| `MAX_RETRIES` | No | `2` | Max retries on transient errors or rate limits. |
| `ALLOWED_ORIGINS` | No | `http://localhost:5173` | Comma-separated allowed CORS browser origins. |
| `PORT` | No | `8000` | Port for Uvicorn server. |

### 11.2 Frontend Environment Variables ([frontend/src/lib/env.ts](file:///Users/abhisuryawanshi/DCopilot/frontend/src/lib/env.ts))

| Variable Name | Required | Default Value | Purpose |
|---|---|---|---|
| `VITE_API_BASE_URL` | No | `http://localhost:8000` | Backend API base URL. |
| `VITE_SUPABASE_URL` | **Yes** | None | Supabase project URL. |
| `VITE_SUPABASE_ANON_KEY` | **Yes** | None | Supabase browser-safe anon key. |

### 11.3 Configuration Files
- `backend/alembic.ini`: Configures Alembic migration paths and logging.
- `backend/pyproject.toml`: Configures dependencies, Hatchling packaging, pytest, and Ruff linting rules.
- `frontend/vite.config.ts`: Configures Vite build, `@/` path alias, and Tailwind plugin.
- `frontend/tsconfig.json`: TypeScript compiler settings (`strict: true`, `target: ES2020`).
- `frontend/nginx.conf.template`: Nginx template for Docker deployment with dynamic `$PORT` substitution and SPA fallback.

---

## 12. External Integrations

| Service / API | Integration Point | Purpose |
|---|---|---|
| **Supabase Auth** | `backend/app/auth/dependencies.py`<br/>`frontend/src/lib/supabase.ts` | Analyst sign-in, user token verification, and session management. |
| **Supabase Postgres (`pgvector`)**| `backend/app/database/session.py`<br/>`backend/app/retrieval/queries.py` | Storage of users, threads, messages, citations, filings, and 1536-dim vector embeddings. |
| **OpenRouter / OpenAI Chat API** | `backend/app/assistant/agent.py` | LLM inference using `openrouter/free` (or OpenAI models) for tool calling and grounded response synthesis. |
| **OpenAI Embeddings API** | `backend/app/ingest/embedder.py` | Generation of 1536-dimensional embeddings using `text-embedding-3-small`. |
| **SEC EDGAR Submissions API** | `data/download.py` | Retrieval of official corporate 10-K filings and metadata from SEC EDGAR. |

---

## 13. How to Run

### 13.1 Prerequisites
- Python 3.12+ and Astral `uv` (`curl -LsSf https://astral.sh/uv/install.sh | sh`).
- Node.js 20+ and `pnpm` (or `npx pnpm`).
- Active Supabase project with `vector` extension enabled.
- OpenRouter or OpenAI API key.

### 13.2 Backend Setup & Execution
```bash
# 1. Navigate to backend directory
cd backend

# 2. Configure environment (.env)
cp .env.example .env  # or edit .env directly with your credentials

# 3. Install dependencies
uv sync

# 4. Run database migrations
uv run alembic upgrade head

# 5. (Optional) Ingest filings sample into database
uv run ingest/ingest_corpus.py --ticker AAPL --limit 1

# 6. Start the development server
uv run uvicorn app.main:app --port 8000 --reload
```

### 13.3 Frontend Setup & Execution
```bash
# 1. Navigate to frontend directory
cd frontend

# 2. Configure environment (.env)
cp .env.example .env  # set VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY

# 3. Install dependencies
pnpm install   # or: npx pnpm install

# 4. Start the development server
pnpm dev       # or: npx pnpm dev

# 5. Open browser at http://localhost:5173
```

### 13.4 Build Commands
```bash
# Build backend distribution wheel
cd backend && uv run python -m hatchling build

# Build frontend static bundle
cd frontend && pnpm build   # or: npx pnpm build
```

### 13.5 Deployment Commands (Railway / Docker)
- **Backend Docker build:**
  ```bash
  docker build -t dcopilot-backend -f backend/Dockerfile backend/
  docker run -p 8000:8000 --env-file backend/.env dcopilot-backend
  ```
- **Frontend Docker build:**
  ```bash
  docker build \
    --build-arg VITE_API_BASE_URL="https://your-backend.railway.app" \
    --build-arg VITE_SUPABASE_URL="https://your-project.supabase.co" \
    --build-arg VITE_SUPABASE_ANON_KEY="your-anon-key" \
    -t dcopilot-frontend -f frontend/Dockerfile frontend/
  docker run -p 80:80 -e PORT=80 dcopilot-frontend
  ```

---

## 14. Testing

### 14.1 Test Suite Overview
Backend testing is managed via `pytest`. All 44 tests pass.

```bash
cd backend
uv run pytest
```

### 14.2 Test Coverage by Module

| Test File | Test Count | Scope & Covered Invariants |
|---|---|---|
| `tests/test_config.py` | 4 tests | Settings validation, fail-fast on empty credentials, CORS origins list parsing, default conservative limits. |
| `tests/test_auth.py` | 3 tests | Missing `Authorization` header triggers 401, invalid Bearer tokens trigger 401, profile creation on first login. |
| `tests/test_ingest.py` | 8 tests | `SECHTMLParser` strips XBRL, scripts, and styles; converts table cells into markdown; `split_into_sections` extracts Item headers; `DocumentChunker` splits with overlap without crossing section boundaries. |
| `tests/test_embedder.py` | 3 tests | Batching logic in batches of 32, retry with backoff on failure, validation that output dimension equals 1536. |
| `tests/test_fusion.py` | 5 tests | Reciprocal Rank Fusion mathematical correctness: $RRF(d) = \sum \frac{w_i}{k + \text{rank}_i(d)}$, weighting logic, deduplication, and empty list handling. |
| `tests/test_retriever.py` | 3 tests | Hybrid retrieval execution, metadata filtering by ticker and section, citation header formatting (`[1] AAPL 10-K (2025-10-31) \| Item 1`). |
| `tests/test_agent.py` | 2 tests | Tool definition for `search_sec_filings`, argument validation, passage accumulation into `deps.retrieved_passages`. |
| `tests/test_grounding.py` | 3 tests | `GroundingValidator` verification: detects out-of-bounds citation indices, links chunk UUIDs, extracts inline regex references. |
| `tests/test_quality_grounding.py` | 4 tests | Grounding quality guarantees: prevents cross-firm attribution errors, validates refusal when evidence is missing, verifies multi-firm comparative queries. |
| `tests/test_threads.py` | 6 tests | CRUD operations for threads, message sequencing with monotonic `position`, cascading deletion of messages and citations, user RLS isolation. |
| `tests/test_main.py` | 3 tests | `/health` liveness probe returns `{"status": "ok"}`, CORS headers returned on OPTIONS preflight, slash redirection disabled. |

### 14.3 Live Evaluation Script
- `backend/evals/grounding_eval.py` provides end-to-end evaluation against a live database:
  - **TC-1:** Single-company factual retrieval (Apple FY25 net sales and Products vs Services).
  - **TC-2:** Multi-firm comparative grounding (Apple vs Microsoft revenue drivers).
  - **TC-3:** Refusal & hallucination defense (Tesla query when TSLA is not in corpus).

### 14.4 Untested Areas
- Frontend React components currently lack browser unit/component tests (no Vitest or Jest test files are present in `frontend/src/`).
- End-to-end browser automation tests (e.g. Playwright / Cypress) are not configured.

---

## 15. Known Issues, Code Invariants & Observations

1. **Absence of Stale Code Markers:** A scan of the codebase shows zero `TODO`, `FIXME`, `XXX`, `HACK`, or `BUG` comments in application source code.
2. **Synchronous Response Model vs. Streaming:** While [docs/architecture.md](file:///Users/abhisuryawanshi/DCopilot/docs/architecture.md) discusses token streaming, the active implementation in [backend/app/api/threads.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/api/threads.py) and [frontend/src/lib/api.ts](file:///Users/abhisuryawanshi/DCopilot/frontend/src/lib/api.ts) uses a synchronous request/response model. The frontend sets an extended HTTP timeout of 90 seconds (`timeoutMs: 90000`) to accommodate LLM reasoning on free-tier providers.
3. **Frontend Routing Architecture:** `react-router-dom` is declared in [frontend/package.json](file:///Users/abhisuryawanshi/DCopilot/frontend/package.json), but [frontend/src/App.tsx](file:///Users/abhisuryawanshi/DCopilot/frontend/src/App.tsx) handles view switching via conditional React rendering based on Supabase session state rather than a `<BrowserRouter>` or `<Routes>` configuration.
4. **Estimated Token Counting:** `DocumentChunker` uses a character heuristic (`len(text) // 4`) to estimate tokens without depending on `tiktoken`, which avoids a heavy dependency while maintaining predictable chunk sizes.
5. **Database Session Pooling:** The SQLAlchemy engine in [backend/app/database/session.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/database/session.py) uses a conservative pool size (`pool_size=5, max_overflow=10`) configured with `pool_pre_ping=True`, designed for direct session connections.

---

## 16. Improvement Suggestions

1. **Implement Server-Sent Events (SSE) Streaming:**
   - *Current Behavior:* The user waits 10–25 seconds while the backend executes retrieval, LLM synthesis, and grounding validation before the full response appears.
   - *Recommendation:* Introduce an SSE endpoint (e.g. `/api/threads/{thread_id}/stream`) that streams LLM tokens as they are generated, followed by a final citation resolution event.
2. **Frontend Component & Integration Tests:**
   - *Current Behavior:* No test runner is installed in `frontend/`.
   - *Recommendation:* Install Vitest and `@testing-library/react` to test `ChatPane`, `CitationDrawer`, and `AuthPage` interactions.
3. **Corpus Ingestion Progress & Status API:**
   - *Current Behavior:* Document ingestion runs via a command-line script (`ingest_corpus.py`).
   - *Recommendation:* Provide an admin-facing API endpoint or background task status table to monitor ingestion progress and chunk counts from the UI.
4. **Declarative Routing via React Router:**
   - *Current Behavior:* [src/App.tsx](file:///Users/abhisuryawanshi/DCopilot/frontend/src/App.tsx) conditionally swaps between `<AuthPage />` and `<ChatPage />`.
   - *Recommendation:* Wire up `react-router-dom` routes (`/login`, `/chat`, `/chat/:threadId`) to enable deep-linking directly to specific research threads.

---

## 17. Key Code Flows

### Flow 1: User Authentication & Profile Synchronization
1. Analyst enters email and password on [frontend/src/pages/AuthPage.tsx](file:///Users/abhisuryawanshi/DCopilot/frontend/src/pages/AuthPage.tsx).
2. Form submission triggers `supabase.auth.signInWithPassword({ email, password })`.
3. Supabase Auth returns a JWT access token and refresh token, stored in the browser by `@supabase/supabase-js`.
4. In [frontend/src/App.tsx](file:///Users/abhisuryawanshi/DCopilot/frontend/src/App.tsx), `onAuthStateChange` detects the new session and renders `<ChatPage userEmail={session.user.email} />`.
5. On the first API call to the backend, [frontend/src/lib/http.ts](file:///Users/abhisuryawanshi/DCopilot/frontend/src/lib/http.ts) injects `Authorization: Bearer <access_token>`.
6. FastAPI dependency `get_current_user` ([backend/app/auth/dependencies.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/auth/dependencies.py)) validates the JWT with `supabase.auth.get_user(token)`.
7. `get_current_user` checks if a row with `id = user_id` exists in the `profiles` table; if absent, it inserts `Profile(id=user_id, email=email)` and commits the transaction.

### Flow 2: Ingestion & Hybrid Indexing of SEC Filings
1. The developer executes `uv run ingest/ingest_corpus.py --ticker AAPL` ([backend/ingest/ingest_corpus.py](file:///Users/abhisuryawanshi/DCopilot/backend/ingest/ingest_corpus.py)).
2. `load_manifest` loads filing metadata from `data/downloads/manifest.json`.
3. `process_filing_file` ([backend/app/ingest/loader.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/ingest/loader.py)) reads the local HTML file.
4. `parse_sec_html` ([backend/app/ingest/parser.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/ingest/parser.py)) strips HTML/XBRL tags and standardizes whitespace.
5. `DocumentChunker.chunk_document` ([backend/app/ingest/chunker.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/ingest/chunker.py)) splits the text into section-aware chunks (~500 tokens, 75-token overlap).
6. `upsert_source_document` ([backend/app/database/documents.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/database/documents.py)) idempotently saves or updates the `source_documents` row.
7. `EmbeddingGenerator.generate_embeddings` ([backend/app/ingest/embedder.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/ingest/embedder.py)) requests dense 1536-dimensional embeddings from OpenAI in batches of 32.
8. `store_document_chunks` ([backend/app/database/documents.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/database/documents.py)) inserts the `document_chunks` records. PostgreSQL automatically calculates and stores the `search_vector` tsvector column.

### Flow 3: Interactive Analyst Research Query & Grounded Synthesis
1. The analyst enters a query (e.g., *"What were Apple's total net sales in fiscal 2025?"*) in [frontend/src/components/chat/ChatPane.tsx](file:///Users/abhisuryawanshi/DCopilot/frontend/src/components/chat/ChatPane.tsx).
2. `handleSendMessage` in [src/pages/ChatPage.tsx](file:///Users/abhisuryawanshi/DCopilot/frontend/src/pages/ChatPage.tsx) appends an optimistic message to `messages` and calls `api.sendMessage(threadId, { content })`.
3. `POST /api/threads/{thread_id}/messages` triggers `execute_chat_turn` ([backend/app/chat/orchestrator.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/chat/orchestrator.py)).
4. `create_message` saves the user's turn in `chat_messages` with monotonic `position`.
5. `document_agent.run` ([backend/app/assistant/agent.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/assistant/agent.py)) executes with injected `DocumentAgentDeps`.
6. The agent calls tool `search_sec_filings(query="Apple fiscal 2025 net sales", ticker="AAPL")`.
7. `DocumentRetriever.retrieve` ([backend/app/retrieval/retriever.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/retrieval/retriever.py)):
   - Embeds query into a 1536-dim vector and searches `document_chunks` using `<=>` (cosine distance).
   - Runs `websearch_to_tsquery` on `search_vector` for full-text matches.
   - Combines results using `reciprocal_rank_fusion` ($k=60$).
   - Returns top candidate passages formatted with citation headers `[1] AAPL 10-K (2025-10-31) | Item 7`.
8. The LLM generates a `GroundedAnswer` citing `[1]` for each factual metric.
9. `GroundingValidator.validate` ([backend/app/grounding/validator.py](file:///Users/abhisuryawanshi/DCopilot/backend/app/grounding/validator.py)):
   - Verifies `[1]` maps to an actual retrieved passage.
   - Attaches the matching database `chunk_id`.
10. The assistant message is saved in `chat_messages` and citations are saved in `message_citations`.
11. The frontend receives `MessageResponse`, updates UI state, and renders clickable `[1]` badges.
12. The analyst clicks `[1]`, causing `activeCitation` to be set, which slides open [src/components/chat/CitationDrawer.tsx](file:///Users/abhisuryawanshi/DCopilot/frontend/src/components/chat/CitationDrawer.tsx) showing the verbatim excerpt and a direct link to the SEC EDGAR filing.

---

## Questions for the Developer

1. **Streaming Output Support:** Are there plans to transition from synchronous HTTP POST to Server-Sent Events (SSE) or WebSockets for live token streaming in the chat interface?
2. **Deep Linking & URL Routing:** Should `react-router-dom` be wired up to support thread-specific URLs (e.g. `/threads/:threadId`) to allow analysts to bookmark and share specific research sessions?
3. **Corpus Expansion:** Are there plans to expand beyond the current 5 tech tickers (AAPL, MSFT, NVDA, AMZN, GOOGL) or support quarterly 10-Q and 8-K filings in addition to annual 10-K reports?
4. **Automated Ingestion Pipeline:** Is corpus ingestion intended to remain a local CLI operation (`ingest_corpus.py`), or will an automated ingestion scheduler (e.g., cron job or webhook triggered by new SEC EDGAR RSS filings) be integrated?

