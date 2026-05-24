from sqlalchemy import Column, Integer, String, DateTime, Text
from sqlalchemy.sql import func

from database import Base


class Batch(Base):
    __tablename__ = "batches"

    batch_id = Column(Integer, primary_key=True, autoincrement=True)
    batch_name = Column(String(255), nullable=False)
    source_platform = Column(String(100))
    search_keywords = Column(String(500))
    imported_at = Column(DateTime, server_default=func.now())
    total_files = Column(Integer, default=0)
    success_count = Column(Integer, default=0)
    failed_count = Column(Integer, default=0)
    duplicate_count = Column(Integer, default=0)
    excluded_count = Column(Integer, default=0)
    notes = Column(Text)
    deleted_at = Column(DateTime, nullable=True)
