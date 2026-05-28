from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from database import engine, Base
from routers import health, batches, statistics, export

Base.metadata.create_all(bind=engine)

# Idempotent migration: add deleted_at column if missing
with engine.connect() as conn:
    cols = [row[1] for row in conn.exec_driver_sql("PRAGMA table_info('batches')")]
    if "deleted_at" not in cols:
        conn.exec_driver_sql("ALTER TABLE batches ADD COLUMN deleted_at DATETIME")
        conn.commit()
with engine.connect() as conn:
    lb_cols = [row[1] for row in conn.exec_driver_sql("PRAGMA table_info('legal_bases')")]
    if "legal_basis_type" not in lb_cols:
        conn.exec_driver_sql("ALTER TABLE legal_bases ADD COLUMN legal_basis_type VARCHAR(50) DEFAULT 'unknown'")
        conn.commit()
with engine.connect() as conn:
    lb_cols2 = [row[1] for row in conn.exec_driver_sql("PRAGMA table_info('legal_bases')")]
    for col_name, col_type in [("review_status", "VARCHAR(50) DEFAULT 'pending'"), ("confidence_score", "FLOAT")]:
        if col_name not in lb_cols2:
            conn.exec_driver_sql(f"ALTER TABLE legal_bases ADD COLUMN {col_name} {col_type}")
    conn.commit()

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
