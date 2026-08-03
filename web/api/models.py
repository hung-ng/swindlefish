"""Pydantic request and response schemas shared by the web routes."""

from __future__ import annotations

from pydantic import BaseModel, Field


class BaselineOut(BaseModel):
    key: str
    label: str
    value: float | None
    scramble_auc: float | None = None
    note: str | None = None


class GameSummaryOut(BaseModel):
    game_id: str
    white: str
    black: str
    white_rating: int | None
    black_rating: int | None
    result: str
    time_control: str
    has_evals: bool
    source_carries_evals: bool
    entered_scramble: bool
    max_clock_swing: float
    was_losing_and_saved: bool | None


class PositionOut(BaseModel):
    ply: int
    fen: str
    played_uci: str | None
    stm_clock: float | None
    opp_clock: float | None
    eval_cp: int | None


class GameDetailOut(BaseModel):
    game_id: str
    white: str
    black: str
    white_rating: int | None
    black_rating: int | None
    result: str
    time_control: str
    base_seconds: float
    increment: float
    has_evals: bool
    positions: list[PositionOut]


class ReplyOut(BaseModel):
    uci: str
    san: str
    probability: float


class CandidateOut(BaseModel):
    uci: str
    san: str
    eval_cp: int | None
    mate: int | None
    practical_score: float
    trap_value: float
    trap_ev: float
    trap_mass: float
    is_engine_top: bool
    replies: list[ReplyOut]
    reply_entropy: float
    top_reply_probability: float


class AnalysisOut(BaseModel):
    fen: str
    candidates: list[CandidateOut]
    is_scramble: bool
    maia_clock_caveat: str | None


class AnalysisRequest(BaseModel):
    fen: str
    stm_rating: int = Field(default=1500, ge=0)
    opp_rating: int = Field(default=1500, ge=0)
    stm_clock: float = Field(default=300.0, ge=0)
    opp_clock: float = Field(default=300.0, ge=0)
    base_seconds: float = Field(default=300.0, ge=0)
    increment: float = Field(default=0.0, ge=0)
    ply: int = Field(default=0, ge=0)


class ImportRequest(BaseModel):
    source: str
    username: str = Field(min_length=1, max_length=64)
    limit: int = Field(default=20, ge=1, le=100)


class RunSummaryOut(BaseModel):
    name: str
    path: str
    escapes: int
    controls: int


class RunPositionOut(BaseModel):
    fen: str
    played_uci: str
    stm_rating: int
    opp_rating: int
    stm_clock: float
    opp_clock: float
    base_seconds: float
    increment: float
    pressure: float
    eval_cp: int
    group: str
    time_control: str
    ply: int
    game_id: int
    clock_advantage: float
    stratum: int | None
