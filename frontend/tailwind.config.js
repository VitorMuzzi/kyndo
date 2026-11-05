// Configuração do Tailwind (onde procurar as classes). Obs.: no Tailwind 4 ele
// acha as classes sozinho e só lê este arquivo se o CSS tiver @config — hoje não tem.
/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {},
  },
  plugins: [],
}