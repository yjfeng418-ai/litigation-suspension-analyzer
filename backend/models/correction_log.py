from sqlalchemy import Column, Integer, String, DateTime, Text, ForeignKey
from sqlalchemy.sql import func

from database import Base


class CorrectionLog(Base):
    __tablename__ = "correction_logs"

    correction_id = Column(Integer, primary_key=True, autoincrement=True)
    case_id = Column(Integer, ForeignKey("case_records.case_id"), nullable=False)
    field_name = Column(String(200), nullable=False)
    old_value = Column(Text)
    new_value = Column(Text)
    corrected_at = Column(DateTime, server_default=func.now())
    correction_note = Column(Text)
