from app.config import normalize_database_url


def test_normalizes_railway_postgresql_url() -> None:
    assert (
        normalize_database_url("postgresql://user:pass@host:5432/db")
        == "postgresql+asyncpg://user:pass@host:5432/db"
    )


def test_normalizes_legacy_postgres_url() -> None:
    assert (
        normalize_database_url("postgres://user:pass@host:5432/db")
        == "postgresql+asyncpg://user:pass@host:5432/db"
    )


def test_keeps_explicit_async_driver() -> None:
    url = "postgresql+asyncpg://user:pass@host:5432/db"
    assert normalize_database_url(url) == url
