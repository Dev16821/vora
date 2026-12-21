from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.main import create_app


def test_frontend_routes_served(tmp_path):
    app = create_app(db_path=tmp_path / "test.db", register_default_handlers=False)
    client = TestClient(app)

    root = client.get("/")
    dist_dir = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if (dist_dir / "index.html").is_file():
        assert root.status_code == 200
        assert "VORA" in root.text
        assert "/assets/" in root.text
        asset_path = root.text.split('src="/assets/', 1)[1].split('"', 1)[0]
        asset = client.get(f"/assets/{asset_path}")
        assert asset.status_code == 200
        assert asset.headers["content-type"].startswith("text/javascript")
    else:
        assert root.status_code == 503

    static_index = client.get("/static/index.html")
    assert static_index.status_code == 200
    assert "VORA" in static_index.text
