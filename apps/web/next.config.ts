import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Keep Next.js from inferring a parent/home directory from unrelated lockfiles.
  turbopack: { root: __dirname },
};

export default nextConfig;
