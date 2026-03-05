from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routers import balance, cdr, health

app = FastAPI(title="HowdyBox", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(balance.router)
app.include_router(cdr.router)
