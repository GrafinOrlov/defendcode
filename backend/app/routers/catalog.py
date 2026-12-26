from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.database import get_db
from app.schemas.auth import UserResponse

from app.models import (
    DataSource,
    ImportRun,
    CweWeakness,
    CweRelation,
    CveRecord,
    CveWeakness,
    LearningTopic,
)


router = APIRouter(
    prefix="/catalog",
    tags=["Open Data"],
)

DB = Annotated[
    Session,
    Depends(get_db),
]

CurrentUser = Annotated[
    UserResponse,
    Depends(get_current_user),
]


@router.get("/summary")
def catalog_summary(
    db: DB,
    user: CurrentUser,
):
    counts = {
        "weaknesses": db.scalar(
            select(func.count())
            .select_from(CweWeakness)
        ),

        "relations": db.scalar(
            select(func.count())
            .select_from(CweRelation)
        ),

        "vulnerabilities": db.scalar(
            select(func.count())
            .select_from(CveRecord)
        ),

        "cve_cwe_links": db.scalar(
            select(func.count())
            .select_from(CveWeakness)
        ),

        "with_cvss31": db.scalar(
            select(func.count(CveRecord.cvss31))
        ),
    }

    sources = []

    for source in db.scalars(
        select(DataSource)
        .order_by(DataSource.code)
    ):
        latest = db.scalar(
            select(ImportRun)
            .where(
                ImportRun.source_code == source.code
            )
            .order_by(ImportRun.id.desc())
            .limit(1)
        )

        sources.append(
            {
                "code": source.code,
                "publisher": source.publisher,
                "url": source.url,
                "license_url": source.license_url,

                "version": (
                    latest.version if latest else None
                ),

                "source_date": (
                    latest.source_date if latest else None
                ),

                "loaded_at": (
                    latest.loaded_at if latest else None
                ),

                "sha256": (
                    latest.sha256 if latest else None
                ),

                "counts": (
                    latest.counts if latest else {}
                ),
            }
        )

    topics = db.execute(
        select(
            LearningTopic.title,
            LearningTopic.cwe_id,
            func.count(
                CveWeakness.cve_id
            ).label("count"),
        )
        .outerjoin(
            CveWeakness,
            CveWeakness.cwe_id == LearningTopic.cwe_id,
        )
        .group_by(
            LearningTopic.id,
            LearningTopic.title,
            LearningTopic.cwe_id,
            LearningTopic.position,
        )
        .order_by(LearningTopic.position)
    )

    return {
        "counts": counts,

        "sources": sources,

        "by_topic": [
            {
                "title": title,
                "cwe_id": cwe_id,
                "cve_count": count,
            }
            for title, cwe_id, count in topics
        ],
    }

@router.get("/statistics")
def catalog_statistics(
    db: DB,
    user: CurrentUser,
    year: int | None = None,
):
    filters = [] if year is None else [
        CveRecord.feed_year == year
    ]

    total, scored, mean = db.execute(
        select(
            func.count(CveRecord.id),
            func.count(CveRecord.cvss31),
            func.avg(CveRecord.cvss31),
        ).where(*filters)
    ).one()

    # Ten equal intervals: [0,1), ..., [9,10].
    bucket = func.least(
        9,
        func.floor(CveRecord.cvss31),
    )

    rows = db.execute(
        select(
            bucket,
            func.count(CveRecord.id),
        )
        .where(
            CveRecord.cvss31.is_not(None),
            *filters,
        )
        .group_by(bucket)
    )

    frequencies = {
        int(index): count
        for index, count in rows
    }

    topic_counts = (
        select(
            CveWeakness.cwe_id,
            func.count().label("cve_count"),
        )
        .join(
            CveRecord,
            CveRecord.id == CveWeakness.cve_id,
        )
        .where(
            CveWeakness.cwe_id.in_(
                select(LearningTopic.cwe_id)
            ),
            *filters,
        )
        .group_by(CveWeakness.cwe_id)
        .subquery()
    )

    topics = db.execute(
        select(
            LearningTopic.slug,
            LearningTopic.title,
            LearningTopic.cwe_id,
            func.coalesce(
                topic_counts.c.cve_count,
                0,
            ),
        )
        .outerjoin(
            topic_counts,
            topic_counts.c.cwe_id
            == LearningTopic.cwe_id,
        )
        .order_by(LearningTopic.position)
    )

    return {
        "year": year,
        "total": total,
        "with_cvss31": scored,
        "without_cvss31": total - scored,
        "average_cvss31": (
            round(float(mean), 2)
            if mean is not None
            else None
        ),
        "histogram": [
            {
                "start": i,
                "end": i + 1,
                "count": frequencies.get(i, 0),
            }
            for i in range(10)
        ],
        "by_topic": [
            {
                "slug": slug,
                "title": title,
                "cwe_id": cwe_id,
                "cve_count": count,
            }
            for slug, title, cwe_id, count in topics
        ],
    }
