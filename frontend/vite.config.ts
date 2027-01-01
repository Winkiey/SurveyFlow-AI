import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
// GitHub Pages demo build (VITE_PAGES_DEMO=1) is served from the repo subpath;
// local/full-stack builds keep the root base.
const pagesDemo = (globalThis as any).process?.env?.VITE_PAGES_DEMO === '1';
export default defineConfig({
  base: pagesDemo ? '/SurveyFlow-AI/' : '/',
  plugins: [react()],
  server: { port: 3000, host: '0.0.0.0', proxy: { '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true } } },
  preview: { port: 3000, host: '0.0.0.0' },
  test: { environment: 'jsdom', globals: true },
});
