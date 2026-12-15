import type { NextConfig } from "next";

const config: NextConfig = {
  turbopack: { root: process.cwd() },
  devIndicators: false,
  poweredByHeader: false,
  async headers() {
    return [{
      source: '/skill.md',
      headers: [{ key: 'Content-Type', value: 'text/markdown; charset=utf-8' }],
    }];
  },
};

export default config;
