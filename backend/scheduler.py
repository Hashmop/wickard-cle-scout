"""Weekly CLI scheduler for automated speaker scouting and optional Apps Script draft webhook."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

import httpx

from backend.config import DATA_DIR
from backend.models import ScoutRequest
from backend.pipeline import run_scout_pipeline


async def run_weekly_job(
    practice_area: str,
    topic_query: str,
    max_candidates: int,
    output_path: Path,
    webhook_url: str = "",
) -> None:
    """Run one weekly scout pass, persist JSON output, and optionally push top draft to Apps Script webhook."""
    req = ScoutRequest(
        topic_query=topic_query,
        practice_area=practice_area,
        max_candidates=max_candidates,
        include_youtube=True,
        demo_mode=False,
    )
    result = await run_scout_pipeline(req)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    print(f"Saved weekly scout run {result.run_id} ({len(result.candidates)} candidates) to {output_path}")

    if webhook_url and result.candidates:
        top = result.candidates[0]
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                webhook_url,
                json={
                    "to_email": top.draft.recipient_email,
                    "subject": top.draft.subject,
                    "body_text": top.draft.body_text,
                },
                timeout=12.0,
                follow_redirects=True,
            )
            print(f"Apps Script webhook response: {resp.status_code} {resp.text[:200]}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Wickard Weekly CLE Speaker Scout.")
    parser.add_argument("--practice", default="AI Regulation & Legal Ethics")
    parser.add_argument("--query", default="")
    parser.add_argument("--limit", type=int, default=3)
    parser.add_argument("--out", default=str(DATA_DIR / "weekly_runs" / "latest.json"))
    parser.add_argument("--webhook", default="", help="Optional Google Apps Script Web App URL to auto-save top draft.")
    args = parser.parse_args()
    asyncio.run(
        run_weekly_job(
            practice_area=args.practice,
            topic_query=args.query,
            max_candidates=args.limit,
            output_path=Path(args.out),
            webhook_url=args.webhook,
        )
    )


if __name__ == "__main__":
    main()
