import { Link } from 'react-router-dom';

const cards = [
  {
    to: '/batches',
    title: '导入批次管理',
    desc: '查看、筛选、删除和管理历史导入批次。',
  },
  {
    to: '/import',
    title: '新建导入',
    desc: '创建新批次并导入 PDF、Word、TXT、Markdown 等文书。',
  },
  {
    to: '/dashboard',
    title: '统计看板',
    desc: '查看案件年份、地区、中止原因、程序阶段等统计图表。',
  },
  {
    to: '/export',
    title: '数据导出',
    desc: '导出原始字段数据、统计结果、图表和报告。',
  },
];

export default function Home() {
  return (
    <div style={{ maxWidth: 640, margin: '40px auto', padding: '0 20px' }}>
      <h1 style={{ fontSize: '1.8em', marginBottom: 4 }}>民事诉讼中止制度分析工具</h1>
      <p style={{ color: '#666', fontSize: '1em', marginTop: 0, marginBottom: 32 }}>
        用于批量导入、结构化提取、校对与统计分析民事诉讼中止相关文书。
      </p>

      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
        {cards.map((c) => (
          <Link
            key={c.to}
            to={c.to}
            style={{
              display: 'block',
              padding: '20px 16px',
              border: '1px solid #ddd',
              borderRadius: 8,
              textDecoration: 'none',
              color: '#333',
              background: '#fafafa',
              transition: 'box-shadow 0.15s',
            }}
            onMouseEnter={(e) => { (e.currentTarget as HTMLAnchorElement).style.boxShadow = '0 2px 8px rgba(0,0,0,0.1)'; }}
            onMouseLeave={(e) => { (e.currentTarget as HTMLAnchorElement).style.boxShadow = ''; }}
          >
            <h3 style={{ margin: '0 0 6px', fontSize: '1.1em', color: '#1a6fc4' }}>{c.title}</h3>
            <p style={{ margin: 0, fontSize: '0.9em', color: '#666' }}>{c.desc}</p>
          </Link>
        ))}
      </div>
    </div>
  );
}
