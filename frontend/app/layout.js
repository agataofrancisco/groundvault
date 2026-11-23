import "./globals.css";

export const metadata = {
  title: "GroundVault",
  description: "Demonstração de RAG com controlo de acesso. Dados sintéticos.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="pt-PT">
      <body>{children}</body>
    </html>
  );
}
