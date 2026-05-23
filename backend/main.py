from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from database import engine, Base
from routers import health, batches, statistics, export

Base.metadata.create_all(bind=engine)

app = FastAPI(title="诉讼中止裁定书分析工具 API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(batches.router)
app.include_router(statistics.router)
app.include_router(export.router)
