import { defineConfig } from 'vitest/config';

export default defineConfig({
    test: {
        environment: 'node',
        include: ['src/**/*.test.ts'],
        globals: false,
        // client.ts falls back to window, which node does not have
        env: { VITE_API_URL: 'http://localhost:8000/api/v1' },
    },
});
