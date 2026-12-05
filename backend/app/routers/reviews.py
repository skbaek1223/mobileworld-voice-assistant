"""리뷰 API(계약 10절). 소유: backend-engineer (T021, T037 — D32 별점 요청·0점·어르신·아동 평가)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict

from ..core import deps
from ..core.db import tx
from ..core.deps import Actor
from ..services import reviews

router = APIRouter(prefix="/api", tags=["reviews"])


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rating: int
    body: str | None = None


class ReviewPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rating: int | None = None
    body: str | None = None


@router.get("/restaurants/{restaurant_id}/reviews")
def list_reviews(restaurant_id: int, limit: int | None = None, before: int | None = None, conn=Depends(deps.get_db),
                 actor: Actor | None = Depends(deps.optional_actor)):
    return reviews.list_for_restaurant(conn, actor, restaurant_id, limit=limit, before=before)


@router.post("/orders/{order_id}/review", status_code=201)
def create_review(order_id: str, body: ReviewIn, conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    with tx(conn):
        return reviews.create(conn, actor, order_id, body.rating, body.body)


@router.get("/reviews/pending")
def pending_reviews(conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    return reviews.pending(conn, actor)


@router.patch("/reviews/{review_id}")
def update_review(review_id: int, body: ReviewPatch, conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    patch = body.model_dump(exclude_unset=True)
    if patch.get("rating", 0) is None:
        patch.pop("rating")
    with tx(conn):
        return reviews.update(conn, actor, review_id, patch)


@router.delete("/reviews/{review_id}")
def delete_review(review_id: int, conn=Depends(deps.get_db), actor: Actor = Depends(deps.current_actor)):
    with tx(conn):
        return reviews.delete(conn, actor, review_id)
