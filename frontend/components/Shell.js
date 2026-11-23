"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import ErrorBoundary from "./ErrorBoundary";
import { clearSession, loadSession } from "../lib/session";
import { text } from "../lib/text";

// Mostra a navegação e controla o acesso: sem sessão, a página não chega a pedir dados.
export default function Shell({ children }) {
  const router = useRouter();
  const pathname = usePathname();
  const [session, setSession] = useState(undefined); // undefined = ainda a ler

  useEffect(() => {
    const current = loadSession();
    setSession(current);
    if (!current && pathname !== "/") router.replace("/");
  }, [pathname, router]);

  function logout() {
    clearSession();
    setSession(null);
    router.push("/");
  }

  return (
    <>
      <header className="topbar">
        <Link href="/" className="brand">GroundVault</Link>
        {session ? (
          <nav aria-label="Principal">
            <Link href="/documentos">Documentos</Link>
            <Link href="/chat">Perguntas</Link>
            <Link href="/comparador">Comparador</Link>
          </nav>
        ) : null}
        {session ? (
          <div className="who">
            <span>
              {text(session.user?.sub)} · {text(session.user?.tenant_id)} · {text(session.user?.role)}
            </span>
            <button type="button" onClick={logout}>Sair</button>
          </div>
        ) : null}
      </header>
      <main>
        <ErrorBoundary>{session === undefined ? null : children(session)}</ErrorBoundary>
      </main>
    </>
  );
}
