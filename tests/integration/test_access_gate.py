"""Access-password gate + single-port frontend hosting."""
from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app.main import create_app


def _client(tmp_path, **kw):
    app = create_app(database_url=f"sqlite:///{tmp_path}/t.db",
                     data_dir=tmp_path / "data", **kw)
    return TestClient(app)


def test_no_password_local_behavior_unchanged(tmp_path):
    with _client(tmp_path) as c:
        assert c.get("/api/v1/models").status_code == 200
        status = c.get("/api/v1/auth/status").json()["data"]
        assert status == {"auth_required": False, "authenticated": True}


def test_password_gate_blocks_and_allows(tmp_path):
    with _client(tmp_path, access_password="s3cret-pw") as c:
        # health + auth endpoints stay open
        assert c.get("/api/v1/health").status_code == 200
        assert c.get("/api/v1/auth/status").json()["data"] == {
            "auth_required": True, "authenticated": False}
        # no password -> 401, password never echoed
        r = c.get("/api/v1/models")
        assert r.status_code == 401
        assert "s3cret-pw" not in r.text
        # wrong header / wrong login -> 401
        assert c.get("/api/v1/models",
                     headers={"x-access-password": "nope"}).status_code == 401
        assert c.post("/api/v1/auth/login",
                      json={"password": "nope"}).status_code == 401
        # correct header passes
        assert c.get("/api/v1/models",
                     headers={"x-access-password": "s3cret-pw"}
                     ).status_code == 200
        # correct login sets cookie, subsequent requests pass
        r = c.post("/api/v1/auth/login", json={"password": "s3cret-pw"})
        assert r.status_code == 200
        assert "s3cret-pw" not in r.text
        assert c.get("/api/v1/models").status_code == 200
        assert c.get("/api/v1/auth/status").json()["data"]["authenticated"]


def test_single_port_serves_frontend_with_spa_fallback(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>surveyflow-spa</html>")
    (dist / "assets" / "app.js").write_text("console.log(1)")
    with _client(tmp_path, serve_frontend=True, frontend_dist=dist) as c:
        assert "surveyflow-spa" in c.get("/").text
        # SPA deep link falls back to index.html
        assert "surveyflow-spa" in c.get("/analysis").text
        assert c.get("/assets/app.js").status_code == 200
        # API still works and unknown API paths stay JSON, not SPA HTML
        assert c.get("/api/v1/health").json()["data"]["status"] == "ok"
        r = c.get("/api/v1/does-not-exist")
        assert r.status_code == 404 and "surveyflow-spa" not in r.text
        # path traversal cannot escape dist
        r = c.get("/../t.db")
        assert "surveyflow-spa" in r.text or r.status_code == 404
