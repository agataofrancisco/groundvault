// Valores vindos da API nunca são tratados como strings sem conversão explícita.
export function text(value) {
  return String(value ?? "");
}

export function list(value) {
  return Array.isArray(value) ? value : [];
}

export function score(value) {
  const number = Number(value);
  return Number.isFinite(number) ? number.toFixed(3) : "—";
}
