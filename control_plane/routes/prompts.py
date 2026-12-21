import asyncio
import json
import os
from typing import Any
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from control_plane.database import get_db
from eval_runner.runner import execute_eval_run

router = APIRouter(prefix="/api/control/prompts", tags=["prompts-and-evals"])


class CreatePromptPayload(BaseModel):
    name: str
    template: str
    variables: list[str] = Field(default_factory=list)
    activate: bool = False


class CreateDatasetPayload(BaseModel):
    name: str
    items: list[dict[str, Any]]


class TriggerEvalPayload(BaseModel):
    prompt_name: str
    dataset_name: str
    version_a: int = 1
    version_b: int = 2
    model_a: str = "openai/gpt-oss-20b"
    model_b: str = "gemini-flash-latest"
    api_key: str


@router.get("")
async def list_prompts(db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(
            text("""
                SELECT id::text, name, version, template, variables, is_active, created_at
                FROM prompts
                ORDER BY name ASC, version DESC
            """)
        )
    ).mappings().all()
    return {"prompts": [dict(r) for r in rows]}


@router.post("")
async def create_prompt_version(payload: CreatePromptPayload, db: AsyncSession = Depends(get_db)):
    max_ver = (
        await db.execute(
            text("SELECT COALESCE(MAX(version), 0) FROM prompts WHERE name = :name"),
            {"name": payload.name},
        )
    ).scalar_one()
    next_ver = int(max_ver) + 1

    if payload.activate:
        await db.execute(
            text("UPDATE prompts SET is_active = FALSE WHERE name = :name"),
            {"name": payload.name},
        )

    row = (
        await db.execute(
            text("""
                INSERT INTO prompts (name, version, template, variables, is_active)
                VALUES (:name, :version, :template, CAST(:vars AS jsonb), :active)
                RETURNING id::text, name, version, is_active
            """),
            {
                "name": payload.name,
                "version": next_ver,
                "template": payload.template,
                "vars": json.dumps(payload.variables),
                "active": payload.activate,
            },
        )
    ).mappings().first()
    await db.commit()
    return dict(row)


@router.post("/{name}/promote/{version}")
async def promote_prompt(name: str, version: int, db: AsyncSession = Depends(get_db)):
    exists = (
        await db.execute(
            text("SELECT 1 FROM prompts WHERE name = :name AND version = :version"),
            {"name": name, "version": version},
        )
    ).first()
    if not exists:
        raise HTTPException(status_code=404, detail="Prompt version not found")

    await db.execute(text("UPDATE prompts SET is_active = FALSE WHERE name = :name"), {"name": name})
    await db.execute(
        text("UPDATE prompts SET is_active = TRUE WHERE name = :name AND version = :version"),
        {"name": name, "version": version},
    )
    await db.commit()
    return {"status": "promoted", "name": name, "active_version": version}


@router.post("/datasets")
async def create_dataset(payload: CreateDatasetPayload, db: AsyncSession = Depends(get_db)):
    await db.execute(
        text("""
            INSERT INTO eval_datasets (name, items)
            VALUES (:name, CAST(:items AS jsonb))
            ON CONFLICT (name) DO UPDATE SET items = EXCLUDED.items
        """),
        {"name": payload.name, "items": json.dumps(payload.items)},
    )
    await db.commit()
    return {"status": "saved", "name": payload.name, "count": len(payload.items)}


@router.get("/datasets")
async def list_datasets(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(text("SELECT id::text, name, items, created_at FROM eval_datasets ORDER BY created_at DESC"))).mappings().all()
    return {"datasets": [dict(r) for r in rows]}


@router.post("/evals/run")
async def start_eval_run(payload: TriggerEvalPayload, db: AsyncSession = Depends(get_db)):
    row = (
        await db.execute(
            text("""
                INSERT INTO eval_runs (prompt_name, dataset_name, version_a, version_b, model_a, model_b, status)
                VALUES (:pname, :dname, :va, :vb, :ma, :mb, 'running')
                RETURNING id::text
            """),
            {
                "pname": payload.prompt_name,
                "dname": payload.dataset_name,
                "va": payload.version_a,
                "vb": payload.version_b,
                "ma": payload.model_a,
                "mb": payload.model_b,
            },
        )
    ).first()
    await db.commit()
    run_id = row[0]
    if os.getenv("VERCEL") == "1":
        await execute_eval_run(run_id, payload.api_key)
        return {"run_id": run_id, "status": "completed"}
    asyncio.create_task(execute_eval_run(run_id, payload.api_key))
    return {"run_id": run_id, "status": "running"}


@router.get("/evals")
async def list_eval_runs(db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(
            text("""
                SELECT id::text, prompt_name, dataset_name, version_a, version_b,
                       model_a, model_b, results, status, created_at
                FROM eval_runs
                ORDER BY created_at DESC
                LIMIT 25
            """)
        )
    ).mappings().all()
    return {"eval_runs": [dict(r) for r in rows]}
