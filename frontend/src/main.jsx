import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import BookaroundApp from './BookaroundApp.jsx'

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <BookaroundApp />
  </StrictMode>,
)
