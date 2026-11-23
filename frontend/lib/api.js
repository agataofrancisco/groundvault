// Cliente da API. Todas as chamadas passam por /api (reencaminhado pelo Next para o backend).
const BASE = "/api";

export class ApiError extends Error {
  constructor(status, code, message, details = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export async function api(path, { method = "GET", token, json, form } = {}) {
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  let body;
  if (json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(json);
  } else if (form !== undefined) {
    body = form; // o browser define o Content-Type com a fronteira do multipart
  }

  let response;
  try {
    response = await fetch(`${BASE}${path}`, { method, headers, body, cache: "no-store" });
  } catch {
    throw new ApiError(0, "network_error", "Não foi possível contactar o servidor.");
  }
  if (response.status === 204) return null;

  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }
  if (!response.ok) {
    const code = String(data?.error ?? "http_error");
    const message = String(data?.message ?? "O pedido não foi concluído.");
    const { error, message: _ignored, ...details } = data ?? {};
    throw new ApiError(response.status, code, message, details);
  }
  return data;
}
