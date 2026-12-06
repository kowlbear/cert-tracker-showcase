import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

// globals: false 이므로 테스트 사이 정리를 직접 등록한다.
afterEach(() => cleanup())
