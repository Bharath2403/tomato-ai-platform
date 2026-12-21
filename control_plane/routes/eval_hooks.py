import secrets
import uuid
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import Text, bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession

from control_plane.database import get_db
from gateway.config import settings
from gateway.middleware.auth import hash_api_key
from gateway.models import EvalTeamRequest
from gateway.providers.registry import list_provider_names

router = APIRouter(prefix="/api/eval", tags=["eval-hooks"])


def _require_eval_hooks() -> None:
    if not settings.enable_eval_hooks:
        raise HTTPException(status_code=404, detail="Eval hooks are disabled")


@router.post("/team")
async def create_eval_team(
    body: EvalTeamRequest | None = None,
    db: AsyncSession = Depends(get_db),
):
    _require_eval_hooks()
    req = body or EvalTeamRequest()
    team_name = req.name or f"eval-team-{uuid.uuid4().hex[:8]}"
    raw_key = f"tom_{secrets.token_urlsafe(24)}"
    key_hash = hash_api_key(raw_key)

    insert_team = text("""
        INSERT INTO teams (name, routing_policy, budget_inr, token_budget, rpm_limit, blocked_topics)
        VALUES (:name, :policy, :budget_inr, :token_budget, :rpm, :topics)
        RETURNING id::text
    """).bindparams(bindparam("topics", type_=ARRAY(Text)))

    team_row = (
        await db.execute(
            insert_team,
            {
                "name": team_name,
                "policy": req.routing_policy,
                "budget_inr": req.budget_inr,
                "token_budget": req.token_budget,
                "rpm": req.rpm,
                "topics": req.blocked_topics,
            },
        )
    ).first()
    team_id = team_row[0]

    await db.execute(
        text("""
            INSERT INTO api_keys (key_hash, key_prefix, team_id, label)
            VALUES (:key_hash, :prefix, CAST(:team_id AS UUID), 'eval-default')
        """),
        {"key_hash": key_hash, "prefix": raw_key[:10], "team_id": team_id},
    )
    await db.commit()
    return {"api_key": raw_key, "team_id": team_id, "team_name": team_name}


@router.get("/providers")
async def get_eval_providers():
    _require_eval_hooks()
    return {"providers": list_provider_names()}
