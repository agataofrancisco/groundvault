"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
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
