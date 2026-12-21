import json
import secrets
from typing import Any
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
import redis.asyncio as aioredis
from sqlalchemy import Text, bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession

from control_plane.database import get_db, get_redis
from gateway.middleware.auth import hash_api_key

router = APIRouter(prefix="/api/control/teams", tags=["teams"])


class CreateTeamPayload(BaseModel):
    name: str
    routing_policy: str = "cheapest"
    budget_inr: float = Field(default=500.0, ge=0)
    token_budget: int = Field(default=10_000_000, ge=1)
    rpm_limit: int = Field(default=60, ge=1)
    blocked_topics: list[str] = Field(default_factory=list)


class UpdateTeamPayload(BaseModel):
    routing_policy: str | None = None
    budget_inr: float | None = None
    token_budget: int | None = None
    rpm_limit: int | None = None
    blocked_topics: list[str] | None = None
    ab_test_config: dict[str, Any] | None = None


@router.get("")
async def list_teams(db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(
            text("""
                SELECT id::text, name, routing_policy, budget_inr::float, spent_inr::float,
                       token_budget, tokens_used, rpm_limit, blocked_topics, ab_test_config, created_at
                FROM teams
                ORDER BY created_at DESC
            """)
        )
    ).mappings().all()
    return {"teams": [dict(r) for r in rows]}


@router.post("")
async def create_team(payload: CreateTeamPayload, db: AsyncSession = Depends(get_db)):
    existing = (await db.execute(text("SELECT 1 FROM teams WHERE name = :n"), {"n": payload.name})).first()
    if existing:
        raise HTTPException(status_code=409, detail="Team name already exists")

    insert_team = text("""
        INSERT INTO teams (name, routing_policy, budget_inr, token_budget, rpm_limit, blocked_topics)
        VALUES (:name, :policy, :budget_inr, :token_budget, :rpm, :topics)
        RETURNING id::text, name, routing_policy, budget_inr::float, rpm_limit
    """).bindparams(bindparam("topics", type_=ARRAY(Text)))

    row = (
        await db.execute(
            insert_team,
            {
                "name": payload.name,
                "policy": payload.routing_policy,
                "budget_inr": payload.budget_inr,
                "token_budget": payload.token_budget,
                "rpm": payload.rpm_limit,
                "topics": payload.blocked_topics,
            },
        )
    ).mappings().first()

    raw_key = f"tom_{secrets.token_urlsafe(24)}"
    await db.execute(
        text("""
            INSERT INTO api_keys (key_hash, key_prefix, team_id, label)
            VALUES (:kh, :kp, CAST(:tid AS UUID), 'primary')
        """),
        {"kh": hash_api_key(raw_key), "kp": raw_key[:10], "tid": row["id"]},
    )
    await db.commit()
    return {**dict(row), "api_key": raw_key}


@router.patch("/{team_id}")
async def update_team(
    team_id: str,
    payload: UpdateTeamPayload,
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
):
    updates = []
    params: dict[str, Any] = {"team_id": team_id}
    if payload.routing_policy is not None:
        updates.append("routing_policy = :routing_policy")
        params["routing_policy"] = payload.routing_policy
    if payload.budget_inr is not None:
        updates.append("budget_inr = :budget_inr")
        params["budget_inr"] = payload.budget_inr
    if payload.token_budget is not None:
        updates.append("token_budget = :token_budget")
        params["token_budget"] = payload.token_budget
    if payload.rpm_limit is not None:
        updates.append("rpm_limit = :rpm_limit")
        params["rpm_limit"] = payload.rpm_limit
    if payload.blocked_topics is not None:
        updates.append("blocked_topics = :blocked_topics")
        params["blocked_topics"] = payload.blocked_topics
    if payload.ab_test_config is not None:
        updates.append("ab_test_config = CAST(:ab_test_config AS jsonb)")
        params["ab_test_config"] = json.dumps(payload.ab_test_config)

    if not updates:
        raise HTTPException(status_code=400, detail="No fields to update")

    stmt = text(f"UPDATE teams SET {', '.join(updates)} WHERE id = CAST(:team_id AS UUID)")
    if payload.blocked_topics is not None:
        stmt = stmt.bindparams(bindparam("blocked_topics", type_=ARRAY(Text)))
    await db.execute(stmt, params)
    await db.commit()

    # Invalidate auth cache keys so updates apply immediately
    keys = [k async for k in redis_client.scan_iter("auth:key:*")]
    if keys:
        await redis_client.delete(*keys)
    return {"status": "updated", "team_id": team_id}


@router.post("/{team_id}/keys")
async def create_api_key(team_id: str, label: str = "extra", db: AsyncSession = Depends(get_db)):
    raw_key = f"tom_{secrets.token_urlsafe(24)}"
    await db.execute(
        text("""
            INSERT INTO api_keys (key_hash, key_prefix, team_id, label)
            VALUES (:kh, :kp, CAST(:tid AS UUID), :label)
        """),
        {"kh": hash_api_key(raw_key), "kp": raw_key[:10], "tid": team_id, "label": label},
    )
    await db.commit()
    return {"api_key": raw_key, "prefix": raw_key[:10], "label": label}
