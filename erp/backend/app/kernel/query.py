from sqlalchemy import func, select


def paginate(db, stmt, limit: int, offset: int, *, scalars: bool = True):
    total = db.execute(select(func.count()).select_from(stmt.order_by(None).subquery())).scalar()
    result = db.execute(stmt.limit(limit).offset(offset))
    return (result.scalars().all() if scalars else result.all()), total


def like(text: str) -> str:
    return '%' + text.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
