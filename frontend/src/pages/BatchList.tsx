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

  useEffect(() => {
    api.get('/batches/').then((res) => setBatches(res.data));
  }, []);

  return (
    <div>
      <h1>导入批次列表</h1>
      <Link to="/import">新建导入</Link>
      <Link to="/">返回首页</Link>
      {batches.length === 0 ? (
        <p>暂无批次，请先导入文书。</p>
      ) : (
        <table>
          <thead>
            <tr>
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
      )}
    </div>
  );
}
