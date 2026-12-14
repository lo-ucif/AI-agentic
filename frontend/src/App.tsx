import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AppLayout } from './components/layout/AppLayout'
import { AnalysisDetails } from './pages/AnalysisDetails'
import { Dashboard } from './pages/Dashboard'
import { History } from './pages/History'
import { NewAnalysis } from './pages/NewAnalysis'

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<AppLayout />}>
          <Route path="/" element={<Dashboard />} />
          <Route path="/analyze" element={<NewAnalysis />} />
          <Route path="/analyses/:analysisId" element={<AnalysisDetails />} />
          <Route path="/history" element={<History />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  )
}
