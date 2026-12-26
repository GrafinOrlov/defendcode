from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.database import get_db
from app.schemas.auth import UserResponse
from app.models import CweWeakness, CweRelation, LearningTopic
from app.services.cwe_graph import build_adjacency, shortest_path


router = APIRouter(
    prefix="/graph",
    tags=["CWE Graph"],
)

DB = Annotated[Session, Depends(get_db)]
CurrentUser = Annotated[UserResponse, Depends(get_current_user)]


@router.get("/nodes")
def graph_nodes(db: DB, user: CurrentUser):
    topic_map = {}

    for topic in db.scalars(
        select(LearningTopic).order_by(LearningTopic.position)
    ):
        topic_map.setdefault(topic.cwe_id, []).append({
            "slug": topic.slug,
            "title": topic.title,
        })

    weaknesses = db.scalars(
        select(CweWeakness).order_by(CweWeakness.id)
    )

    return [
        {
            "id": item.id,
            "name": item.name,
            "abstraction": item.abstraction,
            "status": item.status,
            "topics": topic_map.get(item.id, []),
        }
        for item in weaknesses
    ]


@router.get("/neighborhood")
def graph_neighborhood(
    db: DB,
    user: CurrentUser,
    center: Annotated[int, Query(gt=0)] = 89,
    target: Annotated[int | None, Query(gt=0)] = None,
):
    if db.get(CweWeakness, center) is None:
        raise HTTPException(
            status_code=404,
            detail="Начальная вершина CWE не найдена",
        )

    if target is not None:
        if db.get(CweWeakness, target) is None:
            raise HTTPException(
                status_code=404,
                detail="Конечная вершина CWE не найдена",
            )

    rows = db.execute(
        select(
            CweRelation.source_id,
            CweRelation.target_id,
            CweRelation.nature,
            CweRelation.view_id,
        ).order_by(
            CweRelation.source_id,
            CweRelation.target_id,
            CweRelation.nature,
            CweRelation.view_id,
        )
    ).all()

    adjacency = build_adjacency(
        (source, destination)
        for source, destination, _, _ in rows
    )

    path = (
        shortest_path(adjacency, center, target)
        if target is not None
        else None
    )

    next_hop = path[1] if path and len(path) > 1 else None

    neighbors = sorted(
        adjacency.get(center, set()),
        key=lambda node: (node != next_hop, node),
    )

    visible = [center, *neighbors[:16]]
    visible_ids = set(visible)

    edges = [
        {
            "source_id": source,
            "target_id": destination,
            "nature": nature,
            "view_id": view_id,
        }
        for source, destination, nature, view_id in rows
        if source in visible_ids and destination in visible_ids
    ]

    return {
        "center": center,
        "target": target,
        "nodes": visible,
        "edges": edges,
        "neighbors_total": len(neighbors),
        "path": path,
        "distance": len(path) - 1 if path else None,
    }
