
import logging

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.database import engine
from app.routers.auth import router as auth_router


logger = logging.getLogger(__name__)

app = FastAPI(
    title="DefendCode API",
    description="API платформы обучения безопасной веб-разработке",
    version="0.1.0",
)
app.include_router(auth_router, prefix="/api/v1")

@app.get("/", tags=["System"])
def root():
    return {
        "application": "DefendCode",
        "version": "0.1.0",
    }


@app.get("/api/v1/health", tags=["System"])
def health_check():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))

    except SQLAlchemyError:
        logger.exception("Database connection failed")

        return JSONResponse(
            status_code=503,
            content={
                "status": "unavailable",
                "database": "disconnected",
            },
        )

    return {
        "status": "ok",
        "database": "connected",
    }
