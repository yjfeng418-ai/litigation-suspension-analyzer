from sqlalchemy import Column, Integer, String, DateTime, Text, ForeignKey
from sqlalchemy.sql import func

from database import Base


class Document(Base):
    __tablename__ = "documents"

    document_id = Column(Integer, primary_key=True, autoincrement=True)
    batch_id = Column(Integer, ForeignKey("batches.batch_id"), nullable=False)
    file_name = Column(String(500), nullable=False)
    file_type = Column(String(20))
    file_size = Column(Integer)
    file_hash = Column(String(64))
    source_platform = Column(String(100))
    original_file_path = Column(String(1000))
    original_text = Column(Text)
    processed_text = Column(Text)
    import_status = Column(String(50), default="pending")
    error_message = Column(Text)
    created_at = Column(DateTime, server_default=func.now())
