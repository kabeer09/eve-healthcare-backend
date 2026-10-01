from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies.auth import get_current_user
from app.models.centre_test import CentreTest
from app.models.diagnostic_centre import DiagnosticCentre
from app.models.diagnostic_test import DiagnosticTest
from app.schemas.centre import (
    CentreCreate,
    CentreResponse,
    CentreTestCreate,
    CentreTestResponse,
)

router = APIRouter(
    prefix="/centres",
    tags=["Diagnostic Centres"],
)


@router.post(
    "/",
    response_model=CentreResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_centre(
    data: CentreCreate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    centre = DiagnosticCentre(
        name=data.name,
        location=data.location,
    )

    db.add(centre)
    db.commit()
    db.refresh(centre)

    return centre


@router.get(
    "/",
    response_model=list[CentreResponse],
)
def list_centres(
    db: Session = Depends(get_db),
):
    centres = db.scalars(
        select(DiagnosticCentre).order_by(DiagnosticCentre.id)
    ).all()

    return centres


@router.get(
    "/{centre_id}",
    response_model=CentreResponse,
)
def get_centre(
    centre_id: int,
    db: Session = Depends(get_db),
):
    centre = db.get(DiagnosticCentre, centre_id)

    if centre is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Diagnostic centre not found",
        )

    return centre


@router.post(
    "/{centre_id}/tests",
    response_model=CentreTestResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_test_to_centre(
    centre_id: int,
    data: CentreTestCreate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    centre = db.get(DiagnosticCentre, centre_id)

    if centre is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Diagnostic centre not found",
        )

    test = db.get(DiagnosticTest, data.test_id)

    if test is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Diagnostic test not found",
        )

    existing = db.scalar(
        select(CentreTest).where(
            CentreTest.centre_id == centre_id,
            CentreTest.test_id == data.test_id,
        )
    )

    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Test is already available at this centre",
        )

    centre_test = CentreTest(
        centre_id=centre_id,
        test_id=data.test_id,
        price=data.price,
    )

    db.add(centre_test)
    db.commit()
    db.refresh(centre_test)

    return centre_test