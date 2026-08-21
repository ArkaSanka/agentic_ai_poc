import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlmodel import SQLModel

from app.db import engine
from app.routers import accounts, auth, transfers, users

FRONTEND_ORIGINS = os.environ.get("FRONTEND_ORIGINS", "http://localhost:3000").split(",")


@asynccontextmanager
async def lifespan(app: FastAPI):
    SQLModel.metadata.create_all(engine)
    yield


app = FastAPI(title="SimpleBank AI — Core Banking Engine", lifespan=lifespan)

if os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
    from observability.otel_setup import (
        instrument_fastapi,
        instrument_redis,
        instrument_sqlalchemy,
        setup_tracing,
    )

    setup_tracing("backend")
    instrument_fastapi(app)
    instrument_sqlalchemy(engine)
    instrument_redis()

app.add_middleware(
    CORSMiddleware,
    allow_origins=FRONTEND_ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

app.include_router(users.router)
app.include_router(auth.router)
app.include_router(accounts.router)
app.include_router(transfers.router)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}
