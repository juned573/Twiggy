from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.auth import router as auth_router
from app.mcp_server import mcp, mcp_app
from app.rules import TwiggyError
from app.shop import router as shop_router

# The MCP server has to start and stop together with the website
app = FastAPI(title="Twiggy", lifespan=lambda app: mcp.session_manager.run())
app.include_router(auth_router)
app.include_router(shop_router)


@app.exception_handler(TwiggyError)
def explain_error(request: Request, error: TwiggyError) -> JSONResponse:
    return JSONResponse({"detail": error.message}, status_code=error.status)


# Keep this last: it receives every address not matched above, including /mcp
app.mount("/", mcp_app)