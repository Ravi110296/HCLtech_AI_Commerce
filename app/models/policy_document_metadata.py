
import uuid
from datetime import date, datetime

from sqlalchemy import (
    Date,
    DateTime,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class PolicyDocumentMetadata(Base):
    __tablename__ = "policy_documents_metadata"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    title: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    document_type: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    product_line: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    plan_name: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    version: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    effective_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )

    superseded_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
    )

    audience: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    source_file_path: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
