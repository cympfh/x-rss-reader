from starlette.applications import Starlette
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from app.main import RootPathMiddleware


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
