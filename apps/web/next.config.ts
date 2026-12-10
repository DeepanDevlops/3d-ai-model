import type { NextConfig } from "next";

// The browser calls /api/* on the web origin; Next forwards it to the API, so the session
// cookie is first-party. API_BASE_URL is read at build/start time (server-side only).
const apiBaseUrl = process.env.API_BASE_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiBaseUrl}/api/:path*` }];
  },
};

export default nextConfig;
