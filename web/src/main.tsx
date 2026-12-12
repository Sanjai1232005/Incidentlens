import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, createHashRouter, Link, RouterProvider } from 'react-router'

import Layout from './components/Layout'
import './index.css'
import Incidents from './pages/Incidents'
import Investigation from './pages/Investigation'
import Investigations from './pages/Investigations'
import RecordingPage from './pages/RecordingPage'
import Recordings from './pages/Recordings'
import Results from './pages/Results'
import { STATIC_SITE } from './staticFile'

function NotFound() {
  return (
    <p className="text-sm text-slate-600">
      Page not found. <Link to="/" className="text-indigo-700 hover:underline">Back to start</Link>
    </p>
  )
}

// The static site may be served straight from a bucket, which knows only real files, so its
// routes live after the "#" (index.html#/recordings) and survive a page refresh.
const router = (STATIC_SITE ? createHashRouter : createBrowserRouter)([
  {
    element: <Layout />,
    children: [
      ...(STATIC_SITE
        ? [{ path: '/', element: <Recordings /> }]
        : [
            { path: '/', element: <Incidents /> },
            { path: '/investigations', element: <Investigations /> },
            { path: '/investigations/:runId', element: <Investigation /> },
          ]),
      { path: '/recordings', element: <Recordings /> },
      { path: '/recordings/:id', element: <RecordingPage /> },
      { path: '/results', element: <Results /> },
      { path: '*', element: <NotFound /> },
    ],
  },
])

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
)
