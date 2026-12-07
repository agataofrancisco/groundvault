"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, ApiError } from "../lib/api";
import { saveSession } from "../lib/session";
import { text } from "../lib/text";

// Personas do modo demo (sintéticas). Os grupos são só informativos: o servidor decide.
const PERSONAS = [
  { email: "ana@vm", label: "Ana · laboral", note: "Membro da equipa laboral (Vasconcelos & Matos)." },
  { email: "rui@vm", label: "Rui · fiscal", note: "Membro da equipa fiscal." },
  { email: "admin@vm", label: "Admin · VM", note: "Administrador: gere documentos, mas só lê o que os grupos permitem." },
  { email: "ines@norte", label: "Inês · Norte", note: "Outro cliente (Norte Compliance). Não vê nada da VM." },
];

export default function LoginPage() {
  const router = useRouter();
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [demoRecords, setDemoRecords] = useState(null);
  const [publicRecords, setPublicRecords] = useState(null);

  useEffect(() => {
    const url = "https://czzjtalokuaysrytqwlg.supabase.co/rest/v1/portfolio_demo_records?select=id&project_slug=eq.groundvault";
    const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;
    if (!key) return;
    fetch(url, { headers: { apikey: key, Authorization: `Bearer ${key}` } })
      .then((response) => (response.ok ? response.json() : []))
      .then((rows) => setDemoRecords(rows.length))
      .catch(() => setDemoRecords(0));
    const publicUrl = "https://czzjtalokuaysrytqwlg.supabase.co/rest/v1/portfolio_public_data?select=id";
    fetch(publicUrl, { headers: { apikey: key, Authorization: `Bearer ${key}` } })
      .then((response) => (response.ok ? response.json() : []))
      .then((rows) => setPublicRecords(rows.length))
      .catch(() => setPublicRecords(0));
  }, []);

  async function login(email) {
    setBusy(email);
    setError("");
    try {
      const data = await api("/auth/demo-login", { method: "POST", json: { email } });
      saveSession({ token: text(data.access_token), user: data.user });
      router.push("/documentos");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Não foi possível iniciar sessão.");
      setBusy("");
    }
  }

  return (
    <section>
      <h1>Escolha uma persona</h1>
      <p className="muted">
        Demonstração com documentos sintéticos. Cada persona tem tenant, grupos e papel próprios, e o
        servidor aplica-os antes de qualquer texto chegar ao modelo.
      </p>
      {demoRecords !== null ? <p className="muted">Supabase: {demoRecords} registos sintéticos carregados para a demo.</p> : null}
      {publicRecords !== null ? <p className="muted">Dados públicos agregados: {publicRecords} indicadores com fonte registada.</p> : null}
      {error ? <p className="banner banner-warn" role="alert">{error}</p> : null}
      <div className="grid">
        {PERSONAS.map((persona) => (
          <article className="card" key={persona.email}>
            <h2>{persona.label}</h2>
            <p className="muted">{persona.note}</p>
            <button type="button" disabled={busy !== ""} onClick={() => login(persona.email)}>
              {busy === persona.email ? "A entrar…" : "Entrar"}
            </button>
          </article>
        ))}
      </div>
    </section>
  );
}
