
from fastapi import FastAPI

from backend.database import Base, engine
from backend.auth import router as auth_router
from backend.commerce import router as commerce_router
from backend.orders import router as orders_router

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Twiggy Genie API",
    description="AI-powered food ordering platform",
    version="1.0.0"
)

app.include_router(auth_router)
app.include_router(commerce_router)
app.include_router(orders_router)


@app.get("/")
def home():
    return {
        "message": "Welcome to Twiggy Genie API",
        "status": "running"
    }


@app.get("/health")
def health():
    return {"status": "healthy"}
