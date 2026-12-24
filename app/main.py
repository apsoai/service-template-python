"""
FastAPI Application Entry Point
"""

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.database import Base, engine
from app.observability import setup_tracing, shutdown_tracing


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan events"""
    if os.getenv("DATABASE_SYNC", "false").lower() == "true":
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    yield
    # Flush/shut down any exported spans before the engine is disposed.
    shutdown_tracing()
    await engine.dispose()


app = FastAPI(
    title="APSO API",
    description="FastAPI service with auto-generated CRUD endpoints",
    version="1.0.0",
    docs_url="/_docs",
    redoc_url="/_redoc",
    lifespan=lifespan,
)

# Wire OpenTelemetry here, not in lifespan: FastAPIInstrumentor only takes effect
# if it runs before Starlette builds the middleware stack. No-op unless enabled.
setup_tracing(app, engine)

# CORS configuration
cors_origins = os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "ok"}


@app.get("/api")
async def api_root():
    """API root endpoint"""
    return {"message": "APSO API", "version": "1.0.0"}


# Routes generated from .apsorc (`apso generate` writes app/autogen).
# Include your own routers before this one to override a generated route.
from app.autogen import autogen_router  # noqa: E402
from app.autogen.request_logging import install_request_logging  # noqa: E402

install_request_logging(app)
app.include_router(autogen_router)


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", 3000))
    uvicorn.run("app.main:app", host="0.0.0.0", port=port, reload=True)
