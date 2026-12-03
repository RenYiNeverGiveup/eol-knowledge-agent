import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath, URL } from 'node:url'

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url))
    }
  },
  server: {
    port: 5173,
    proxy: {
      // 开发模式把 /agent, /kb, /internal, /health 全部代理到 FastAPI
      '/agent': { target: 'http://localhost:18091', changeOrigin: true },
      '/kb': { target: 'http://localhost:18091', changeOrigin: true },
      '/internal': { target: 'http://localhost:18091', changeOrigin: true },
      '/health': { target: 'http://localhost:18091', changeOrigin: true }
    }
  },
  build: {
    outDir: 'dist',
    sourcemap: false,
    chunkSizeWarningLimit: 1500,
    rollupOptions: {
      output: {
        manualChunks: {
          vendor: ['vue', 'pinia', 'axios'],
          element: ['element-plus'],
          markdown: ['markdown-it', 'highlight.js', 'katex']
        }
      }
    }
  }
})