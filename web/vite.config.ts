import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// The built app is served by the FastAPI server at /v2 (see server.py). In development,
// `npm run dev` proxies /api to a running FieldLedger server (default: the demo copy on 8785).
export default defineConfig({
  base: '/v2/',
  plugins: [react()],
  build: { outDir: '../static/v2', emptyOutDir: true, chunkSizeWarningLimit: 600 },
  server: { port: 5173, proxy: { '/api': process.env.FIELDLEDGER_API || 'http://127.0.0.1:8785' } },
});
