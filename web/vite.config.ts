import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

// 개발 서버 전용 프록시. 빌드 산출물에는 API 주소가 들어가지 않는다.
// 운영(컨테이너)에서는 nginx가 /api를 API_BASE_URL로 넘긴다.
const devApiTarget = process.env.DEV_API_PROXY_TARGET ?? 'http://localhost:8000'

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': { target: devApiTarget, changeOrigin: true },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test-setup.ts'],
    globals: false,
  },
})
