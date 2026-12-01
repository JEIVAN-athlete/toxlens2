import { fileURLToPath, URL } from 'node:url';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  server: {
    port: 5173,
    proxy: {
      // The frontend calls a relative /api path, so no base URL is baked into
      // the bundle and a deployment change needs no rebuild.
      '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true },
    },
  },
  build: {
    outDir: 'dist',
    sourcemap: true,
    target: 'es2020',
    rollupOptions: {
      output: {
        // The graph and charting libraries are only needed once an assessment is
        // open, so they are split out of the initial download.
        manualChunks: {
          react: ['react', 'react-dom', 'react-router-dom'],
          graph: ['reactflow'],
          charts: ['recharts'],
          query: ['@tanstack/react-query'],
        },
      },
    },
  },
});
