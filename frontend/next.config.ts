import type { NextConfig } from "next";

// Set only when building for a server (frontend/Dockerfile). The site then passes /api on to
// the backend, so the browser sees one address and sends the SameSite=Lax login cookie.
const backendUrl = process.env.BACKEND_URL;

const nextConfig: NextConfig = {
  // Allow the backend URL to be configured via environment variable.
  // In development this is typically http://localhost:8000.
  env: {
    NEXT_PUBLIC_API_URL: process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000",
  },
  ...(backendUrl && {
    output: "standalone",
    experimental: {
      // Building a part model may take PART_MODEL_TIMEOUT_S (180 s); the default here is 30 s.
      proxyTimeout: 240_000,
      // Above the backend's MAX_UPLOAD_MB (25); the default here cuts uploads at 10 MB.
      middlewareClientMaxBodySize: "30mb",
    },
    rewrites: async () => [
      { source: "/api/:path*", destination: `${backendUrl}/api/:path*` },
    ],
  }),
};

export default nextConfig;
