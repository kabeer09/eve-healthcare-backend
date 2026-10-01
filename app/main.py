from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app import models

from app.api.auth import router as auth_router
from app.api.centres import router as centres_router
from app.api.tests import router as tests_router
from app.api.bookings import router as bookings_router
from app.api.payments import router as payments_router
#from app.api.assistant import router as assistant_router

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
#app.include_router(assistant_router)





@app.get("/")
def root():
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