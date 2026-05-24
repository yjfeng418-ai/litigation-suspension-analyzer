import { useEffect, useState } from 'react';
import { useParams, Link } from 'react-router-dom';
import api from '../api/client';

interface Batch {
  batch_id: number;
  batch_name: string;
  source_platform: string;
  search_keywords: string;
  imported_at: string;
  total_files: number;
  success_count: number;
  failed_count: number;
  duplicate_count: number;
  excluded_count: number;
  notes: string;
  deleted_at: string | null;
}

interface DocSummary {
  document_id: number;
  file_name: string;
  file_type: string;
  file_size: number;
  import_status: string;
  created_at: string | null;
  case_number: string | null;
  court_name: string | null;
  court_region: string | null;
  decision_year: number | null;
  document_type: string | null;
  procedure_stage: string | null;
  correction_status: string;
}

const STATUS_OPTIONS = ['全部', '未校对', '已修改', '存疑', '排除'];

const STATUS_COLORS: Record<string, string> = {
  '未校对': '#888',
  '已修改': '#4a4',
  '存疑': '#e90',
  '排除': '#c00',
};

export default function BatchDetail() {
  const { id } = useParams<{ id: string }>();
  const [batch, setBatch] = useState<Batch | null>(null);
  const [documents, setDocuments] = useState<DocSummary[]>([]);
  const [statusFilter, setStatusFilter] = useState('全部');

  const fetchData = () => {
    if (!id) return;
    api.get(`/batches/${id}`).then((res) => setBatch(res.data));
    const params = statusFilter && statusFilter !== '全部' ? { status: statusFilter } : {};
    api.get(`/batches/${id}/documents`, { params }).then((res) => setDocuments(res.data));
  };

  useEffect(() => {
    fetchData();
    const interval = setInterval(fetchData, 3000);
    return () => clearInterval(interval);
  }, [id, statusFilter]);

  const handleDelete = async () => {
    if (!id) return;
    if (!confirm('确定删除此批次及其所有文件？')) return;
    await api.delete(`/batches/${id}`);
    window.location.href = '/batches';
  };

  if (!batch) return <p>加载中...</p>;

  if (batch.deleted_at) {
    return (
      <div>
        <h1>{batch.batch_name}</h1>
        <p style={{ color: '#c00', fontWeight: 'bold' }}>此批次已被删除</p>
        <p>删除时间: {new Date(batch.deleted_at).toLocaleString()}</p>
        <Link to="/batches">返回批次列表</Link>
      </div>
    );
  }

  const counts: Record<string, number> = { '未校对': 0, '已修改': 0, '存疑': 0, '排除': 0 };
  documents.forEach((d) => { counts[d.correction_status] = (counts[d.correction_status] || 0) + 1; });

  return (
    <div>
      <h1>{batch.batch_name}</h1>
      <div>
        <p>批次ID: {batch.batch_id} | 来源: {batch.source_platform || '-'} | 导入时间: {batch.imported_at ? new Date(batch.imported_at).toLocaleString() : '-'}</p>
        <p>关键词: {batch.search_keywords || '-'} | 备注: {batch.notes || '-'}</p>
      </div>

      <div style={{ border: '1px solid #ccc', padding: 10, margin: '10px 0' }}>
        <h3>导入统计</h3>
        <table>
          <tbody>
            <tr><td>文件总数</td><td>{batch.total_files}</td><td>成功</td><td>{batch.success_count}</td><td>失败</td><td>{batch.failed_count}</td><td>重复</td><td>{batch.duplicate_count}</td></tr>
          </tbody>
        </table>
      </div>

      <div style={{ border: '1px solid #ccc', padding: 10, margin: '10px 0' }}>
        <h3>校对统计</h3>
        <table>
          <tbody>
            <tr>
              {STATUS_OPTIONS.filter(s => s !== '全部').map(s => (
                <td key={s} style={{ padding: '4px 12px' }}>
                  <span style={{ color: STATUS_COLORS[s] || '#888', fontWeight: 'bold' }}>{s}</span>: {counts[s] || 0}
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </div>

      <div style={{ margin: '10px 0' }}>
        <label><strong>筛选校对状态: </strong></label>
        <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
          {STATUS_OPTIONS.map(s => (
            <option key={s} value={s}>{s}</option>
          ))}
        </select>
      </div>

      <h3>文件列表 ({documents.length})</h3>
      {documents.length === 0 ? (
        <p>暂无文件（当前筛选条件下）</p>
      ) : (
        <table border={1} cellPadding={4}>
          <thead>
            <tr>
              <th>文件名</th>
              <th>案号</th>
              <th>法院</th>
              <th>年份</th>
              <th>文书类型</th>
              <th>程序阶段</th>
              <th>导入状态</th>
              <th>校对状态</th>
            </tr>
          </thead>
          <tbody>
            {documents.map((d) => (
              <tr key={d.document_id} style={{ color: d.import_status === 'failed' ? 'red' : undefined }}>
                <td><Link to={`/documents/${d.document_id}`}>{d.file_name}</Link></td>
                <td>{d.case_number || '-'}</td>
                <td>{d.court_name || '-'}</td>
                <td>{d.decision_year || '-'}</td>
                <td>{d.document_type || '-'}</td>
                <td>{d.procedure_stage || '-'}</td>
                <td>{d.import_status}</td>
                <td>
                  <span style={{
                    color: STATUS_COLORS[d.correction_status] || '#888',
                    fontWeight: 'bold',
                  }}>
                    {d.correction_status || '未校对'}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <div style={{ marginTop: 10 }}>
        <Link to="/batches">返回列表</Link>
        <button
          onClick={async () => {
            if (!id || !confirm('将所有未校对/存疑的文书标记为已修改？')) return;
            const form = new FormData();
            form.append('status', '已修改');
            await api.put(`/batches/${id}/mark-all`, form);
            fetchData();
          }}
          style={{ marginLeft: 10, background: '#e8f5e9' }}
        >批量标记已修改</button>
        <button onClick={handleDelete} style={{ marginLeft: 10, color: 'red' }}>删除批次</button>
      </div>
    </div>
  );
}
