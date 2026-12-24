from fastapi import FastAPI

from app.auth import router as auth_router

app = FastAPI(title="Twiggy")
app.include_router(auth_router)