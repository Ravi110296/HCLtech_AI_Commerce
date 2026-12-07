
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.database import Base


class HealthDeclaration(Base):
    __tablename__ = "health_declarations"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    proposal_member_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("proposal_members.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    has_pre_existing_condition: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )

    condition_details: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    has_hypertension: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )

    has_diabetes: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )

    other_declarations: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    declaration_status: Mapped[str] = mapped_column(
        String(30),
        default="PENDING",
        nullable=False,
    )

    declared_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
