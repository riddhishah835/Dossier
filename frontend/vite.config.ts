import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  build: {
    // Output into the extension folder so Chrome can load it as the popup
    outDir: '../extension/dist',
    emptyOutDir: true,
  }
})
