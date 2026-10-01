
from decimal import Decimal

from sqlalchemy import (
    ForeignKey,
    Numeric,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class CentreTest(Base):
    __tablename__ = "centre_tests"

    __table_args__ = (
        UniqueConstraint(
            "centre_id",
            "test_id",
            name="uq_centre_test",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, index=True)

    centre_id: Mapped[int] = mapped_column(
        ForeignKey("diagnostic_centres.id", ondelete="CASCADE"),
        nullable=False,
    )

    test_id: Mapped[int] = mapped_column(
        ForeignKey("diagnostic_tests.id", ondelete="CASCADE"),
        nullable=False,
    )

    price: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False
    )

    centre: Mapped["DiagnosticCentre"] = relationship( # type: ignore
        back_populates="centre_tests"
    )

    test: Mapped["DiagnosticTest"] = relationship( # type: ignore
        back_populates="centre_tests"
    )

    bookings: Mapped[list["Booking"]] = relationship( # type: ignore
        back_populates="centre_test"
    )