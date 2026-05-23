from sqlalchemy import Column, Integer, String, Float, ForeignKey

from database import Base


class SuspensionReason(Base):
    __tablename__ = "suspension_reasons"

    reason_id = Column(Integer, primary_key=True, autoincrement=True)
    case_id = Column(Integer, ForeignKey("case_records.case_id"), nullable=False)
    primary_reason = Column(String(500))
    primary_reason_code = Column(String(50))
    secondary_reason = Column(String(500))
    related_case_type = Column(String(100))
    confidence_score = Column(Float)
    extraction_method = Column(String(50))
