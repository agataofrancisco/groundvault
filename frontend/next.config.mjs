// O browser só fala com /api no mesmo origem. O Next reencaminha para o backend, por isso
// o backend não precisa de CORS e BACKEND_URL nunca chega ao bundle do browser.
const backend = process.env.BACKEND_URL ?? "http://127.0.0.1:18000";

const nextConfig = {
  reactStrictMode: true,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/:path*` }];
  },
};

export default nextConfig;
