from sqlalchemy import text
from control_plane.database import AsyncSessionLocal


async def get_top_spenders(limit: int = 5) -> list[dict]:
    async with AsyncSessionLocal() as db:
        rows = (
            await db.execute(
                text("""
                    SELECT name, spent_inr::float, budget_inr::float, tokens_used
                    FROM teams
                    ORDER BY spent_inr DESC
                    LIMIT :lim
                """),
                {"lim": limit},
            )
        ).mappings().all()
        return [dict(r) for r in rows]


async def get_team_spend(team_name: str, hours: int = 24) -> dict:
    async with AsyncSessionLocal() as db:
        row = (
            await db.execute(
                text("""
                    SELECT t.name, COALESCE(SUM(tr.cost_inr), 0)::float AS spend_inr,
                           COUNT(tr.id)::int AS requests
                    FROM teams t
                    LEFT JOIN traces tr ON tr.team_id = t.id
                      AND tr.created_at > NOW() - (:hrs * INTERVAL '1 hour')
                    WHERE t.name = :team_name
                    GROUP BY t.name
                """),
                {"team_name": team_name, "hrs": hours},
            )
        ).mappings().first()
        return dict(row) if row else {"error": f"Team '{team_name}' not found"}


async def get_error_rate(hours: int = 24) -> dict:
    async with AsyncSessionLocal() as db:
        row = (
            await db.execute(
                text("""
                    SELECT COUNT(*)::int AS total,
                           COALESCE(SUM(CASE WHEN status='error' THEN 1 ELSE 0 END), 0)::int AS errors
                    FROM traces
                    WHERE created_at > NOW() - (:hrs * INTERVAL '1 hour')
                """),
                {"hrs": hours},
            )
        ).mappings().first()
        total = row["total"] or 0
        errors = row["errors"] or 0
        return {"total": total, "errors": errors, "error_rate_pct": round((errors / total) * 100, 2) if total else 0.0}
