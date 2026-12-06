import type { NextConfig } from "next";

// Static export: `next build` writes plain HTML/CSS/JS to out/. No server, database, model or API key at runtime.
// Cache Components and Partial Prefetching are not supported with static exports (node_modules/next/dist/docs/
// app/guides/static-exports.md), so they are off.
const nextConfig: NextConfig = {
  output: "export",
  trailingSlash: true, // /architecture/ -> out/architecture/index.html: works on any static host
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
