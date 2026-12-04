// NEXT_PUBLIC_API_URL is written into the pages at build time. Without it
// they fall back to http://localhost:8000 (lib/api.ts), which on a server
// means every visitor's browser calls their own machine and nothing loads.
// Render sets RENDER on its builds, so a deploy missing it fails here instead.
if (process.env.RENDER && !process.env.NEXT_PUBLIC_API_URL) {
  throw new Error("Set NEXT_PUBLIC_API_URL to the API's public URL (see render.yaml) and redeploy.");
}

/** @type {import('next').NextConfig} */
module.exports = { reactStrictMode: true };
