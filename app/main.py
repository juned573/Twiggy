from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from sqlalchemy.exc import DBAPIError

from app.auth import router as auth_router
from app.connect import router as connect_router
from app.chat import router as chat_router
from app.db import explain
from app.group import router as group_router
from app.mcp_server import mcp, mcp_app
from app.rules import TwiggyError
from app.shop import router as shop_router
from app.today import router as today_router

WEB = Path(__file__).parent.parent / "web"

# The MCP server has to start and stop together with the website
app = FastAPI(title="Twiggy", lifespan=lambda app: mcp.session_manager.run())
app.add_middleware(GZipMiddleware, minimum_size=2000)
app.include_router(auth_router)
app.include_router(connect_router)
app.include_router(shop_router)
app.include_router(chat_router)
app.include_router(group_router)
app.include_router(today_router)
app.mount("/static", StaticFiles(directory=WEB))


@app.get("/", include_in_schema=False)
def home() -> FileResponse:
    # Nobody may show Twiggy inside their own page and trick users into clicking "Allow"
    return FileResponse(WEB / "index.html", headers={"X-Frame-Options": "DENY"})


@app.exception_handler(TwiggyError)
def explain_error(request: Request, error: TwiggyError) -> JSONResponse:
    return JSONResponse({"detail": error.message}, status_code=error.status)


@app.exception_handler(DBAPIError)
def explain_database_error(request: Request, error: DBAPIError) -> JSONResponse:
    message, status = explain(error)
    return JSONResponse({"detail": message}, status_code=status)


# Keep this last: it receives every address not matched above, including /mcp
app.mount("/", mcp_app)
