import pytest
from pydantic import ValidationError

from app.config import DEV_SECRET, Settings


def test_render_database_urls_get_the_psycopg_driver():
    for url in ("postgres://u:p@h:5432/d", "postgresql://u:p@h:5432/d"):
        assert Settings(database_url=url).database_url == "postgresql+psycopg://u:p@h:5432/d"
    already = "postgresql+psycopg://u:p@h/d"
    assert Settings(database_url=already).database_url == already


def test_cors_origins_take_a_comma_list_or_json():
    assert Settings(cors_origins="https://a.example, https://b.example/").cors_origin_list == [
        "https://a.example",
        "https://b.example",
    ]
    assert Settings(cors_origins='["https://a.example"]').cors_origin_list == ["https://a.example"]


def test_cors_origins_from_the_environment(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "https://web.example,https://www.example")
    assert Settings().cors_origin_list == ["https://web.example", "https://www.example"]


def test_production_refuses_the_public_default_key():
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(environment="production")
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(environment="production", secret_key="short")
    assert Settings(environment="production", secret_key="x" * 40).secret_key == "x" * 40
    # Local development keeps working with no setup.
    assert Settings().secret_key == DEV_SECRET
