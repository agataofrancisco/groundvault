"""Dependências partilhadas pelos routers: settings e ligação SQLite por pedido."""

import sqlite3
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from starlette.requests import Request

from app.config import Settings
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
