"use client";

import { useState } from "react";
import { api, ApiError } from "../lib/api";
import { loadSession } from "../lib/session";
import { list, text } from "../lib/text";

// Painel de citação: excerto, secção, página e metadados do documento (sem conteúdo completo).
export default function CitationPanel({ citation }) {
  const [meta, setMeta] = useState(null);
  const [error, setError] = useState("");

  async function loadMeta() {
    setError("");
    const session = loadSession();
    try {
      setMeta(await api(text(citation.source_url), { token: session?.token }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Não foi possível obter os metadados.");
    }
  }

  return (
    <aside className="card" aria-label="Citação">
      <h3>{text(citation.title)}</h3>
      <p className="muted">
        Versão {text(citation.version)}
        {citation.section ? ` · ${text(citation.section)}` : ""}
        {citation.page != null ? ` · página ${text(citation.page)}` : ""}
      </p>
      <p className="excerpt">{text(citation.excerpt)}</p>
      <button type="button" className="secondary" onClick={loadMeta}>Ver metadados do documento</button>
      {error ? <p role="alert">{error}</p> : null}
      {meta ? (
        <dl>
          <dt>Estado</dt><dd>{text(meta.status)}</dd>
          <dt>Grupos com acesso</dt><dd>{list(meta.acl_groups).map((group) => text(group)).join(", ")}</dd>
          <dt>Blocos</dt><dd>{text(meta.chunks)}</dd>
        </dl>
      ) : null}
    </aside>
  );
}
