"""SQLAlchemy models for contracts and their extracted clauses."""

from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text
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
