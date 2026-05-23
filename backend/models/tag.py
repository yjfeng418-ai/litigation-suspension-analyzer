from sqlalchemy import Column, Integer, String, Float, ForeignKey

from database import Base


class Tag(Base):
    __tablename__ = "tags"

    tag_id = Column(Integer, primary_key=True, autoincrement=True)
    case_id = Column(Integer, ForeignKey("case_records.case_id"), nullable=False)
    tag_name = Column(String(200), nullable=False)
    tag_type = Column(String(100))
    confidence_score = Column(Float, default=1.0)
