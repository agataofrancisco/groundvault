"""Dependências partilhadas pelos routers: settings, ligação SQLite, pesquisa, LLM e métricas."""

import sqlite3
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from starlette.requests import Request

from app.answering.providers import AnswerProvider
from app.answering.verifier import VerificationThresholds
from app.config import Settings
from app.operations.metrics import Metrics
from app.retrieval.container import Retrieval
from app.store.db import connect


def get_settings_dep(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


SettingsDep = Annotated[Settings, Depends(get_settings_dep)]


def get_db(settings: SettingsDep) -> Iterator[sqlite3.Connection]:
    conn = connect(settings.database_path)
    try:
        yield conn
    finally:
        conn.close()


DbDep = Annotated[sqlite3.Connection, Depends(get_db)]


def get_retrieval_dep(request: Request) -> Retrieval:
    retrieval: Retrieval = request.app.state.retrieval
    return retrieval


RetrievalDep = Annotated[Retrieval, Depends(get_retrieval_dep)]


def get_answer_provider_dep(request: Request) -> AnswerProvider:
    provider: AnswerProvider = request.app.state.answer_provider
    return provider


AnswerProviderDep = Annotated[AnswerProvider, Depends(get_answer_provider_dep)]


def get_thresholds_dep(request: Request) -> VerificationThresholds:
    thresholds: VerificationThresholds = request.app.state.verification_thresholds
    return thresholds


ThresholdsDep = Annotated[VerificationThresholds, Depends(get_thresholds_dep)]


def get_metrics_dep(request: Request) -> Metrics:
    metrics: Metrics = request.app.state.metrics
    return metrics


MetricsDep = Annotated[Metrics, Depends(get_metrics_dep)]
