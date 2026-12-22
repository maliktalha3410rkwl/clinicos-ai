from app.core.config import _parse_origins, normalize_async_database_url, normalize_sync_database_url


def test_parse_origins_accepts_json_array_from_env_file():
    assert _parse_origins('["http://localhost:5173","http://127.0.0.1:5173"]') == (
        'http://localhost:5173',
        'http://127.0.0.1:5173',
    )


def test_parse_origins_accepts_comma_separated_values():
    assert _parse_origins('http://localhost:5173, http://127.0.0.1:5173') == (
        'http://localhost:5173',
        'http://127.0.0.1:5173',
    )


def test_normalize_render_postgres_urls():
    render_url = 'postgresql://clinicos:secret@dpg-abc-a.oregon-postgres.render.com/clinicos?sslmode=require'
    async_url = normalize_async_database_url(render_url)
    assert async_url == 'postgresql+asyncpg://clinicos:secret@dpg-abc-a.oregon-postgres.render.com/clinicos?ssl=require'
    sync_url = normalize_sync_database_url('sqlite:///./clinicos.db', async_url)
    assert sync_url == 'postgresql+psycopg://clinicos:secret@dpg-abc-a.oregon-postgres.render.com/clinicos?sslmode=require'

    legacy_render = normalize_async_database_url('postgres://u:p@host/db')
    assert legacy_render == 'postgresql+asyncpg://u:p@host/db'
    assert normalize_sync_database_url('', legacy_render) == 'postgresql+psycopg://u:p@host/db'
