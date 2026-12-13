"""Attach the infrastructure workspace to the existing KVM Orbit application."""
from pathlib import Path
from fastapi.staticfiles import StaticFiles
from fastapi.responses import Response
from .router import router
from .native_driver import InfrastructureNativeDriver
from ..drivers import factory
factory.LibvirtNativeDriver = InfrastructureNativeDriver
factory.get_driver.cache_clear()


def attach_routes(app):
    original = list(app.router.routes)
    app.include_router(router)
    assets = Path(__file__).resolve().parents[3] / "frontend" / "src" / "infrastructure"
    app.mount("/infrastructure-assets", StaticFiles(directory=str(assets)), name="infrastructure-assets")
    # Include-router containers in newer FastAPI releases do not expose .path.
    added = [route for route in app.router.routes if route not in original]
    app.router.routes[:] = added + original
    return app


def install(app):
    attach_routes(app)

    @app.middleware("http")
    async def inject_workspace(request, call_next):
        if request.method == "POST" and request.url.path == "/api/v1/vms/provision":
            payload = await request.json()
            if not payload.get("ci_password") and not str(payload.get("ci_ssh_key", "")).strip():
                from fastapi.responses import JSONResponse
                return JSONResponse(status_code=422, content={"detail": "Fournissez un mot de passe ou une clé publique SSH."})
        response = await call_next(request)
        if response.status_code != 200 or request.url.path.startswith(("/api/", "/ws/", "/assets/", "/infrastructure-assets/")):
            return response
        if "text/html" not in response.headers.get("content-type", ""):
            return response
        body = b"".join([chunk async for chunk in response.body_iterator])
        if b'id="root"' in body and b"/infrastructure-assets/workspace.js" not in body:
            assets = b'<script type="module" src="/infrastructure-assets/workspace.js"></script><link rel="stylesheet" href="/infrastructure-assets/workspace.css">'
            body = body.replace(b"</head>", assets + b"</head>", 1)
        headers = dict(response.headers)
        for name in ("content-length", "etag"):
            headers.pop(name, None)
        return Response(body, status_code=response.status_code, headers=headers)

    return app


from ..main import app as main_app
app = install(main_app)
