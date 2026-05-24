import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import api from '../api/client';

interface Batch {
  batch_id: number;
  batch_name: string;
  source_platform: string;
  imported_at: string;
  total_files: number;
  success_count: number;
  failed_count: number;
}

export default function BatchList() {
  const [batches, setBatches] = useState<Batch[]>([]);
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
  const [deleting, setDeleting] = useState(false);

  const fetchBatches = () => {
    api.get('/batches/').then((res) => {
      setBatches(res.data);
      setSelectedIds(new Set());
    });
  };

  useEffect(() => {
    fetchBatches();
  }, []);

  const toggleOne = (id: number) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  };

  const toggleAll = () => {
    if (selectedIds.size === batches.length) {
      setSelectedIds(new Set());
    } else {
      setSelectedIds(new Set(batches.map((b) => b.batch_id)));
    }
  };

  const handleBulkDelete = async () => {
    if (selectedIds.size === 0) return;
    if (!confirm(`确定删除选中的 ${selectedIds.size} 个批次吗？此操作不可撤销。`)) return;
    setDeleting(true);
    let failed = 0;
    for (const id of selectedIds) {
      try {
        await api.delete(`/batches/${id}`);
      } catch {
        failed++;
      }
    }
    setDeleting(false);
    if (failed > 0) {
      alert(`${failed} 个批次删除失败`);
    }
    fetchBatches();
  };

  return (
    <div>
      <h1>导入批次列表</h1>
      <div style={{ display: 'flex', gap: 12, marginBottom: 10 }}>
        <Link to="/import" style={{ textDecoration: 'none', padding: '4px 12px', border: '1px solid #1a6fc4', borderRadius: 4, color: '#1a6fc4', fontSize: '0.95em' }}>新建导入</Link>
        <Link to="/" style={{ textDecoration: 'none', padding: '4px 12px', border: '1px solid #888', borderRadius: 4, color: '#555', fontSize: '0.95em' }}>返回首页</Link>
      </div>

      {batches.length === 0 ? (
        <p>暂无批次，请先导入文书。</p>
      ) : (
        <>
          <div style={{ margin: '10px 0' }}>
            <button
              onClick={handleBulkDelete}
              disabled={selectedIds.size === 0 || deleting}
            >
              {deleting ? '删除中...' : `删除选中批次 (${selectedIds.size})`}
            </button>
          </div>
          <table border={1} cellPadding={4}>
            <thead>
              <tr>
                <th>
                  <input
                    type="checkbox"
                    checked={selectedIds.size === batches.length && batches.length > 0}
                    onChange={toggleAll}
                  />
                </th>
                <th>批次名称</th>
                <th>来源</th>
                <th>导入时间</th>
                <th>总数</th>
                <th>成功</th>
                <th>失败</th>
              </tr>
            </thead>
            <tbody>
              {batches.map((b) => (
                <tr key={b.batch_id}>
                  <td>
                    <input
                      type="checkbox"
                      checked={selectedIds.has(b.batch_id)}
                      onChange={() => toggleOne(b.batch_id)}
                    />
                  </td>
                  <td><Link to={`/batches/${b.batch_id}`}>{b.batch_name}</Link></td>
                  <td>{b.source_platform}</td>
                  <td>{b.imported_at ? new Date(b.imported_at).toLocaleString() : '-'}</td>
                  <td>{b.total_files}</td>
                  <td>{b.success_count}</td>
                  <td>{b.failed_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </div>
  );
}
