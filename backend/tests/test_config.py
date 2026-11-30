"""
Unit tests for app.config.

Tests that:
  - Settings loads without error when all required env vars are present.
  - cors_origins property parses correctly.
  - Agent execution limits are set to conservative defaults.

These tests do NOT call any external API or database. They rely only on the
environment file being present and parseable. Mark with 'not integration' to
run in CI without real credentials.
"""
from __future__ import annotations


def test_settings_loads_successfully() -> None:
    """Settings should load without raising if .env is populated correctly."""
    # If this import fails, the test fails with a clear ImportError / ValidationError.
    from app.config import settings

    assert settings.supabase_url.startswith("http"), "SUPABASE_URL should be a URL"
    assert len(settings.supabase_anon_key) > 20, "SUPABASE_ANON_KEY should be a non-trivial key"
    assert len(settings.openai_api_key) > 10, "OPENAI_API_KEY should be non-trivial"


def test_cors_origins_parsed_as_list() -> None:
    """cors_origins should always return a list, even from a comma-separated string."""
    from app.config import settings

    origins = settings.cors_origins
    assert isinstance(origins, list), "cors_origins should be a list"
    assert all(o.startswith("http") for o in origins), "each origin should be a URL"


def test_conservative_agent_defaults() -> None:
    """Agent execution limits should be set to conservative free-tier values by default."""
    from app.config import settings

    assert settings.agent_max_tool_calls <= 10, "max_tool_calls should be conservative"
    assert settings.agent_max_iterations <= 10, "max_iterations should be conservative"
    assert settings.retrieval_max_chunks <= 20, "max_chunks should be bounded"
    assert settings.llm_max_output_tokens <= 4096, "max_output_tokens should be bounded"


def test_embedding_dimensions_positive() -> None:
    """Embedding dimensions must be a positive integer matching a known model."""
    from app.config import settings

    assert settings.openai_embedding_dimensions > 0
    # Known dimension sets for common models:
    #   768  — smaller models
    #   1024 — medium models
    #   1536 — openai/text-embedding-3-small
    #   2048 — nvidia/nemotron-3-embed-1b:free  ← current OpenRouter free default
    #   3072 — openai/text-embedding-3-large
    #   4096 — nvidia/nemotron-3.5-embed-8b:free
    valid_dims = {768, 1024, 1536, 2048, 3072, 4096}
    assert settings.openai_embedding_dimensions in valid_dims, (
        f"Unexpected embedding dims {settings.openai_embedding_dimensions} — "
        "verify this matches your pgvector column before running migrations"
    )


def test_service_role_key_not_configured() -> None:
    """Verify that supabase_service_role_key is not an attribute of settings."""
    from app.config import settings

    assert not hasattr(settings, "supabase_service_role_key"), (
        "supabase_service_role_key should not be declared in Settings; it is unused."
    )


VALID_PROJECT_REF = "abcdefghijklmnopqrst"
OTHER_VALID_REF = "zyxwvutsrqponmlkjihg"


def test_privileged_db_role_rejected_in_production() -> None:
    """In production, connecting as postgres must fail fast at startup."""
    import pytest
    from pydantic import ValidationError

    from app.config import Settings

    with pytest.raises(ValidationError) as exc_info:
        Settings(
            app_env="production",
            supabase_url=f"https://{VALID_PROJECT_REF}.supabase.co",
            supabase_anon_key="test-anon-key-that-is-long-enough",
            database_url=f"postgresql://postgres.{VALID_PROJECT_REF}:secretpassword123@aws-0-us-east-1.pooler.supabase.com:5432/postgres?sslmode=require",
            openai_api_key="sk-test-key-long-enough",
        )

    err_str = str(exc_info.value)
    assert "Invalid database role 'postgres'" in err_str
    # Crucial security guarantee: password must NEVER be leaked in the error
    assert "secretpassword123" not in err_str


def test_privileged_db_role_rejected_when_enforced() -> None:
    """When enforce_least_privilege is True, connecting as supabase_admin must fail even in dev."""
    import pytest
    from pydantic import ValidationError

    from app.config import Settings

    with pytest.raises(ValidationError) as exc_info:
        Settings(
            app_env="development",
            enforce_least_privilege=True,
            supabase_url=f"https://{VALID_PROJECT_REF}.supabase.co",
            supabase_anon_key="test-anon-key-that-is-long-enough",
            database_url=f"postgresql://supabase_admin.{VALID_PROJECT_REF}:secretpassword123@localhost:5432/postgres",
            openai_api_key="sk-test-key-long-enough",
        )

    err_str = str(exc_info.value)
    assert "Invalid database role 'supabase_admin'" in err_str
    assert "secretpassword123" not in err_str


def test_dcopilot_app_role_accepted_in_production() -> None:
    """In production, connecting as dedicated dcopilot_app.<PROJECT_REF> must succeed."""
    from app.config import Settings

    prod_settings = Settings(
        app_env="production",
        supabase_url=f"https://{VALID_PROJECT_REF}.supabase.co",
        supabase_anon_key="test-anon-key-that-is-long-enough",
        database_url=f"postgresql://dcopilot_app.{VALID_PROJECT_REF}:secret@aws-0-us-east-1.pooler.supabase.com:5432/postgres?sslmode=require",
        openai_api_key="sk-test-key-long-enough",
    )
    assert prod_settings.app_env == "production"
    assert "dcopilot_app" in prod_settings.database_url


def test_plain_dcopilot_app_rejected_in_production() -> None:
    """Plain dcopilot_app without project ref is rejected (pooler requires project ref)."""
    import pytest
    from pydantic import ValidationError

    from app.config import Settings

    with pytest.raises(ValidationError) as exc_info:
        Settings(
            app_env="production",
            supabase_url=f"https://{VALID_PROJECT_REF}.supabase.co",
            supabase_anon_key="test-anon-key-that-is-long-enough",
            database_url="postgresql://dcopilot_app:secret123@aws-0-us-east-1.pooler.supabase.com:5432/postgres?sslmode=require",
            openai_api_key="sk-test-key-long-enough",
        )

    err_str = str(exc_info.value)
    assert "Missing Supabase project reference" in err_str
    assert "secret123" not in err_str


def test_empty_project_ref_rejected() -> None:
    """dcopilot_app. with empty project ref is rejected."""
    import pytest
    from pydantic import ValidationError

    from app.config import Settings

    with pytest.raises(ValidationError) as exc_info:
        Settings(
            app_env="production",
            supabase_url=f"https://{VALID_PROJECT_REF}.supabase.co",
            supabase_anon_key="test-anon-key-that-is-long-enough",
            database_url="postgresql://dcopilot_app.:secret123@aws-0-us-east-1.pooler.supabase.com:5432/postgres?sslmode=require",
            openai_api_key="sk-test-key-long-enough",
        )

    err_str = str(exc_info.value)
    assert "Project reference cannot be empty" in err_str
    assert "secret123" not in err_str


def test_project_ref_invalid_length_19_rejected() -> None:
    """19-character project reference is rejected."""
    import pytest
    from pydantic import ValidationError

    from app.config import Settings

    with pytest.raises(ValidationError) as exc_info:
        Settings(
            app_env="production",
            supabase_url="https://abcdefghijklmnopqrs.supabase.co",
            supabase_anon_key="test-anon-key-that-is-long-enough",
            database_url="postgresql://dcopilot_app.abcdefghijklmnopqrs:secret123@aws-0-us-east-1.pooler.supabase.com:5432/postgres?sslmode=require",
            openai_api_key="sk-test-key-long-enough",
        )

    err_str = str(exc_info.value)
    assert "Must be exactly 20 lowercase letters" in err_str
    assert "secret123" not in err_str


def test_project_ref_invalid_length_21_rejected() -> None:
    """21-character project reference is rejected."""
    import pytest
    from pydantic import ValidationError

    from app.config import Settings

    with pytest.raises(ValidationError) as exc_info:
        Settings(
            app_env="production",
            supabase_url="https://abcdefghijklmnopqrstu.supabase.co",
            supabase_anon_key="test-anon-key-that-is-long-enough",
            database_url="postgresql://dcopilot_app.abcdefghijklmnopqrstu:secret123@aws-0-us-east-1.pooler.supabase.com:5432/postgres?sslmode=require",
            openai_api_key="sk-test-key-long-enough",
        )

    err_str = str(exc_info.value)
    assert "Must be exactly 20 lowercase letters" in err_str
    assert "secret123" not in err_str


def test_project_ref_uppercase_rejected() -> None:
    """Uppercase letters in project reference are rejected."""
    import pytest
    from pydantic import ValidationError

    from app.config import Settings

    with pytest.raises(ValidationError) as exc_info:
        Settings(
            app_env="production",
            supabase_url="https://ABCDEFGHIJKLMNOPQRST.supabase.co",
            supabase_anon_key="test-anon-key-that-is-long-enough",
            database_url="postgresql://dcopilot_app.ABCDEFGHIJKLMNOPQRST:secret123@aws-0-us-east-1.pooler.supabase.com:5432/postgres?sslmode=require",
            openai_api_key="sk-test-key-long-enough",
        )

    err_str = str(exc_info.value)
    assert "Must be exactly 20 lowercase letters" in err_str
    assert "secret123" not in err_str


def test_project_ref_digits_rejected() -> None:
    """Digits in project reference are rejected (official supabase format is 20 lowercase letters)."""
    import pytest
    from pydantic import ValidationError

    from app.config import Settings

    with pytest.raises(ValidationError) as exc_info:
        Settings(
            app_env="production",
            supabase_url="https://abcdefghijklmnopqrs1.supabase.co",
            supabase_anon_key="test-anon-key-that-is-long-enough",
            database_url="postgresql://dcopilot_app.abcdefghijklmnopqrs1:secret123@aws-0-us-east-1.pooler.supabase.com:5432/postgres?sslmode=require",
            openai_api_key="sk-test-key-long-enough",
        )

    err_str = str(exc_info.value)
    assert "Must be exactly 20 lowercase letters" in err_str
    assert "secret123" not in err_str


def test_project_ref_hyphen_rejected() -> None:
    """Hyphens in project reference are rejected."""
    import pytest
    from pydantic import ValidationError

    from app.config import Settings

    with pytest.raises(ValidationError) as exc_info:
        Settings(
            app_env="production",
            supabase_url="https://abcdef-ghijklmnopqrs.supabase.co",
            supabase_anon_key="test-anon-key-that-is-long-enough",
            database_url="postgresql://dcopilot_app.abcdef-ghijklmnopqrs:secret123@aws-0-us-east-1.pooler.supabase.com:5432/postgres?sslmode=require",
            openai_api_key="sk-test-key-long-enough",
        )

    err_str = str(exc_info.value)
    assert "Must be exactly 20 lowercase letters" in err_str
    assert "secret123" not in err_str


def test_project_ref_mismatch_with_supabase_url_rejected() -> None:
    """Mismatch between DATABASE_URL project ref and SUPABASE_URL project ref is rejected."""
    import pytest
    from pydantic import ValidationError

    from app.config import Settings

    with pytest.raises(ValidationError) as exc_info:
        Settings(
            app_env="production",
            supabase_url=f"https://{OTHER_VALID_REF}.supabase.co",
            supabase_anon_key="test-anon-key-that-is-long-enough",
            database_url=f"postgresql://dcopilot_app.{VALID_PROJECT_REF}:secret123@aws-0-us-east-1.pooler.supabase.com:5432/postgres?sslmode=require",
            openai_api_key="sk-test-key-long-enough",
        )

    err_str = str(exc_info.value)
    assert "Project reference mismatch" in err_str
    assert VALID_PROJECT_REF in err_str
    assert OTHER_VALID_REF in err_str
    assert "secret123" not in err_str


def test_arbitrary_role_rejected() -> None:
    """Arbitrary role other than dcopilot_app is rejected."""
    import pytest
    from pydantic import ValidationError

    from app.config import Settings

    with pytest.raises(ValidationError) as exc_info:
        Settings(
            app_env="production",
            supabase_url=f"https://{VALID_PROJECT_REF}.supabase.co",
            supabase_anon_key="test-anon-key-that-is-long-enough",
            database_url=f"postgresql://some_other_role.{VALID_PROJECT_REF}:secret123@aws-0-us-east-1.pooler.supabase.com:5432/postgres?sslmode=require",
            openai_api_key="sk-test-key-long-enough",
        )

    err_str = str(exc_info.value)
    assert "Invalid database role 'some_other_role'" in err_str
    assert "secret123" not in err_str


def test_missing_database_username_rejected() -> None:
    """Missing username in URL is rejected."""
    import pytest
    from pydantic import ValidationError

    from app.config import Settings

    with pytest.raises(ValidationError) as exc_info:
        Settings(
            app_env="production",
            supabase_url=f"https://{VALID_PROJECT_REF}.supabase.co",
            supabase_anon_key="test-anon-key-that-is-long-enough",
            database_url="postgresql://:secret123@aws-0-us-east-1.pooler.supabase.com:5432/postgres?sslmode=require",
            openai_api_key="sk-test-key-long-enough",
        )

    err_str = str(exc_info.value)
    assert "Missing database username" in err_str
    assert "secret123" not in err_str


def test_postgres_role_allowed_in_local_development() -> None:
    """In development without enforce_least_privilege, postgres role is allowed."""
    from app.config import Settings

    dev_settings = Settings(
        app_env="development",
        enforce_least_privilege=False,
        supabase_url="https://test.supabase.co",
        supabase_anon_key="test-anon-key-that-is-long-enough",
        database_url="postgresql://postgres:postgres@localhost:5432/postgres",
        openai_api_key="sk-test-key-long-enough",
    )
    assert dev_settings.app_env == "development"
