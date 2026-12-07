import "./globals.css";

export const metadata = {
  title: "GroundVault",
  description: "Demonstração de RAG com controlo de acesso. Dados sintéticos.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="pt-PT">
      <body>
        {children}
        <footer className="portfolio-note">
          <strong>Demo de portfólio · deploy gratuito</strong>
          <span>Interface com dados sintéticos; persistência e serviços pesados ficam desligados nesta demo.</span>
          <span>Build frontend: <b>PASS</b> · testes automatizados: disponíveis no repositório.</span>
          <a href="https://groundvault-portfolio.vercel.app" target="_blank" rel="noreferrer">Demo</a>
          <a href="https://github.com/agataofrancisco/groundvault" target="_blank" rel="noreferrer">Código e testes</a>
        </footer>
      </body>
    </html>
  );
}
