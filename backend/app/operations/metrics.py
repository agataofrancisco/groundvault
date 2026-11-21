"""Métricas em memória no formato de texto do Prometheus (sem dependências externas).

Cada aplicação cria o seu registo (`app.state.metrics`), por isso os testes não partilham
contadores. Os nomes e as etiquetas são constantes do código: nunca se usa texto de pedidos
como etiqueta (cardinalidade e privacidade).
"""

import threading
from collections.abc import Mapping

STAGE_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)

_COUNTER_HELP: dict[str, str] = {
    "ask_requests_total": "Pedidos recebidos em POST /ask.",
    "ask_answers_total": "Respostas de POST /ask por estado.",
    "ask_abstentions_total": "Respostas em que o sistema se absteve (insufficient_evidence).",
    "ask_errors_total": "Erros de POST /ask por código estável.",
    "ask_claims_total": "Afirmações verificadas por nível de suporte.",
    "ask_suspected_injection_total": "Pedidos em que um chunk tinha forma de instrução.",
    "ask_llm_tokens_estimated_total": "Tokens estimados enviados e recebidos do modelo.",
    "ask_llm_cost_estimated_usd_total": "Custo estimado em USD (0 com o provider simulado).",
    "http_requests_total": "Pedidos HTTP por código de estado.",
}
_UNLABELED_COUNTERS = frozenset(
    {
        "ask_requests_total",
        "ask_abstentions_total",
        "ask_suspected_injection_total",
        "ask_llm_tokens_estimated_total",
        "ask_llm_cost_estimated_usd_total",
    }
)
_HISTOGRAM_HELP: dict[str, str] = {
    "ask_stage_duration_seconds": "Latência por etapa de POST /ask, em segundos.",
}

Labels = tuple[tuple[str, str], ...]


def _labels(labels: Mapping[str, str] | None) -> Labels:
    return tuple(sorted((labels or {}).items()))


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _format_labels(labels: Labels, extra: Labels = ()) -> str:
    items = [*labels, *extra]
    if not items:
        return ""
    body = ",".join(f'{key}="{_escape(value)}"' for key, value in items)
    return "{" + body + "}"


class Metrics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[str, dict[Labels, float]] = {name: {} for name in _COUNTER_HELP}
        self._histograms: dict[str, dict[Labels, _Histogram]] = {
            name: {} for name in _HISTOGRAM_HELP
        }

    def inc(self, name: str, labels: Mapping[str, str] | None = None, amount: float = 1.0) -> None:
        if name not in self._counters:
            raise KeyError(f"métrica desconhecida: {name}")
        key = _labels(labels)
        with self._lock:
            self._counters[name][key] = self._counters[name].get(key, 0.0) + amount

    def observe(self, name: str, labels: Mapping[str, str], value: float) -> None:
        if name not in self._histograms:
            raise KeyError(f"histograma desconhecido: {name}")
        key = _labels(labels)
        with self._lock:
            histogram = self._histograms[name].setdefault(key, _Histogram())
            histogram.add(value)

    def value(self, name: str, labels: Mapping[str, str] | None = None) -> float:
        with self._lock:
            return self._counters[name].get(_labels(labels), 0.0)

    def render(self) -> str:
        lines: list[str] = []
        with self._lock:
            for name, help_text in _COUNTER_HELP.items():
                lines.append(f"# HELP {name} {help_text}")
                lines.append(f"# TYPE {name} counter")
                samples = self._counters[name]
                if not samples and name in _UNLABELED_COUNTERS:
                    lines.append(f"{name} 0")
                for labels, value in sorted(samples.items()):
                    lines.append(f"{name}{_format_labels(labels)} {_number(value)}")
            for name, help_text in _HISTOGRAM_HELP.items():
                lines.append(f"# HELP {name} {help_text}")
                lines.append(f"# TYPE {name} histogram")
                for labels, histogram in sorted(self._histograms[name].items()):
                    lines.extend(_render_histogram(name, labels, histogram))
        return "\n".join(lines) + "\n"


class _Histogram:
    def __init__(self) -> None:
        self.buckets = [0] * len(STAGE_BUCKETS)
        self.total = 0.0
        self.count = 0

    def add(self, value: float) -> None:
        self.count += 1
        self.total += value
        for index, bound in enumerate(STAGE_BUCKETS):
            if value <= bound:
                self.buckets[index] += 1


def _render_histogram(name: str, labels: Labels, histogram: _Histogram) -> list[str]:
    lines = []
    for bound, count in zip(STAGE_BUCKETS, histogram.buckets, strict=True):
        # `_Histogram.add` armazena contagens cumulativas; não as acumular uma segunda vez.
        lines.append(f"{name}_bucket{_format_labels(labels, (('le', str(bound)),))} {count}")
    lines.append(f"{name}_bucket{_format_labels(labels, (('le', '+Inf'),))} {histogram.count}")
    lines.append(f"{name}_sum{_format_labels(labels)} {_number(histogram.total)}")
    lines.append(f"{name}_count{_format_labels(labels)} {histogram.count}")
    return lines


def _number(value: float) -> str:
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.6f}".rstrip("0").rstrip(".")
