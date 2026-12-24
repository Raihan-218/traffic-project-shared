// Module owner: Nitesh Sharma (Frontend, React)
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The API is proxied, so the browser only ever talks to one address.
const target = process.env.API_URL || "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": { target, ws: true } } },
  preview: { proxy: { "/api": { target, ws: true } } },
});
