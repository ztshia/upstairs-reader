import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath, URL } from 'node:url'

export default defineConfig({
  plugins: [vue({
    // /static 下的图片由 Flask 提供，不应被 Vite 当作前端模块解析。
    template: { transformAssetUrls: { includeAbsolute: false } },
  })],
  base: '/static/vue/',
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:5321',
      '/static': {
        target: 'http://127.0.0.1:5321',
        bypass(req) {
          if (req.url?.startsWith('/static/vue/')) return req.url
        },
      },
    },
  },
  build: {
    outDir: '../static/vue',
    emptyOutDir: true,
    manifest: true,
    rollupOptions: {
      input: fileURLToPath(new URL('./src/main.js', import.meta.url)),
      output: {
        entryFileNames: 'assets/[name]-[hash].js',
        chunkFileNames: 'assets/[name]-[hash].js',
        assetFileNames: 'assets/[name]-[hash][extname]',
      },
    },
  },
})
