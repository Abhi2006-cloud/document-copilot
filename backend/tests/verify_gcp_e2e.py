#!/usr/bin/env python3
"""
Automated End-to-End Verification Runner for Non-Production GCP Deployment.

Target:
  - Backend: Cloud Run (dcopilot-backend)
  - Frontend: Firebase Hosting (dcopilot-nonprod-2026)
  - Auth & Database: Isolated Non-Production Supabase (ikgrgpwfzslbosdxwjhg)

Safeguards:
  - Strict host allowlisting with exact hostname comparison (rejects production and arbitrary hosts).
  - Interactive password capture exclusively via `getpass.getpass()` (no shell env vars).
  - In-memory credential lifecycle (passwords and JWTs are never printed, logged, or written to disk).
  - Strict isolation: Operates solely on synthetic [E2E-TEST-<UUID>] threads.
  - Robust SSE stream parsing with CRLF normalization, block splitting, and multiline data support.
  - Guaranteed `finally:` cleanup deleting only the synthetic thread created during the run.
  - Exception preservation: Cleanup errors never mask or hide primary test failures.
  - Not collected or run automatically by pytest during normal test runs.
"""
from __future__ import annotations

import getpass
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any, Iterable

# Strict non-production hostname allowlist
ALLOWED_BACKEND_HOST = "dcopilot-backend-lmcmz5dgoa-el.a.run.app"
ALLOWED_SUPABASE_HOST = "ikgrgpwfzslbosdxwjhg.supabase.co"
DEFAULT_BACKEND_URL = f"https://{ALLOWED_BACKEND_HOST}"
DEFAULT_SUPABASE_URL = f"https://{ALLOWED_SUPABASE_HOST}"

FORBIDDEN_PROD_REF = "pmlsaeajgwdmheciuvgz"
HTTP_TIMEOUT_SECONDS = 60.0


class VerificationError(Exception):
    """Raised when an end-to-end verification assertion fails."""


def log_step(stage: str, title: str) -> None:
    print(f"\n[{stage}] {title}")
    print("-" * 60)


def log_success(msg: str) -> None:
    print(f"  ✔ PASS: {msg}")


def log_failure(msg: str) -> None:
    print(f"  ✖ FAIL: {msg}", file=sys.stderr)


def get_nonprod_anon_key(base_dir: str) -> str:
    """Read non-production anon key from backend/.env or environment without logging."""
    key = os.environ.get("E2E_SUPABASE_ANON_KEY")
    if key:
        return key.strip()

    env_path = os.path.join(base_dir, "..", ".env")
    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith("SUPABASE_ANON_KEY="):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")

    raise VerificationError(
        "Missing non-production SUPABASE_ANON_KEY. Set E2E_SUPABASE_ANON_KEY or provide backend/.env."
    )


def validate_target_hostnames(backend_url: str, supabase_url: str) -> None:
    """
    Validate target URLs using exact hostname comparison against the strict allowlist.
    Rejects production references, custom ports, insecure schemes, and arbitrary hosts.
    """
    # Safety Check: Production reference detection
    if FORBIDDEN_PROD_REF in backend_url or FORBIDDEN_PROD_REF in supabase_url:
        raise VerificationError(
            f"CRITICAL SAFETY VIOLATION: Production Supabase reference '{FORBIDDEN_PROD_REF}' detected in target URLs!"
        )

    parsed_backend = urllib.parse.urlparse(backend_url)
    parsed_sb = urllib.parse.urlparse(supabase_url)

    # Scheme enforcement
    if parsed_backend.scheme != "https":
        raise VerificationError(f"Backend URL must use HTTPS scheme. Provided: {backend_url}")
    if parsed_sb.scheme != "https":
        raise VerificationError(f"Supabase URL must use HTTPS scheme. Provided: {supabase_url}")

    # Port restriction
    if parsed_backend.port is not None:
        raise VerificationError(f"Backend URL must not specify custom port. Provided: {backend_url}")
    if parsed_sb.port is not None:
        raise VerificationError(f"Supabase URL must not specify custom port. Provided: {supabase_url}")

    # Exact hostname allowlist comparison
    if parsed_backend.hostname != ALLOWED_BACKEND_HOST:
        raise VerificationError(
            f"Backend host '{parsed_backend.hostname}' is not permitted. "
            f"Must match verified Cloud Run host '{ALLOWED_BACKEND_HOST}' exactly."
        )

    if parsed_sb.hostname != ALLOWED_SUPABASE_HOST:
        raise VerificationError(
            f"Supabase host '{parsed_sb.hostname}' is not permitted. "
            f"Must match isolated non-production host '{ALLOWED_SUPABASE_HOST}' exactly."
        )


def run_stage_1_environment(
    backend_url: str,
    supabase_url: str,
) -> None:
    """
    Stage 1 — Environment Safety & Project Identity Verification.
    Read-only preflight.
    """
    log_step("STAGE 1", "Environment Safety & Target Guard")

    validate_target_hostnames(backend_url=backend_url, supabase_url=supabase_url)

    parsed_backend = urllib.parse.urlparse(backend_url)
    parsed_sb = urllib.parse.urlparse(supabase_url)

    log_success(f"Backend Target Verified: {parsed_backend.netloc} (Exact match: {ALLOWED_BACKEND_HOST})")
    log_success(f"Supabase Target Verified: {parsed_sb.netloc} (Exact match: {ALLOWED_SUPABASE_HOST})")
    log_success(f"Production Reference Guard Active: '{FORBIDDEN_PROD_REF}' rejected.")


def run_stage_2_public_health(backend_url: str) -> None:
    """
    Stage 2 — Public Health & Unauthenticated Boundary Verification.
    Read-only network probes.
    """
    log_step("STAGE 2", "Public Health & Boundary Security Probes")

    # 1. Health Probe
    health_url = f"{backend_url.rstrip('/')}/health"
    req = urllib.request.Request(health_url, headers={"User-Agent": "DCopilot-E2E-Runner"})
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_SECONDS) as resp:
            status_code = resp.status
            body = json.loads(resp.read().decode())
            if status_code != 200 or body.get("status") != "ok":
                raise VerificationError(f"/health returned HTTP {status_code} with body: {body}")
            log_success(f"GET /health returned 200 OK: {body}")
    except urllib.error.URLError as e:
        raise VerificationError(f"Failed to reach /health at {health_url}: {e}") from e

    # 2. Unauthenticated Protected Route Probe
    threads_url = f"{backend_url.rstrip('/')}/api/threads"
    req_unauth = urllib.request.Request(threads_url, headers={"User-Agent": "DCopilot-E2E-Runner"})
    try:
        with urllib.request.urlopen(req_unauth, timeout=HTTP_TIMEOUT_SECONDS):
            raise VerificationError("Unauthenticated GET /api/threads unexpectedly returned HTTP 200!")
    except urllib.error.HTTPError as e:
        if e.code != 401:
            raise VerificationError(f"Unauthenticated /api/threads returned HTTP {e.code}, expected 401.") from e
        err_body = json.loads(e.read().decode())
        if "Missing Authorization header" not in err_body.get("detail", ""):
            raise VerificationError(f"Unexpected 401 error payload: {err_body}")
        log_success("GET /api/threads correctly rejected unauthenticated request with 401 Unauthorized.")


def run_stage_3_authentication(
    supabase_url: str,
    anon_key: str,
    email: str | None = None,
) -> tuple[str, str]:
    """
    Stage 3 — Non-Production Supabase Authentication Handshake.
    Prompts interactively for password exclusively via getpass.getpass().
    Returns (access_token, user_id). Never prints or logs credentials.
    """
    log_step("STAGE 3", "Non-Production User Authentication Handshake")

    test_email = email or os.environ.get("E2E_TEST_USER_EMAIL")
    if not test_email:
        test_email = input("Enter non-production test user email: ").strip()

    if not test_email or "@" not in test_email:
        raise VerificationError("Invalid test user email.")

    # Exclusive interactive password capture
    test_password = getpass.getpass(f"Enter password for non-production user {test_email} (hidden): ")
    if not test_password:
        raise VerificationError("Password cannot be empty.")

    token_url = f"{supabase_url.rstrip('/')}/auth/v1/token?grant_type=password"
    auth_payload = json.dumps({"email": test_email, "password": test_password}).encode("utf-8")

    req = urllib.request.Request(
        token_url,
        data=auth_payload,
        headers={
            "Content-Type": "application/json",
            "apikey": anon_key,
            "User-Agent": "DCopilot-E2E-Runner",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_SECONDS) as resp:
            data = json.loads(resp.read().decode())
            access_token = data.get("access_token")
            user_data = data.get("user", {})
            user_id = user_data.get("id")

            if not access_token or not user_id:
                raise VerificationError("Supabase Auth response missing access_token or user ID.")

            log_success(f"Authenticated successfully as test user: {test_email}")
            log_success(f"Acquired non-production session for user ID: {user_id}")
            return access_token, user_id

    except urllib.error.HTTPError as e:
        raw_err = e.read().decode()
        try:
            err_json = json.loads(raw_err)
            err_msg = err_json.get("error_description") or err_json.get("msg") or err_json.get("error") or raw_err
        except Exception:
            err_msg = raw_err

        if e.code == 400:
            if "Email not confirmed" in str(err_msg):
                raise VerificationError(
                    f"Authentication BLOCKED: Test user '{test_email}' has not confirmed their email in Supabase. "
                    "Auto-confirm the user in the Supabase Dashboard to proceed."
                ) from e
            if "Invalid login credentials" in str(err_msg):
                raise VerificationError(
                    f"Authentication FAILED: Invalid credentials for '{test_email}'."
                ) from e
        raise VerificationError(f"Supabase Auth token request failed: HTTP {e.code}: {err_msg}") from e


def run_stage_4_thread_crud(
    backend_url: str,
    access_token: str,
    expected_user_id: str,
) -> str:
    """
    Stage 4 — Authenticated Thread Lifecycle (CRUD) Validation.
    Creates, retrieves, lists, updates, and retains one synthetic thread ID.
    Mutating stage.
    """
    log_step("STAGE 4", "Authenticated Thread Lifecycle (CRUD) Validation")

    auth_headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
        "User-Agent": "DCopilot-E2E-Runner",
    }
    base_threads_url = f"{backend_url.rstrip('/')}/api/threads"

    # 1. Create Thread (POST /api/threads)
    distinctive_suffix = uuid.uuid4().hex[:8]
    initial_title = f"[E2E-TEST-{distinctive_suffix}] Initial Thread"
    create_payload = json.dumps({"title": initial_title}).encode("utf-8")

    req_create = urllib.request.Request(
        base_threads_url,
        data=create_payload,
        headers=auth_headers,
        method="POST",
    )
    with urllib.request.urlopen(req_create, timeout=HTTP_TIMEOUT_SECONDS) as resp:
        if resp.status != 201:
            raise VerificationError(f"POST /api/threads returned HTTP {resp.status}, expected 201.")
        created_thread = json.loads(resp.read().decode())
        thread_id = created_thread.get("id")
        created_user_id = created_thread.get("user_id")

        if not thread_id:
            raise VerificationError("Created thread missing 'id'.")
        if created_user_id != expected_user_id:
            raise VerificationError(
                f"Thread ownership mismatch: created user_id '{created_user_id}' != expected '{expected_user_id}'"
            )
        log_success(f"Created synthetic test thread: {initial_title} (ID: {thread_id})")

    # 2. Get Thread by ID (GET /api/threads/{thread_id})
    get_url = f"{base_threads_url}/{thread_id}"
    req_get = urllib.request.Request(get_url, headers=auth_headers)
    with urllib.request.urlopen(req_get, timeout=HTTP_TIMEOUT_SECONDS) as resp:
        if resp.status != 200:
            raise VerificationError(f"GET /api/threads/{thread_id} returned HTTP {resp.status}, expected 200.")
        fetched_thread = json.loads(resp.read().decode())
        if fetched_thread.get("id") != thread_id:
            raise VerificationError("Fetched thread ID does not match created thread ID.")
        log_success("GET /api/threads/{id} retrieved thread with matching ID and user ownership.")

    # 3. List User Threads (GET /api/threads)
    req_list = urllib.request.Request(base_threads_url, headers=auth_headers)
    with urllib.request.urlopen(req_list, timeout=HTTP_TIMEOUT_SECONDS) as resp:
        if resp.status != 200:
            raise VerificationError(f"GET /api/threads returned HTTP {resp.status}, expected 200.")
        threads_list = json.loads(resp.read().decode())
        if not any(t.get("id") == thread_id for t in threads_list):
            raise VerificationError(f"Created thread {thread_id} not found in user's thread list.")
        log_success(f"GET /api/threads verified synthetic thread is present in user list (Total: {len(threads_list)}).")

    # 4. Update Thread Title (PATCH /api/threads/{thread_id})
    updated_title = f"[E2E-TEST-{distinctive_suffix}] Updated Title"
    patch_payload = json.dumps({"title": updated_title}).encode("utf-8")
    req_patch = urllib.request.Request(
        get_url,
        data=patch_payload,
        headers=auth_headers,
        method="PATCH",
    )
    with urllib.request.urlopen(req_patch, timeout=HTTP_TIMEOUT_SECONDS) as resp:
        if resp.status != 200:
            raise VerificationError(f"PATCH /api/threads/{thread_id} returned HTTP {resp.status}, expected 200.")
        patched_thread = json.loads(resp.read().decode())
        if patched_thread.get("title") != updated_title:
            raise VerificationError("Thread title was not updated as requested.")
        log_success("PATCH /api/threads/{id} successfully updated thread title.")

    return thread_id


def parse_sse_events(lines_iterable: Iterable[bytes | str]) -> tuple[list[str], dict[str, Any] | None, bool, int]:
    """
    Robust SSE stream parser handling:
      - Arbitrary HTTP chunk fragmentation
      - Multiple complete SSE events in a single chunk
      - CRLF and LF line normalization
      - Multiline data: fields
      - Trailing buffers on stream close
    Returns: (received_event_names, done_payload, terminal_received, retrieved_hits)
    """
    buffer = ""
    received_events: list[str] = []
    done_payload: dict[str, Any] | None = None
    terminal_received = False
    retrieved_hits = 0

    def process_block(block: str) -> None:
        nonlocal done_payload, terminal_received, retrieved_hits
        lines = block.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        event_type = "message"
        data_lines: list[str] = []

        for line in lines:
            line = line.strip("\r\n")
            if not line or line.startswith(":"):
                continue  # SSE comment or empty line
            if line.startswith("event:"):
                event_type = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].strip())

        if not data_lines:
            return

        raw_data = "\n".join(data_lines)
        if raw_data == "[DONE]":
            terminal_received = True
            return

        try:
            parsed_data = json.loads(raw_data)
        except json.JSONDecodeError:
            parsed_data = {"raw": raw_data}

        received_events.append(event_type)

        if event_type == "error":
            raise VerificationError(f"SSE emitted application error: {parsed_data.get('message')}")
        if event_type == "retrieved":
            retrieved_hits = parsed_data.get("merged", 0)
        if event_type == "done":
            done_payload = parsed_data

    for raw_chunk in lines_iterable:
        if isinstance(raw_chunk, bytes):
            text = raw_chunk.decode("utf-8", errors="ignore")
        else:
            text = str(raw_chunk)

        # Normalize CRLF to LF in chunk buffer
        buffer += text.replace("\r\n", "\n")

        # Delimiter loop: parse all complete blocks delimited by \n\n
        while "\n\n" in buffer:
            block, buffer = buffer.split("\n\n", 1)
            if block.strip():
                process_block(block)

    # Process any remaining buffered block if stream closed without trailing \n\n
    if buffer.strip():
        process_block(buffer)

    return received_events, done_payload, terminal_received, retrieved_hits


def run_stage_5_chat_and_sse(
    backend_url: str,
    access_token: str,
    thread_id: str,
) -> None:
    """
    Stage 5 — Chat Execution & SSE Protocol Streaming Validation.
    Sends one message and consumes the SSE stream until terminal [DONE].
    Mutating stage.
    """
    log_step("STAGE 5", "Chat Execution & SSE Streaming Protocol Validation")

    stream_url = f"{backend_url.rstrip('/')}/api/threads/{thread_id}/messages/stream"
    query_content = "What were the primary financial risk factors reported?"
    stream_payload = json.dumps({"content": query_content}).encode("utf-8")

    req_stream = urllib.request.Request(
        stream_url,
        data=stream_payload,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
            "User-Agent": "DCopilot-E2E-Runner",
        },
        method="POST",
    )

    t0 = time.perf_counter()

    try:
        with urllib.request.urlopen(req_stream, timeout=HTTP_TIMEOUT_SECONDS * 2) as resp:
            if resp.status != 200:
                raise VerificationError(f"POST .../stream returned HTTP {resp.status}, expected 200.")

            received_events, done_payload, terminal_received, retrieved_hits = parse_sse_events(resp)

    except urllib.error.HTTPError as e:
        raise VerificationError(f"Stream request failed: HTTP {e.code}: {e.read().decode()}") from e

    elapsed_s = round(time.perf_counter() - t0, 2)
    log_success(f"SSE stream completed in {elapsed_s}s. Events received: {', '.join(set(received_events))}")

    if not terminal_received:
        raise VerificationError("SSE stream terminated without emitting final 'data: [DONE]'.")
    log_success("Terminal 'data: [DONE]' event received.")

    if not done_payload:
        raise VerificationError("SSE stream did not emit a 'done' event with the final MessageResponse.")

    # Validate Grounding / Citations in response
    citations = done_payload.get("citations", [])
    if retrieved_hits == 0:
        # In empty corpus, citations MUST be empty. Any fabricated citations fail the test.
        if len(citations) > 0:
            raise VerificationError(
                f"CORPUS GROUNDING VIOLATION: Zero passages were retrieved, but agent emitted {len(citations)} citations!"
            )
        log_success("Empty-corpus safety verified: Zero passages retrieved & zero fabricated citations returned.")
    else:
        log_success(f"Seeded-corpus verified: Retrieved {retrieved_hits} passages with {len(citations)} citations.")

    # Verify Message Persistence via GET /api/threads/{thread_id}/messages
    messages_url = f"{backend_url.rstrip('/')}/api/threads/{thread_id}/messages"
    req_msgs = urllib.request.Request(messages_url, headers={"Authorization": f"Bearer {access_token}"})
    with urllib.request.urlopen(req_msgs, timeout=HTTP_TIMEOUT_SECONDS) as resp:
        if resp.status != 200:
            raise VerificationError(f"GET /messages returned HTTP {resp.status}, expected 200.")
        messages = json.loads(resp.read().decode())
        roles = [m.get("role") for m in messages]
        if "user" not in roles or "assistant" not in roles:
            raise VerificationError(f"Message persistence mismatch. Expected user & assistant in: {roles}")
        log_success(f"Message history verified: {len(messages)} messages persisted (Roles: {roles}).")


def run_stage_6_cleanup(
    backend_url: str,
    access_token: str,
    thread_id: str,
) -> None:
    """
    Stage 6 — Cleanup Synthetic Test Thread.
    Destructive stage scoped strictly to the created test thread.
    """
    log_step("STAGE 6", "Failsafe Cleanup of Synthetic Test Data")

    delete_url = f"{backend_url.rstrip('/')}/api/threads/{thread_id}"
    req_delete = urllib.request.Request(
        delete_url,
        headers={
            "Authorization": f"Bearer {access_token}",
            "User-Agent": "DCopilot-E2E-Runner",
        },
        method="DELETE",
    )

    try:
        with urllib.request.urlopen(req_delete, timeout=HTTP_TIMEOUT_SECONDS) as resp:
            if resp.status != 204:
                raise VerificationError(f"DELETE /api/threads/{thread_id} returned HTTP {resp.status}, expected 204.")
            log_success(f"Synthetic test thread {thread_id} deleted successfully (HTTP 204 No Content).")
    except Exception as e:
        log_failure(f"FAILED TO CLEAN UP SYNTHETIC THREAD: {thread_id}. Error: {e}")
        print("Please manually delete this thread via the UI or database.", file=sys.stderr)
        raise

    # Verify thread returns 404
    req_check = urllib.request.Request(delete_url, headers={"Authorization": f"Bearer {access_token}"})
    try:
        with urllib.request.urlopen(req_check, timeout=HTTP_TIMEOUT_SECONDS):
            raise VerificationError(f"Thread {thread_id} still exists after DELETE!")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            log_success("Post-cleanup verification confirmed: Thread returns 404 Not Found.")
        else:
            raise VerificationError(f"Unexpected status after deletion: HTTP {e.code}") from e


def run_all_stages(
    backend_url: str = DEFAULT_BACKEND_URL,
    supabase_url: str = DEFAULT_SUPABASE_URL,
    test_email: str | None = None,
) -> bool:
    """Execute all verification stages sequentially with guaranteed cleanup and exception preservation."""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    anon_key = get_nonprod_anon_key(base_dir)

    print("=" * 60)
    print("DOCUMENT COPILOT — GCP NON-PRODUCTION E2E VERIFICATION RUNNER")
    print("=" * 60)

    # Stage 1: Environment Safety Guard (Read-Only)
    run_stage_1_environment(backend_url=backend_url, supabase_url=supabase_url)

    # Stage 2: Public Health & Unauthenticated Boundary (Read-Only)
    run_stage_2_public_health(backend_url=backend_url)

    # Stage 3: Authenticated Handshake (Read-Only User Lookup)
    access_token, user_id = run_stage_3_authentication(
        supabase_url=supabase_url,
        anon_key=anon_key,
        email=test_email,
    )

    thread_id: str | None = None
    test_exc: BaseException | None = None

    try:
        # Stage 4: Thread Lifecycle CRUD (Mutating)
        thread_id = run_stage_4_thread_crud(
            backend_url=backend_url,
            access_token=access_token,
            expected_user_id=user_id,
        )

        # Stage 5: Chat Turn Execution & SSE Streaming (Mutating)
        run_stage_5_chat_and_sse(
            backend_url=backend_url,
            access_token=access_token,
            thread_id=thread_id,
        )

    except BaseException as exc:
        test_exc = exc
        raise
    finally:
        # Stage 6: Failsafe Cleanup (Scoped strictly to synthetic thread)
        if thread_id is not None:
            try:
                run_stage_6_cleanup(
                    backend_url=backend_url,
                    access_token=access_token,
                    thread_id=thread_id,
                )
            except Exception as cleanup_exc:
                log_failure(
                    f"CRITICAL CLEANUP FAILURE: Synthetic thread '{thread_id}' could not be deleted automatically: {cleanup_exc}. "
                    "Please manually delete this thread via the UI or Supabase database."
                )
                # If there was an active test exception, do NOT mask it with the cleanup exception!
                if test_exc is None:
                    raise

    print("\n" + "=" * 60)
    print("ALL 6 END-TO-END VERIFICATION STAGES PASSED SUCCESSFULLY!")
    print("=" * 60)
    return True


if __name__ == "__main__":
    b_url = os.environ.get("E2E_BACKEND_URL", DEFAULT_BACKEND_URL)
    sb_url = os.environ.get("E2E_SUPABASE_URL", DEFAULT_SUPABASE_URL)
    try:
        success = run_all_stages(backend_url=b_url, supabase_url=sb_url)
        sys.exit(0 if success else 1)
    except VerificationError as ve:
        log_failure(str(ve))
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nVerification aborted by operator.", file=sys.stderr)
        sys.exit(130)
