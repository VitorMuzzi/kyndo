// Configuração do Vite (servidor de desenvolvimento e build do frontend React).
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    host: true,   // escuta na rede toda, pra abrir de outros PCs/celular
    port: 5176,   // porta do front (iniciar.bat/parar.bat usam a mesma)
  }
})