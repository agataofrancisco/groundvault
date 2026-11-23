"use client";

import { useState } from "react";
import CitationPanel from "../../components/CitationPanel";
import Shell from "../../components/Shell";
import SupportBadge from "../../components/SupportBadge";
import { api, ApiError } from "../../lib/api";
import { list, text } from "../../lib/text";

export default function ChatPage() {
  return <Shell>{(session) => <Chat token={text(session.token)} />}</Shell>;
}

function Chat({ token }) {
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState("hybrid");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [answer, setAnswer] = useState(null);
  const [selected, setSelected] = useState(null);

  async function ask(event) {
    event.preventDefault();
    if (!query.trim()) return setError("Escreva uma pergunta.");
    setBusy(true);
    setError("");
    setSelected(null);
    try {
      setAnswer(await api("/ask", { method: "POST", token, json: { query: query.trim(), mode } }));
    } catch (err) {
      setAnswer(null);
      if (err instanceof ApiError && err.code === "llm_unavailable") {
        setError("O serviço de geração está indisponível. Tente mais tarde.");
      } else {
        setError(err instanceof ApiError ? err.message : "Não foi possível obter a resposta.");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <section>
      <h1>Perguntas</h1>
      <form className="card row" onSubmit={ask} aria-label="Pergunta">
        <label>
          Pergunta
          <textarea rows={2} value={query} onChange={(e) => setQuery(e.target.value)} />
        </label>
        <label>
          Modo de pesquisa
          <select value={mode} onChange={(e) => setMode(e.target.value)}>
            <option value="hybrid">híbrido (RRF)</option>
            <option value="bm25">bm25</option>
            <option value="dense">dense</option>
          </select>
        </label>
        <button type="submit" disabled={busy}>{busy ? "A pesquisar…" : "Perguntar"}</button>
      </form>
      {error ? <p className="banner banner-warn" role="alert">{error}</p> : null}
      {answer ? <Answer answer={answer} selected={selected} onSelect={setSelected} /> : null}
    </section>
  );
}

function Answer({ answer, selected, onSelect }) {
  const answered = text(answer.answer_status) === "answered";
  const citations = list(answer.citations);
  return (
    <div>
      {answer.suspected_injection ? (
        <p className="banner banner-warn" role="status">
          Um documento recuperado contém instruções dirigidas ao assistente. Foram tratadas como dados e não alteraram a resposta.
        </p>
      ) : null}
      <p className={`banner ${answered ? "banner-ok" : "banner-empty"}`} role="status">
        {answered ? "Resposta com fontes." : "Sem resposta."} {text(answer.message)}
      </p>
      <details className="muted">
        <summary>Detalhes técnicos</summary>
        <p>
          Modo {text(answer.mode)} · blocos recuperados {text(answer.retrieved_chunks)} · avisos:{" "}
          {list(answer.warnings).map((w) => text(w)).join(", ") || "nenhum"}
        </p>
      </details>

      <div className="columns">
        <section className="card">
          <h2>Afirmações</h2>
          {list(answer.claims).length === 0 ? (
            <p className="muted">Nenhuma afirmação apresentada como facto.</p>
          ) : null}
          <ul>
            {list(answer.claims).map((claim, index) => (
              <li key={index}>
                <SupportBadge support={claim.support} /> {text(claim.text)}
                <div>
                  {list(claim.citation_ids).map((id) => {
                    const citation = citations.find((c) => text(c.chunk_id) === text(id));
                    if (!citation) return null;
                    const active = selected && text(selected.chunk_id) === text(id);
                    return (
                      <button
                        key={text(id)}
                        type="button"
                        className={`chip ${active ? "chip-active" : ""}`}
                        onClick={() => onSelect(citation)}
                      >
                        {text(citation.title)}
                        {citation.section ? ` · ${text(citation.section)}` : ""}
                      </button>
                    );
                  })}
                </div>
              </li>
            ))}
          </ul>
          {list(answer.withheld_claims).length > 0 ? (
            <>
              <h3>Não apresentadas como facto</h3>
              <ul className="muted">
                {list(answer.withheld_claims).map((claim, index) => (
                  <li key={index}>
                    <SupportBadge support={claim.support} /> {text(claim.text)}
                  </li>
                ))}
              </ul>
            </>
          ) : null}
        </section>
        <div>
          {selected ? (
            <CitationPanel citation={selected} />
          ) : (
            <p className="muted">Escolha uma fonte para ver o excerto.</p>
          )}
        </div>
      </div>
    </div>
  );
}
