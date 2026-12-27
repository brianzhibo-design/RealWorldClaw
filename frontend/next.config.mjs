/**
 * Sections of the earlier community site. The pages stay in the repository for the record; the live site
 * sends them to the homepage. Temporary (307) redirects, so browsers do not cache them and removing an
 * entry here restores the section. /docs, /privacy and /terms are deliberately not listed.
 */
const RETIRED_SECTIONS = [
  "agents",
  "auth",
  "community",
  "dashboard",
  "devices",
  "maker-orders",
  "makers",
  "map",
  "nodes",
  "orders",
  "profile",
  "proof",
  "register-node",
  "search",
  "settings",
  "spaces",
];

/** @type {import('next').NextConfig} */
const nextConfig = {
  images: {
    unoptimized: true,
  },
  async rewrites() {
    return process.env.NODE_ENV === "development"
      ? [
          {
            source: "/api/:path*",
            destination: "http://localhost:8000/api/:path*",
          },
        ]
      : [];
  },
  async redirects() {
    return RETIRED_SECTIONS.flatMap((section) => [
      { source: `/${section}`, destination: "/", permanent: false },
      { source: `/${section}/:path*`, destination: "/", permanent: false },
    ]);
  },
};

export default nextConfig;
