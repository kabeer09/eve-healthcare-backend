from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from app import models  # noqa: F401 - register tables
from app.assistant import models as assistant_models  # noqa: F401 - register tables
from app.refunds import models as refund_models  # noqa: F401 - register tables

from app.api.auth import router as auth_router
from app.api.centres import router as centres_router
from app.api.tests import router as tests_router
from app.api.bookings import router as bookings_router
from app.api.payments import router as payments_router
from app.api.refunds import router as refunds_router
from app.api.assistant import router as assistant_router

app = FastAPI(
    title="EVE Healthcare Backend",
    description="Diagnostic test booking and simulated payment API",
    version="1.0.0",
)



app.include_router(auth_router)
app.include_router(centres_router)
app.include_router(tests_router)
app.include_router(bookings_router)
app.include_router(payments_router)
app.include_router(refunds_router)
app.include_router(assistant_router)

DASHBOARD_DIR = Path(__file__).parent / "static" / "dashboard"
if DASHBOARD_DIR.is_dir():
    app.mount("/dashboard", StaticFiles(directory=DASHBOARD_DIR, html=True), name="dashboard")



@app.get("/", include_in_schema=False)
def root():
    if DASHBOARD_DIR.is_dir():
        return RedirectResponse(url="/dashboard/")
    return {
        "message": "EVE Healthcare Backend API",
        "status": "running",
        "docs": "/docs",
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
    }