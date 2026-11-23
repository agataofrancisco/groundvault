// Sessão demo guardada em sessionStorage (só neste separador). Nunca em localStorage.
const KEY = "gv_session";

export function saveSession(session) {
  try {
    sessionStorage.setItem(KEY, JSON.stringify(session));
  } catch {
    // Armazenamento indisponível: a sessão fica só na memória da página.
  }
}

export function loadSession() {
  try {
    const raw = sessionStorage.getItem(KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function clearSession() {
  try {
    sessionStorage.removeItem(KEY);
  } catch {
    // nada a fazer
  }
}
