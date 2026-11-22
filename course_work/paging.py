"""What the lists served a page at a time share: 50 a page, newest first by the caller's order, with the total, and a
period from inclusive to exclusive."""

from datetime import datetime
from math import ceil

from sqlalchemy import ColumnElement, Row, Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

PER_PAGE = 50


async def page_of(session: AsyncSession, statement: Select, page: int) -> tuple[list[Row], int, int]:
    """Page `page` (from 1) of the rows `statement` selects, in its order: the rows, how many pages there are (0 for
    none) and how many rows in all."""
    total = await session.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))
    rows = (await session.execute(statement.offset((page - 1) * PER_PAGE).limit(PER_PAGE))).all()
    return list(rows), ceil(total / PER_PAGE), total


def in_period(moment: ColumnElement, from_: datetime | None, to: datetime | None) -> list[ColumnElement[bool]]:
    """The conditions that `moment` is from `from_` on and before `to`; none for a bound not given."""
    conditions = []
    if from_ is not None:
        conditions.append(moment >= from_)
    if to is not None:
        conditions.append(moment < to)
    return conditions
