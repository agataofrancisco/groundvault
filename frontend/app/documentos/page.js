"use client";

import { useCallback, useEffect, useState } from "react";
import Shell from "../../components/Shell";
import { api, ApiError } from "../../lib/api";
import { list, text } from "../../lib/text";

export default function DocumentosPage() {
  return <Shell>{(session) => <Documentos session={session} />}</Shell>;
}

function Documentos({ session }) {
  const token = text(session.token);
  const isAdmin = session.user?.role === "admin";
  const [documents, setDocuments] = useState([]);
  const [status, setStatus] = useState("");
  const [loadError, setLoadError] = useState("");

  const reload = useCallback(async () => {
    setLoadError("");
    try {
      const data = await api("/documents", { token });
      setDocuments(list(data?.documents));
    } catch (err) {
      setLoadError(err instanceof ApiError ? err.message : "Não foi possível carregar os documentos.");
    }
  }, [token]);

  useEffect(() => {
    reload();
  }, [reload]);

  async function remove(id) {
    if (!window.confirm("Eliminar este documento e os seus blocos? Não é reversível.")) return;
    setStatus("");
    try {
      await api(`/documents/${encodeURIComponent(text(id))}`, { method: "DELETE", token });
      setStatus("Documento eliminado.");
      reload();
    } catch (err) {
      setStatus(err instanceof ApiError ? err.message : "Não foi possível eliminar.");
    }
  }

  return (
    <section>
      <h1>Documentos</h1>
      <p className="muted">
        Lista filtrada pelos grupos da persona. {isAdmin ? "Como administrador pode carregar e eliminar." : "Só administradores podem carregar ou eliminar documentos."}
      </p>
      {isAdmin ? <UploadForm token={token} onDone={(message) => { setStatus(message); reload(); }} /> : null}
      {status ? <p className="banner banner-ok" role="status">{status}</p> : null}
      {loadError ? <p className="banner banner-warn" role="alert">{loadError}</p> : null}
      <div className="card">
        <table>
          <thead>
            <tr>
              <th>Título</th><th>Versão</th><th>Estado</th><th>Grupos</th><th>Blocos</th>
              {isAdmin ? <th aria-label="Ações" /> : null}
            </tr>
          </thead>
          <tbody>
            {documents.map((doc) => (
              <tr key={text(doc.id)}>
                <td>{text(doc.title)}</td>
                <td>{text(doc.version)}</td>
                <td>{text(doc.status)}</td>
                <td>{list(doc.acl_groups).map((group) => text(group)).join(", ")}</td>
                <td>{text(doc.chunks)}</td>
                {isAdmin ? (
                  <td><button type="button" className="secondary" onClick={() => remove(doc.id)}>Eliminar</button></td>
                ) : null}
              </tr>
            ))}
          </tbody>
        </table>
        {documents.length === 0 && !loadError ? <p className="muted">Sem documentos visíveis para esta persona.</p> : null}
      </div>
    </section>
  );
}

function UploadForm({ token, onDone }) {
  const [file, setFile] = useState(null);
  const [title, setTitle] = useState("");
  const [groups, setGroups] = useState("laboral");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event) {
    event.preventDefault();
    if (!file) return setError("Escolha um ficheiro (.pdf, .txt ou .md).");
    setBusy(true);
    setError("");
    const form = new FormData();
    form.append("file", file);
    form.append("acl_groups", groups);
    if (title.trim()) form.append("title", title.trim());
    try {
      const result = await api("/documents", { method: "POST", token, form });
      onDone(result?.duplicate ? "Ficheiro já existia: nada foi alterado." : `Documento carregado (${text(result?.chunks)} blocos).`);
      setFile(null);
      setTitle("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Falha no carregamento.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card row" onSubmit={submit} aria-label="Carregar documento">
      <label>Ficheiro<input type="file" accept=".pdf,.txt,.md" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>
      <label>Título (opcional)<input value={title} onChange={(e) => setTitle(e.target.value)} /></label>
      <label>Grupos (separados por vírgula)<input value={groups} onChange={(e) => setGroups(e.target.value)} /></label>
      <button type="submit" disabled={busy}>{busy ? "A carregar…" : "Carregar"}</button>
      {error ? <p role="alert">{error}</p> : null}
    </form>
  );
}
