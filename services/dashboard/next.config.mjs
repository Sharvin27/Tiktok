/** Static export: Caddy serves the files and proxies /api and /ws to the API. */
const nextConfig = {
  output: "export",
  images: { unoptimized: true },
  reactStrictMode: true,
  poweredByHeader: false,
};

export default nextConfig;
