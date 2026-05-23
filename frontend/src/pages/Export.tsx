import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import api from '../api/client';

interface BatchInfo {
  batch_id: number;
  batch_name: string;
}

export default function Export() {
  const [batches, setBatches] = useState<BatchInfo[]>([]);
  const [selectedBatches, setSelectedBatches] = useState<string>('');
  const [correctionStatus, setCorrectionStatus] = useState('exclude_excluded');
  const [downloading, setDownloading] = useState<string>('');
  const [statusMsg, setStatusMsg] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  useEffect(() => {
    api.get('/statistics/filter-values').then((res) => setBatches(res.data.batches || []));
  }, []);

  const showStatus = (type: 'success' | 'error', text: string) => {
    setStatusMsg({ type, text });
    if (type === 'success') setTimeout(() => setStatusMsg(null), 4000);
  };

  const handleDownload = async (format: string) => {
    setDownloading(format);
    setStatusMsg(null);
    try {
      const params = new URLSearchParams();
      if (selectedBatches) params.append('batch_ids', selectedBatches);
      if (correctionStatus && format !== 'stats') params.append('correction_status', correctionStatus);

      const url = `/api/export/${format}?${params.toString()}`;
      const response = await api.get(url, { responseType: format === 'csv' ? 'text' : 'blob' });

      const extMap: Record<string, string> = {
        'excel/field-data': 'xlsx',
        'excel/stats': 'xlsx',
        'csv': 'csv',
        'word-report': 'docx',
        'pdf-report': 'pdf',
      };
      const ext = extMap[format] || 'bin';
      const filename = `export_${format.replace('/', '_')}_${new Date().toISOString().slice(0, 10)}.${ext}`;

      let blob: Blob;
      if (format === 'csv') {
        blob = new Blob(['﻿' + (response.data as string)], { type: 'text/csv;charset=utf-8' });
      } else {
        blob = response.data as Blob;
      }

      const href = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = href;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(href);
      showStatus('success', `导出成功: ${filename}`);
    } catch {
      showStatus('error', '导出失败，请检查网络连接后重试');
    } finally {
      setDownloading('');
    }
  };

  const exportItems = [
    { key: 'excel/field-data', label: '原始字段数据 Excel', desc: '每份文书一行，包含全部提取字段' },
    { key: 'excel/stats', label: '统计结果 Excel', desc: '各预设统计表的数量和占比' },
    { key: 'csv', label: 'CSV 数据', desc: '原始字段数据 CSV 格式' },
    { key: 'word-report', label: 'Word 分析报告', desc: '含数据范围、统计图表、字段说明' },
    { key: 'pdf-report', label: 'PDF 分析报告', desc: '与 Word 报告相同内容的 PDF 版' },
  ];

  return (
    <div>
      <h1>数据导出</h1>
      <p><Link to="/">返回首页</Link></p>

      <div style={{ border: '1px solid #ccc', padding: 15, margin: '10px 0', background: '#fafafa', maxWidth: 600 }}>
        <h3>导出设置</h3>
        <div style={{ marginBottom: 8 }}>
          <label><strong>选择批次: </strong></label>
          <select value={selectedBatches} onChange={(e) => setSelectedBatches(e.target.value)}>
            <option value="">全部批次</option>
            {batches.map((b) => (
              <option key={b.batch_id} value={String(b.batch_id)}>{b.batch_name}</option>
            ))}
          </select>
          <span style={{ color: '#888', fontSize: '0.85em', marginLeft: 8 }}>可多选（逗号分隔ID）</span>
        </div>
        <div style={{ marginBottom: 8 }}>
          <label><strong>校对状态: </strong></label>
          <select value={correctionStatus} onChange={(e) => setCorrectionStatus(e.target.value)}>
            <option value="exclude_excluded">排除已排除文书</option>
            <option value="">全部（含已排除）</option>
          </select>
        </div>
      </div>

      {statusMsg && (
        <div style={{
          padding: '10px 16px', margin: '10px 0', maxWidth: 600,
          background: statusMsg.type === 'success' ? '#e8f5e9' : '#ffebee',
          border: `1px solid ${statusMsg.type === 'success' ? '#4caf50' : '#f44336'}`,
          color: statusMsg.type === 'success' ? '#2e7d32' : '#c62828',
          borderRadius: 4,
          display: 'flex', justifyContent: 'space-between', alignItems: 'center',
        }}>
          <span>{statusMsg.type === 'success' ? '✓ ' : '✗ '}{statusMsg.text}</span>
          <button onClick={() => setStatusMsg(null)} style={{
            background: 'none', border: 'none', cursor: 'pointer',
            fontSize: '1.2em', color: 'inherit', padding: '0 4px',
          }}>×</button>
        </div>
      )}

      <h3>选择导出内容</h3>
      <table style={{ border: '1px solid #ccc', borderCollapse: 'collapse' }}>
        <thead>
          <tr style={{ background: '#f0f0f0' }}>
            <th style={{ padding: 8, border: '1px solid #ccc' }}>导出内容</th>
            <th style={{ padding: 8, border: '1px solid #ccc' }}>说明</th>
            <th style={{ padding: 8, border: '1px solid #ccc' }}>下载</th>
          </tr>
        </thead>
        <tbody>
          {exportItems.map((item) => (
            <tr key={item.key}>
              <td style={{ padding: 8, border: '1px solid #ccc' }}><strong>{item.label}</strong></td>
              <td style={{ padding: 8, border: '1px solid #ccc' }}>{item.desc}</td>
              <td style={{ padding: 8, border: '1px solid #ccc' }}>
                <button onClick={() => handleDownload(item.key)} disabled={downloading !== ''}>
                  {downloading === item.key ? '下载中...' : '下载'}
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
