from sqlalchemy import Column, Integer, String, Boolean, Float, ForeignKey

from database import Base


class LegalBasis(Base):
    __tablename__ = "legal_bases"

    legal_basis_id = Column(Integer, primary_key=True, autoincrement=True)
    case_id = Column(Integer, ForeignKey("case_records.case_id"), nullable=False)
    original_legal_text = Column(String(2000))
    original_law_name = Column(String(200))
    original_article_number = Column(String(50))
    original_item_number = Column(String(50))
    decision_year = Column(Integer)
    law_version = Column(String(50))
    normalized_law_category = Column(String(200))
    current_equivalent_article = Column(String(50))
    current_equivalent_item = Column(String(50))
    is_within_153_system = Column(Boolean)
    outside_153_basis_type = Column(String(200))
    legal_basis_type = Column(String(50), default="unknown")
    review_status = Column(String(50), default="pending")
    confidence_score = Column(Float, nullable=True)
