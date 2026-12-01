from typing import Any, Callable
from fastapi import Query, Request, Response
from sqlalchemy import func, literal_column, select
from sqlalchemy.orm import Session

from app.services.audit import to_json_safe


class PaginationParams:
    def __init__(
        self,
        limit: int = Query(50, ge=1, le=200, description="Page size (1-200)"),
        offset: int = Query(0, ge=0, description="Zero-based item offset"),
    ) -> None:
        self.limit = limit
        self.offset = offset


class BundleLimitParams:
    def __init__(
        self,
        limit: int = Query(100, ge=1, le=200, description="Max rows per bundle section (1-200)"),
        offset: int = Query(0, ge=0, description="Zero-based section offset"),
    ) -> None:
        self.limit = limit
        self.offset = offset


def is_v1_request(request: Request) -> bool:
    return request.url.path.startswith("/api/v1/") or request.url.path == "/api/v1"


def count_stmt_rows(db: Session, stmt) -> int:
    count_subq = stmt.order_by(None).with_only_columns(literal_column("1"), maintain_column_froms=True).subquery()
    return int(db.execute(select(func.count()).select_from(count_subq)).scalar_one())


def build_paginated_payload(
    request: Request,
    response: Response,
    items: list[Any],
    total: int,
    limit: int,
    offset: int,
) -> dict[str, Any] | list[Any]:
    response.headers["X-Total-Count"] = str(total)
    response.headers["X-Limit"] = str(limit)
    response.headers["X-Offset"] = str(offset)
    if is_v1_request(request):
        return {
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
            "has_more": (offset + len(items)) < total,
        }
    return items


def paginate_select(
    request: Request,
    response: Response,
    db: Session,
    stmt,
    page: PaginationParams,
    *,
    serializer: Callable[[Any], Any] = to_json_safe,
    scalars: bool = True,
) -> dict[str, Any] | list[Any]:
    total = count_stmt_rows(db, stmt)
    limited = stmt.limit(page.limit).offset(page.offset)
    rows = db.execute(limited).scalars().all() if scalars else db.execute(limited).all()
    items = [serializer(r) for r in rows]
    return build_paginated_payload(request, response, items, total, page.limit, page.offset)
