from fastapi import HTTPException
import redis.asyncio as aioredis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def check_budget(
    team: dict,
    redis_client: aioredis.Redis,
) -> None:
    """Check team INR and token budgets using fast Redis counters synced with DB."""
    team_id = team["team_id"]
    spent_key = f"budget:inr:{team_id}"
    tokens_key = f"budget:tokens:{team_id}"

    spent_raw, tokens_raw = await redis_client.mget(spent_key, tokens_key)
    spent_inr = float(spent_raw) if spent_raw is not None else float(team["spent_inr"])
    tokens_used = int(tokens_raw) if tokens_raw is not None else int(team["tokens_used"])

    if spent_raw is None:
        await redis_client.set(spent_key, str(spent_inr), nx=True)
    if tokens_raw is None:
        await redis_client.set(tokens_key, str(tokens_used), nx=True)

    if spent_inr >= float(team["budget_inr"]):
        raise HTTPException(
            status_code=429,
            detail={
                "error": {
                    "message": f"Team ₹ budget exceeded (spent ₹{spent_inr:.4f} / ₹{team['budget_inr']:.2f}).",
                    "type": "budget_exceeded",
                    "code": "insufficient_quota",
                }
            },
        )

    if tokens_used >= int(team["token_budget"]):
        raise HTTPException(
            status_code=429,
            detail={
                "error": {
                    "message": f"Team token budget exceeded ({tokens_used} / {team['token_budget']}).",
                    "type": "token_budget_exceeded",
                    "code": "insufficient_quota",
                }
            },
        )


async def seed_budgets_from_db(redis_client: aioredis.Redis) -> None:
    """Warm Redis budget counters from Postgres on gateway startup."""
    from control_plane.database import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        rows = (
            await db.execute(
                text("SELECT id::text AS team_id, spent_inr::float AS spent_inr, tokens_used FROM teams")
            )
        ).mappings().all()

    if not rows:
        return
    pipe = redis_client.pipeline()
    for r in rows:
        pipe.set(f"budget:inr:{r['team_id']}", str(r["spent_inr"]))
        pipe.set(f"budget:tokens:{r['team_id']}", str(r["tokens_used"]))
    await pipe.execute()


async def record_usage(
    team_id: str,
    tokens_in: int,
    tokens_out: int,
    cost_inr: float,
    redis_client: aioredis.Redis,
) -> None:
    from control_plane.database import AsyncSessionLocal

    total_tokens = tokens_in + tokens_out
    if total_tokens <= 0 and cost_inr <= 0:
        return

    pipe = redis_client.pipeline()
    pipe.incrbyfloat(f"budget:inr:{team_id}", cost_inr)
    pipe.incrby(f"budget:tokens:{team_id}", total_tokens)
    await pipe.execute()

    async with AsyncSessionLocal() as db:
        await db.execute(
            text("""
                UPDATE teams
                SET spent_inr = spent_inr + :cost_inr,
                    tokens_used = tokens_used + :total_tokens
                WHERE id = CAST(:team_id AS UUID)
            """),
            {"cost_inr": cost_inr, "total_tokens": total_tokens, "team_id": team_id},
        )
        await db.commit()
