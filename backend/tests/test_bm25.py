"""Grupo 5.3: BM25 por permissão: ranking, chunk proibido, cache LRU e invalidação."""

from pathlib import Path

from app.auth.principal import Principal
from app.retrieval.bm25 import Bm25Cache
from tests.conftest import make_settings
from tests.retrieval_helpers import ingest_text, open_db

TENANT = "vm-advogados"
OTHER_TENANT = "norte-compliance"
LABORAL = Principal(sub="ana@vm", tenant_id=TENANT, groups=frozenset({"laboral"}), role="member")
FISCAL = Principal(sub="rui@vm", tenant_id=TENANT, groups=frozenset({"fiscal"}), role="member")


FILLER_TEXTS = [
    "Regras internas de secretaria e arquivo dos processos.",
    "Procedimento das reuniões de equipa realizadas às segundas-feiras.",
    "Normas de utilização do equipamento informático do escritório.",
]
LABORAL_READABLE = 2 + len(FILLER_TEXTS)


def _seed_mini_corpus(tmp_path: Path):  # type: ignore[no-untyped-def]
    settings = make_settings(tmp_path)
    conn = open_db(settings)
    ferias = ingest_text(
        conn,
        settings,
        tenant_id=TENANT,
        title="Férias",
        logical_id="ferias",
        groups="laboral",
        text="As férias são de 22 dias úteis por ano. Os dias de férias não são pagos.",
    )
    teletrabalho = ingest_text(
        conn,
        settings,
        tenant_id=TENANT,
        title="Teletrabalho",
        logical_id="teletrabalho",
        groups="laboral",
        text="O teletrabalho pode ser exercido até 2 dias por semana com acordo escrito.",
    )
    rescisao = ingest_text(
        conn,
        settings,
        tenant_id=TENANT,
        title="Rescisão",
        logical_id="rescisao",
        groups="fiscal",
        text="A rescisão do contrato exige aviso prévio de 60 dias e férias proporcionais.",
    )
    # Documentos de enchimento: com N=2, um termo presente num só documento tem IDF = 0 e o
    # filtro de score > 0 deixa-o de fora. Com N=5 os IDF ficam positivos.
    for index, text in enumerate(FILLER_TEXTS):
        ingest_text(
            conn,
            settings,
            tenant_id=TENANT,
            title=f"Enchimento {index}",
            logical_id=f"enchimento-{index}",
            groups="laboral",
            text=text,
        )
    return settings, conn, ferias, teletrabalho, rescisao


def test_expected_ranking_on_mini_corpus(tmp_path: Path) -> None:
    settings, conn, ferias, teletrabalho, _ = _seed_mini_corpus(tmp_path)
    cache = Bm25Cache(max_entries=4)

    entry = cache.get(conn, LABORAL, include_superseded=False)
    top_for_vacation = entry.search("dias de férias", limit=5)
    assert top_for_vacation[0].chunk_id == f"{ferias.document_id}-0000"

    top_for_remote = entry.search("teletrabalho dias por semana", limit=5)
    assert top_for_remote[0].chunk_id == f"{teletrabalho.document_id}-0000"


def test_forbidden_chunk_never_enters_the_index(tmp_path: Path) -> None:
    _, conn, _, _, rescisao = _seed_mini_corpus(tmp_path)
    cache = Bm25Cache(max_entries=4)

    laboral_entry = cache.get(conn, LABORAL, include_superseded=False)
    assert all(not chunk.startswith(rescisao.document_id) for chunk in laboral_entry.chunk_ids)
    assert laboral_entry.search("rescisão aviso prévio", limit=5) == []


def test_index_size_depends_only_on_readable_chunks(tmp_path: Path) -> None:
    # Com documentos proibidos fora do índice, o IDF e N só contam o que o utilizador pode ler
    # (sem isto, a pontuação revelaria a existência de documentos proibidos).
    _, conn, _, _, rescisao = _seed_mini_corpus(tmp_path)
    cache = Bm25Cache(max_entries=4)
    laboral_entry = cache.get(conn, LABORAL, include_superseded=False)
    fiscal_entry = cache.get(conn, FISCAL, include_superseded=False)
    assert len(laboral_entry) == LABORAL_READABLE
    assert len(fiscal_entry) == 1
    assert all(chunk.startswith(rescisao.document_id) for chunk in fiscal_entry.chunk_ids)


def test_cache_is_keyed_by_tenant_groups_and_superseded_flag(tmp_path: Path) -> None:
    _, conn, _, _, _ = _seed_mini_corpus(tmp_path)
    cache = Bm25Cache(max_entries=8)
    cache.get(conn, LABORAL, include_superseded=False)
    cache.get(conn, LABORAL, include_superseded=True)
    cache.get(conn, FISCAL, include_superseded=False)
    assert len(cache.cached_keys()) == 3


def test_cache_is_bounded_by_lru_eviction(tmp_path: Path) -> None:
    _, conn, _, _, _ = _seed_mini_corpus(tmp_path)
    cache = Bm25Cache(max_entries=2)
    cache.get(conn, LABORAL, include_superseded=False)
    cache.get(conn, FISCAL, include_superseded=False)
    cache.get(conn, LABORAL, include_superseded=False)  # LABORAL passa a recente
    other = Principal(
        sub="admin@vm", tenant_id=TENANT, groups=frozenset({"laboral", "fiscal"}), role="admin"
    )
    cache.get(conn, other, include_superseded=False)  # expulsa FISCAL (o menos recente)
    keys = cache.cached_keys()
    assert len(keys) == 2
    assert (TENANT, frozenset({"fiscal"}), False) not in keys


def test_invalidation_drops_only_that_tenant(tmp_path: Path) -> None:
    _, conn, _, _, _ = _seed_mini_corpus(tmp_path)
    cache = Bm25Cache(max_entries=8)
    cache.get(conn, LABORAL, include_superseded=False)
    foreign = Principal(
        sub="ines@norte", tenant_id=OTHER_TENANT, groups=frozenset({"compliance"}), role="member"
    )
    cache.get(conn, foreign, include_superseded=False)

    cache.invalidate_tenant(TENANT)

    keys = cache.cached_keys()
    assert all(key[0] != TENANT for key in keys)
    assert any(key[0] == OTHER_TENANT for key in keys)


def test_empty_index_returns_no_hits(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    conn = open_db(settings)
    entry = Bm25Cache(max_entries=1).get(conn, LABORAL, include_superseded=False)
    assert len(entry) == 0
    assert entry.search("férias", limit=5) == []
