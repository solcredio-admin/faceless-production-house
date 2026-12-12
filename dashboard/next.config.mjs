// Security headers on every response (the dashboard is also served publicly at review.solcredio.net).
const security = [
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "same-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=()" },
  { key: "Strict-Transport-Security", value: "max-age=31536000; includeSubDomains" },
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
];

export default {
  output: "standalone",
  poweredByHeader: false,
  async redirects() {
    return [...["/inbox", "/niches", "/reports"].map((source) => ({ source, destination: "/portfolio", permanent: false })),
      { source: "/topics", destination: "/review?status=topics", permanent: false }];
  },
  async headers() {
    return [{ source: "/:path*", headers: security }];
  },
};
