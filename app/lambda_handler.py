"""Optional AWS Lambda entrypoint (Mangum wraps the FastAPI app)."""

from mangum import Mangum

from app.main import app

handler = Mangum(app, lifespan="off")
