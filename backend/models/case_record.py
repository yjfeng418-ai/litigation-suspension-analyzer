from sqlalchemy import Column, Integer, String, Date, Boolean, ForeignKey

from database import Base


class CaseRecord(Base):
    __tablename__ = "case_records"

    case_id = Column(Integer, primary_key=True, autoincrement=True)
    document_id = Column(Integer, ForeignKey("documents.document_id"), nullable=False)
    case_number = Column(String(200))
    court_name = Column(String(500))
    court_region = Column(String(100))
    court_level = Column(String(50))
    decision_date = Column(Date)
    decision_year = Column(Integer)
    document_title = Column(String(500))
    document_type = Column(String(100))
    cause_of_action = Column(String(500))
    procedure_stage = Column(String(100))
    plaintiff_or_applicant = Column(String(1000))
    defendant_or_respondent = Column(String(1000))
    decision_result = Column(String(100))
    is_suspension_related = Column(Boolean, default=True)
    application_subject = Column(String(50))
    correction_status = Column(String(50), default="未校对")
