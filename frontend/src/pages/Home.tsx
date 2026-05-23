import { Link } from 'react-router-dom';

export default function Home() {
  return (
    <div>
      <h1>诉讼中止裁定书分析工具</h1>
      <nav>
        <ul>
          <li><Link to="/batches">导入批次管理</Link></li>
          <li><Link to="/import">新建导入</Link></li>
          <li><Link to="/dashboard">统计看板</Link></li>
          <li><Link to="/export">数据导出</Link></li>
        </ul>
      </nav>
    </div>
  );
}
