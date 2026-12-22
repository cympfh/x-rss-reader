from starlette.applications import Starlette
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from app.main import RootPathMiddleware, create_app


async def health(_request):
    return JSONResponse({"status": "ok"})


async def index(_request):
    return PlainTextResponse("index")


def make_app():
    inner = Starlette(routes=[Route("/healthz", health), Route("/", index)])
    inner.add_middleware(RootPathMiddleware, prefix="/x")
    return inner


def test_root_path_prefix_and_unprefixed_healthz():
    with TestClient(make_app()) as client:
        assert client.get("/healthz").json() == {"status": "ok"}
        assert client.get("/x/healthz").json() == {"status": "ok"}
        redirected = client.get("/x", follow_redirects=False)
        assert redirected.status_code == 307
        assert redirected.headers["location"].endswith("/x/")
        assert client.get("/x/").text == "index"


def test_root_path_serves_static_and_api(db_file, monkeypatch):
    monkeypatch.setenv("ROOT_PATH", "/x")
    monkeypatch.setenv("DISABLE_SCHEDULER", "1")
    monkeypatch.setenv("DISABLE_STARTUP_FETCH", "1")
    application = create_app()
    with TestClient(application) as client:
        redirected = client.get("/x", follow_redirects=False)
        assert redirected.status_code == 307
        assert redirected.headers["location"].endswith("/x/")
        assert client.get("/x/").status_code == 200
        assert client.get("/x/healthz").status_code == 200
        assert client.get("/x/healthz").json() == {"status": "ok"}
        assert client.get("/x/api/bootstrap").status_code == 200
        js = client.get("/x/static/js/app.js")
        css = client.get("/x/static/css/app.css")
        favicon = client.get("/x/static/favicon.svg")
        assert js.status_code == 200, js.text
        assert css.status_code == 200, css.text
        assert favicon.status_code == 200, favicon.text
        assert "boot" in js.text or "apiUrl" in js.text
        assert "--bg" in css.text


def test_root_access_without_prefix(client):
    assert client.get("/").status_code == 200
    assert client.get("/healthz").status_code == 200
    assert client.get("/static/js/app.js").status_code == 200
    assert client.get("/static/css/app.css").status_code == 200
    assert client.get("/static/favicon.svg").status_code == 200
