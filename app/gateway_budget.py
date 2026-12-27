"""Retired optional financial reservation boundary."""

from uuid import UUID
from fastapi import HTTPException


def reserve_budget(store, request_id: UUID, binding: str) -> str:
    raise HTTPException(410, "gateway financial reservation retired")
