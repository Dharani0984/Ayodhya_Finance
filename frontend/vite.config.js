import { defineConfig } from 'vitest/config';

export default defineConfig({
  server: { proxy: { '/api': process.env.VITE_API_PROXY_TARGET || 'http://127.0.0.1:8000' } },
  test: { environment: 'jsdom', setupFiles: ['./src/admin/testSetup.js'], include: ['src/**/*.test.{js,jsx}'] },
});
