from sqlalchemy import Column, Integer, String, DateTime, Text
from sqlalchemy.sql import func

from database import Base


class ExportRecord(Base):
    __tablename__ = "export_records"

    export_id = Column(Integer, primary_key=True, autoincrement=True)
    export_type = Column(String(50))
    exported_at = Column(DateTime, server_default=func.now())
    selected_batches = Column(Text)
    selected_fields = Column(Text)
    file_path = Column(String(1000))
