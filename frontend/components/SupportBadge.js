import { text } from "../lib/text";

const LABELS = {
  supported: "suportada",
  uncertain: "incerta",
  unsupported: "não suportada",
};

export default function SupportBadge({ support }) {
  const level = text(support);
  return <span className={`badge badge-${level}`}>{LABELS[level] ?? level}</span>;
}
