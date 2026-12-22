from app.core.config import _parse_origins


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
