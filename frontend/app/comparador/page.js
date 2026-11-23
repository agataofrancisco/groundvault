"use client";

import { useState } from "react";
import Shell from "../../components/Shell";
import { api, ApiError } from "../../lib/api";
import { list, score, text } from "../../lib/text";

const MODES = ["dense", "bm25", "hybrid"];

export default function ComparadorPage() {
  return <Shell>{(session) => <Comparador token={text(session.token)} />}</Shell>;
}

// Os três modos sobre a mesma pergunta, lado a lado. Só pesquisa: não há geração aqui.
function Comparador({ token }) {
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [results, setResults] = useState(null);

  async function compare(event) {
    event.preventDefault();
    if (!query.trim()) return setError("Escreva uma pergunta.");
    setBusy(true);
    setError("");
    try {
      const responses = await Promise.all(
        MODES.map((mode) =>
          api("/search", { method: "POST", token, json: { query: query.trim(), mode, top_k: 5 } })
        )
      );
      setResults(Object.fromEntries(MODES.map((mode, index) => [mode, responses[index]])));
    } catch (err) {
      setResults(null);
      setError(err instanceof ApiError ? err.message : "Não foi possível comparar os modos.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section>
      <h1>Comparador de modos</h1>
      <form className="card row" onSubmit={compare} aria-label="Comparar">
        <label>
          Pergunta
          <input value={query} onChange={(e) => setQuery(e.target.value)} />
        </label>
        <button type="submit" disabled={busy}>{busy ? "A comparar…" : "Comparar"}</button>
      </form>
      {error ? <p className="banner banner-warn" role="alert">{error}</p> : null}
      {results ? (
        <div className="columns">
          {MODES.map((mode) => (
            <section className="card" key={mode} aria-label={`Modo ${mode}`}>
              <h2>{mode}</h2>
              <p className="muted">{results[mode]?.reranked ? "com reranker" : "sem reranker"}</p>
              <ol>
                {list(results[mode]?.items).map((item) => (
                  <li key={text(item.chunk_id)}>
                    <strong>{text(item.title)}</strong>
                    {item.section ? ` · ${text(item.section)}` : ""}
                    <div className="muted">
                      pontuação {score(item.score)} · versão {text(item.version)} · {text(item.status)}
                    </div>
                    <div className="excerpt">{text(item.excerpt)}</div>
                  </li>
                ))}
              </ol>
              {list(results[mode]?.items).length === 0 ? (
                <p className="muted">Sem resultados autorizados.</p>
              ) : null}
            </section>
          ))}
        </div>
      ) : null}
    </section>
  );
}
