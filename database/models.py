"""SQLAlchemy models for contracts and their extracted clauses."""

from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


class Contract(Base):
    """A contract document stored in the database."""

    __tablename__ = "contracts"
    __table_args__ = (
        CheckConstraint(
            "document_type IN ('pdf', 'docx')",
            name="ck_contract_document_type",
        ),
        CheckConstraint(
            "source_type IS NULL OR source_type IN "
            "('digital_pdf', 'scanned_pdf', 'docx')",
            name="ck_contract_source_type",
        ),
    )

    # An integer primary key is assigned automatically for each contract.
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_name: Mapped[str] = mapped_column(String, nullable=False)
    document_type: Mapped[str] = mapped_column(String, nullable=False)
    source_type: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    # Stores introductory document text before the numbered clauses.
    preamble: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # One contract can have many clauses, ordered by their document position.
    clauses: Mapped[List["Clause"]] = relationship(
        back_populates="contract",
        cascade="all, delete-orphan",
        order_by="Clause.document_order",
    )

    # A contract can also have risk findings linked to it.
    risk_findings: Mapped[List["RiskFinding"]] = relationship(
        back_populates="contract",
        cascade="all, delete-orphan",
    )


class Clause(Base):
    """A clause extracted from a contract document."""

    __tablename__ = "clauses"

    # An integer primary key is assigned automatically for each clause.
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    contract_id: Mapped[int] = mapped_column(
        ForeignKey("contracts.id"),
        nullable=False,
    )
    clause_index: Mapped[int] = mapped_column(Integer, nullable=False)
    section_number: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    heading: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    page_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    document_order: Mapped[int] = mapped_column(Integer, nullable=False)

    # Each clause points back to the contract it belongs to.
    contract: Mapped["Contract"] = relationship(back_populates="clauses")

    # A clause can have multiple risk findings, but findings can omit a clause.
    risk_findings: Mapped[List["RiskFinding"]] = relationship(
        back_populates="clause",
    )


class RiskFinding(Base):
    """A risk identified in a contract or one of its clauses."""

    __tablename__ = "risk_findings"
    __table_args__ = (
        CheckConstraint(
            "severity IN ('Low', 'Medium', 'High', 'Critical')",
            name="ck_risk_finding_severity",
        ),
        CheckConstraint(
            "status IN ('Open', 'Accepted', 'Resolved')",
            name="ck_risk_finding_status",
        ),
        CheckConstraint(
            "confidence IS NULL OR confidence BETWEEN 0.0 AND 1.0",
            name="ck_risk_finding_confidence",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    contract_id: Mapped[int] = mapped_column(
        ForeignKey("contracts.id"),
        nullable=False,
    )
    clause_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("clauses.id"),
        nullable=True,
    )
    risk_category: Mapped[str] = mapped_column(String, nullable=False)
    severity: Mapped[str] = mapped_column(String, nullable=False)
    risk_title: Mapped[str] = mapped_column(String, nullable=False)
    risk_description: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    suggested_action: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(
        String,
        nullable=False,
        default="Open",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # Each finding is attached to its contract and may optionally reference a clause.
    contract: Mapped["Contract"] = relationship(back_populates="risk_findings")
    clause: Mapped[Optional["Clause"]] = relationship(
        back_populates="risk_findings",
    )
    history_records: Mapped[List["RiskFindingHistory"]] = relationship(
        back_populates="risk_finding",
        cascade="save-update, merge",
        order_by="RiskFindingHistory.changed_at, RiskFindingHistory.id",
    )


class RiskFindingHistory(Base):
    """An append-only record of a user change to a risk finding."""

    __tablename__ = "risk_finding_history"
    __table_args__ = (
        CheckConstraint(
            "previous_status IN ('Open', 'Accepted', 'Resolved')",
            name="ck_risk_finding_history_previous_status",
        ),
        CheckConstraint(
            "new_status IN ('Open', 'Accepted', 'Resolved')",
            name="ck_risk_finding_history_new_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    risk_id: Mapped[int] = mapped_column(
        ForeignKey("risk_findings.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    previous_status: Mapped[str] = mapped_column(String, nullable=False)
    new_status: Mapped[str] = mapped_column(String, nullable=False)
    previous_suggested_action: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    new_suggested_action: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    actor_id: Mapped[str] = mapped_column(String, nullable=False)
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    risk_finding: Mapped["RiskFinding"] = relationship(
        back_populates="history_records",
    )
