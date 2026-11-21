"""BM25 (rank-bm25 BM25Okapi, k1=1.5 e b=0.75) construído por conjunto de permissões.

Chave da cache: (tenant_id, frozenset(grupos), include_superseded). O índice contém só os
chunks que o utilizador pode ler, por isso o IDF nunca depende de documentos proibidos
(side channel). A cache é LRU com limite e é invalidada por tenant em cada upload ou remoção.
"""

import threading
from collections import OrderedDict
from dataclasses import dataclass
from sqlite3 import Connection

from rank_bm25 import BM25Okapi

from app.auth.policy import DocumentAcl, can_read_document
from app.auth.principal import Principal
from app.retrieval.tokenizer import tokenize
from app.store.repository import list_indexable_chunks

CacheKey = tuple[str, frozenset[str], bool]


@dataclass(frozen=True)
class Bm25Hit:
    chunk_id: str
    score: float


class Bm25Entry:
    def __init__(self, chunk_ids: list[str], token_lists: list[list[str]]) -> None:
        self._chunk_ids = chunk_ids
        # Sem nenhum token o BM25Okapi divide por zero: nesse caso o índice fica vazio.
        self._index = BM25Okapi(token_lists) if any(token_lists) else None

    def __len__(self) -> int:
        return len(self._chunk_ids)

    @property
    def chunk_ids(self) -> list[str]:
        return list(self._chunk_ids)

    def search(self, query: str, limit: int) -> list[Bm25Hit]:
        query_tokens = tokenize(query)
        if self._index is None or not query_tokens or limit < 1:
            return []
        scores = self._index.get_scores(query_tokens)
        ranked = sorted(
            ((float(score), position) for position, score in enumerate(scores) if score > 0),
            key=lambda item: (-item[0], item[1]),
        )[:limit]
        return [Bm25Hit(chunk_id=self._chunk_ids[pos], score=score) for score, pos in ranked]


def build_entry(conn: Connection, principal: Principal, include_superseded: bool) -> Bm25Entry:
    chunk_ids: list[str] = []
    token_lists: list[list[str]] = []
    for chunk in list_indexable_chunks(conn, principal.tenant_id, include_superseded):
        acl = DocumentAcl(tenant_id=chunk.tenant_id, acl_groups=frozenset(chunk.acl_groups))
        if not can_read_document(principal, acl):
            continue
        chunk_ids.append(chunk.chunk_id)
        token_lists.append(tokenize(chunk.text))
    return Bm25Entry(chunk_ids, token_lists)


class Bm25Cache:
    def __init__(self, max_entries: int) -> None:
        if max_entries < 1:
            raise ValueError("max_entries tem de ser >= 1")
        self._max_entries = max_entries
        self._entries: OrderedDict[CacheKey, Bm25Entry] = OrderedDict()
        self._generations: dict[str, int] = {}
        self._lock = threading.Lock()

    def get(self, conn: Connection, principal: Principal, include_superseded: bool) -> Bm25Entry:
        key: CacheKey = (principal.tenant_id, frozenset(principal.groups), include_superseded)
        with self._lock:
            cached = self._entries.get(key)
            if cached is not None:
                self._entries.move_to_end(key)
                return cached
            generation = self._generations.get(principal.tenant_id, 0)

        entry = build_entry(conn, principal, include_superseded)

        with self._lock:
            # Se o tenant mudou durante a construção, o resultado pode estar desactualizado:
            # devolve-se, mas não se guarda.
            if self._generations.get(principal.tenant_id, 0) == generation:
                self._entries[key] = entry
                self._entries.move_to_end(key)
                while len(self._entries) > self._max_entries:
                    self._entries.popitem(last=False)
        return entry

    def invalidate_tenant(self, tenant_id: str) -> None:
        with self._lock:
            self._generations[tenant_id] = self._generations.get(tenant_id, 0) + 1
            for key in [key for key in self._entries if key[0] == tenant_id]:
                del self._entries[key]

    def cached_keys(self) -> list[CacheKey]:
        with self._lock:
            return list(self._entries.keys())
