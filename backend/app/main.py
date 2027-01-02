
import logging

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from fastapi import Request
from fastapi.exceptions import RequestValidationError
from app.routers.admin import router as admin_router
from app.routers.audit import router as audit_router
from app.routers.learning import router as learning_router
from app.services.learning import LearningError
from app.routers.catalog import router as catalog_router
from app.routers.graph import router as graph_router
from app.routers.practice import router as practice_router
from app.routers.progress import router as progress_router
from app.routers.groups import router as groups_router

from app.database import engine
from app.routers.auth import router as auth_router
from app.routers.recommendations import router as recommendations_router


logger = logging.getLogger(__name__)

app = FastAPI(
    title="DefendCode API",
    description="API платформы обучения безопасной веб-разработке",
    version="0.1.0",
)
app.include_router(auth_router, prefix="/api/v1")
app.include_router(admin_router, prefix="/api/v1")
app.include_router(audit_router, prefix="/api/v1")
app.include_router(learning_router,prefix="/api/v1")
app.include_router(catalog_router, prefix="/api/v1")
app.include_router(graph_router, prefix="/api/v1")
app.include_router(recommendations_router,prefix="/api/v1")
app.include_router(practice_router, prefix="/api/v1")
app.include_router(progress_router,prefix="/api/v1")
app.include_router(groups_router,prefix="/api/v1")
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


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
):
    errors = [
        {
            "loc": error["loc"],
            "msg": error["msg"],
            "type": error["type"],
        }
        for error in exc.errors()
    ]

    return JSONResponse(
        status_code=422,
        content={"detail": errors},
    )

@app.exception_handler(LearningError)
async def learning_exception_handler(
    request: Request,
    exc: LearningError,
):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "detail": exc.detail,
        },
    )

from app.routers.group_results import router as group_results_router
app.include_router(group_results_router, prefix="/api/v1")


from app.routers.assignments import router as assignments_router
app.include_router(assignments_router, prefix="/api/v1")


from app.routers.group_analytics import router as group_analytics_router
app.include_router(group_analytics_router, prefix="/api/v1")


from app.routers.moodle import router as moodle_router
app.include_router(moodle_router, prefix="/api/v1")


from app.routers.moodle_links import router as moodle_links_router
app.include_router(moodle_links_router, prefix="/api/v1")


from app.routers.moodle_students import router as moodle_students_router
app.include_router(moodle_students_router, prefix="/api/v1")
