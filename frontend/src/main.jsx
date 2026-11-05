// Ponto de entrada do front: monta o <App /> na div #root do index.html.

import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.jsx'

// StrictMode roda efeitos 2x em dev, pra pegar efeito mal limpo
createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
