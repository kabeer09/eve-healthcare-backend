from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies.auth import get_current_user
from app.models.diagnostic_test import DiagnosticTest
from app.schemas.test import TestCreate, TestResponse

router = APIRouter(
    prefix="/tests",
    tags=["Diagnostic Tests"],
)


@router.post(
    "/",
    response_model=TestResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_test(
    data: TestCreate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    test = DiagnosticTest(
        name=data.name,
        description=data.description,
    )

    db.add(test)
    db.commit()
    db.refresh(test)

    return test


@router.get(
    "/",
    response_model=list[TestResponse],
)
def list_tests(
    db: Session = Depends(get_db),
):
    tests = db.scalars(
        select(DiagnosticTest).order_by(DiagnosticTest.id)
    ).all()

    return tests


@router.get(
    "/{test_id}",
    response_model=TestResponse,
)
def get_test(
    test_id: int,
    db: Session = Depends(get_db),
):
    test = db.get(DiagnosticTest, test_id)

    if test is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Diagnostic test not found",
        )

    return test