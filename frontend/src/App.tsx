import { BrowserRouter, Routes, Route } from 'react-router-dom';
import Home from './pages/Home';
import BatchList from './pages/BatchList';
import BatchDetail from './pages/BatchDetail';
import Import from './pages/Import';
import DocumentDetail from './pages/DocumentDetail';
import Dashboard from './pages/Dashboard';
import Export from './pages/Export';

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/batches" element={<BatchList />} />
        <Route path="/batches/:id" element={<BatchDetail />} />
        <Route path="/import" element={<Import />} />
        <Route path="/documents/:id" element={<DocumentDetail />} />
        <Route path="/dashboard" element={<Dashboard />} />
        <Route path="/dashboard/:batchId" element={<Dashboard />} />
        <Route path="/export" element={<Export />} />
      </Routes>
    </BrowserRouter>
  );
}
