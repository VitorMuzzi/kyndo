// Configuração do ESLint (npm run lint): regras recomendadas de JS, de hooks
// do React e do react-refresh do Vite, pra todos os .js/.jsx (menos o dist).
import js from '@eslint/js'
import globals from 'globals'
import reactHooks from 'eslint-plugin-react-hooks'
import reactRefresh from 'eslint-plugin-react-refresh'
import { defineConfig, globalIgnores } from 'eslint/config'

export default defineConfig([
  globalIgnores(['dist']),  // build gerado, não precisa checar
  {
    files: ['**/*.{js,jsx}'],
    extends: [
      js.configs.recommended,
      reactHooks.configs.flat.recommended,
      reactRefresh.configs.vite,
    ],
    languageOptions: {
      globals: globals.browser,  // window, document etc. são conhecidos
      parserOptions: { ecmaFeatures: { jsx: true } },
    },
  },
])
