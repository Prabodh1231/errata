import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  // Relative asset URLs: the site works from any GitHub Pages sub-path.
  base: './',
  plugins: [react()],
  // Keep relate.worker.ts a module worker in the build (Vite's default is iife).
  worker: { format: 'es' },
  // relate.js resolves relate_bg.wasm itself; don't pre-bundle it in dev.
  // The worker passes the ?url-imported .wasm to init() explicitly.
  optimizeDeps: { exclude: ['@relate/relate-wasm'] },
})
