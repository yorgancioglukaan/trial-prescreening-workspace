"""HTTP entry point for the clinical trial prescreening workspace."""

from typing import Literal

from fastapi import FastAPI

app = FastAPI(title="Clinical Trial Prescreening Workspace")


@app.get("/health")
async def health() -> dict[str, Literal["ok"]]:
    """Report that the API is running."""
    return {"status": "ok"}
