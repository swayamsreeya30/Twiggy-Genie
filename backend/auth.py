
import json
import secrets

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import User

router = APIRouter(prefix="/api", tags=["Authentication"])


class EvalProfile(BaseModel):
    diet: str
    allergens: list[str] = Field(default_factory=list)
    city: str
    budget: float = 500


@router.post("/eval/token")
def create_eval_token(
    profile: EvalProfile,
    db: Session = Depends(get_db)
):
    allowed_diets = {
        "veg", "jain", "eggetarian", "nonveg"
    }

    if profile.diet not in allowed_diets:
        raise HTTPException(
            status_code=400,
            detail="Invalid diet preference"
        )

    if profile.budget <= 0:
        raise HTTPException(
            status_code=400,
            detail="Budget must be greater than zero"
        )

    if not profile.city.strip():
        raise HTTPException(
            status_code=400,
            detail="City is required"
        )

    token = secrets.token_urlsafe(32)

    user = User(
        token=token,
        diet=profile.diet,
        allergens=json.dumps(profile.allergens),
        city=profile.city.strip(),
        budget=profile.budget
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    return {"token": token}
