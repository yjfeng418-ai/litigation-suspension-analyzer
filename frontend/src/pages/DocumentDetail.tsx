import { useEffect, useState } from 'react';
import { useParams, Link } from 'react-router-dom';
import api from '../api/client';

interface CaseRecord {
  case_id: number | null;
  case_number: string | null;
  court_name: string | null;
  court_region: string | null;
  court_level: string | null;
  decision_date: string | null;
  decision_year: number | null;
  document_title: string | null;
  document_type: string | null;
  cause_of_action: string | null;
  procedure_stage: string | null;
  plaintiff_or_applicant: string | null;
  defendant_or_respondent: string | null;
  decision_result: string | null;
}

interface LegalBasis {
  legal_basis_id: number;
  original_legal_text: string | null;
  original_law_name: string | null;
  original_article_number: string | null;
  original_item_number: string | null;
  normalized_law_category: string | null;
  current_equivalent_article: string | null;
  current_equivalent_item: string | null;
  is_within_153_system: boolean | null;
  outside_153_basis_type: string | null;
  law_version: string | null;
}

interface SuspensionReason {
  primary_reason: string | null;
  primary_reason_code: string | null;
  secondary_reason: string | null;
  related_case_type: string | null;
  confidence_score: number | null;
  extraction_method: string | null;
}

interface DocTag {
  tag_name: string;
  tag_type: string;
  confidence_score: number | null;
}

interface DocDetail {
  document: {
    document_id: number;
    batch_id: number;
    file_name: string;
    file_type: string;
    file_size: number;
    original_text: string | null;
    import_status: string;
  };
  case_record: CaseRecord | null;
  legal_bases: LegalBasis[];
  suspension_reason: SuspensionReason | null;
  tags: DocTag[];
}

export default function DocumentDetail() {
  const { id } = useParams<{ id: string }>();
  const [data, setData] = useState<DocDetail | null>(null);
  const [loading, setLoading] = useState(true);

  const fetchData = () => {
    if (!id) return;
    api.get(`/batches/documents/${id}`).then((res) => {
      setData(res.data);
      setLoading(false);
    });
  };

  useEffect(() => {
    fetchData();
  }, [id]);

  const handleReExtract = async () => {
    if (!id) return;
    setLoading(true);
    await api.post(`/batches/documents/${id}/re-extract`);
    fetchData();
  };

  if (loading || !data) return <p>加载中...</p>;

  const cr = data.case_record;
  const doc = data.document;

  return (
    <div>
      <h1>文档详情</h1>
      <p>
        <Link to={`/batches/${doc?.batch_id || ''}`}>返回批次</Link>
      </p>

      <div style={{ display: 'flex', gap: 20 }}>
        {/* Left: Original Text */}
        <div style={{ flex: 1, border: '1px solid #ccc', padding: 10 }}>
          <h3>原文</h3>
          <p><strong>文件名:</strong> {doc.file_name}</p>
          <p><strong>类型:</strong> {doc.file_type} | <strong>状态:</strong> {doc.import_status}</p>
          <pre style={{ whiteSpace: 'pre-wrap', maxHeight: '70vh', overflow: 'auto', background: '#f5f5f5', padding: 8 }}>
            {doc.original_text || '(无文本)'}
          </pre>
        </div>

        {/* Right: Extracted Fields */}
        <div style={{ flex: 1, border: '1px solid #ccc', padding: 10 }}>
          <h3>提取字段</h3>
          {cr ? (
            <table>
              <tbody>
                <tr><td><strong>案号</strong></td><td>{cr.case_number || '-'}</td></tr>
                <tr><td><strong>法院</strong></td><td>{cr.court_name || '-'}</td></tr>
                <tr><td><strong>地区</strong></td><td>{cr.court_region || '-'}</td></tr>
                <tr><td><strong>层级</strong></td><td>{cr.court_level || '-'}</td></tr>
                <tr><td><strong>裁定日期</strong></td><td>{cr.decision_date || '-'}</td></tr>
                <tr><td><strong>裁定年份</strong></td><td>{cr.decision_year || '-'}</td></tr>
                <tr><td><strong>文书标题</strong></td><td>{cr.document_title || '-'}</td></tr>
                <tr><td><strong>文书类型</strong></td><td>{cr.document_type || '-'}</td></tr>
                <tr><td><strong>案由</strong></td><td>{cr.cause_of_action || '-'}</td></tr>
                <tr><td><strong>程序阶段</strong></td><td>{cr.procedure_stage || '-'}</td></tr>
                <tr><td><strong>原告/申请人</strong></td><td>{cr.plaintiff_or_applicant || '-'}</td></tr>
                <tr><td><strong>被告/被申请人</strong></td><td>{cr.defendant_or_respondent || '-'}</td></tr>
                <tr><td><strong>裁定结果</strong></td><td>{cr.decision_result || '-'}</td></tr>
              </tbody>
            </table>
          ) : (
            <p>暂无提取结果</p>
          )}

          <h3>法律依据</h3>
          {data.legal_bases.length === 0 ? (
            <p>未识别到法律依据</p>
          ) : (
            data.legal_bases.map((lb) => (
              <div key={lb.legal_basis_id} style={{ border: '1px solid #ddd', padding: 8, marginBottom: 8 }}>
                <p><strong>原文引用:</strong> {lb.original_legal_text || '-'}</p>
                <p><strong>原法律:</strong> {lb.original_law_name || '-'}</p>
                <p><strong>原条文:</strong> 第{lb.original_article_number || '?'}条 {lb.original_item_number ? `第${lb.original_item_number}项` : ''}</p>
                <p><strong>法律版本:</strong> {lb.law_version || '-'}</p>
                <p><strong>规范化:</strong> {lb.normalized_law_category || '-'}</p>
                <p><strong>现行对应:</strong> 第{lb.current_equivalent_article || '?'}条 {lb.current_equivalent_item ? `第${lb.current_equivalent_item}项` : ''}</p>
                <p><strong>是否153条体系:</strong> {lb.is_within_153_system ? '是' : '否'}</p>
                {lb.outside_153_basis_type && <p><strong>体系外类型:</strong> {lb.outside_153_basis_type}</p>}
              </div>
            ))
          )}

          {data.suspension_reason && (
            <div style={{
              border: data.suspension_reason.confidence_score && data.suspension_reason.confidence_score < 0.5
                ? '2px solid #c00' : '1px solid #6a9',
              padding: 10, marginTop: 10,
              background: data.suspension_reason.confidence_score && data.suspension_reason.confidence_score < 0.5
                ? '#fff0f0' : '#f0faf0'
            }}>
              <h3>中止原因分类
                {data.suspension_reason.confidence_score && data.suspension_reason.confidence_score < 0.5 && (
                  <span style={{ color: '#c00', marginLeft: 10 }}>⚠ 需复核</span>
                )}
              </h3>
              <p><strong>主原因:</strong> {data.suspension_reason.primary_reason || '-'}</p>
              <p><strong>代码:</strong> {data.suspension_reason.primary_reason_code || '-'}</p>
              {data.suspension_reason.related_case_type && (
                <p><strong>关联案件类型:</strong> {data.suspension_reason.related_case_type}</p>
              )}
              {data.suspension_reason.secondary_reason && (
                <p><strong>二级分类:</strong> {data.suspension_reason.secondary_reason}</p>
              )}
              <p><strong>置信度:</strong> {data.suspension_reason.confidence_score}
                {data.suspension_reason.confidence_score && data.suspension_reason.confidence_score < 0.5 && (
                  <span style={{ color: '#c00' }}>（偏低，建议人工确认）</span>
                )}
              </p>
              <p><strong>提取方式:</strong> {data.suspension_reason.extraction_method}</p>
            </div>
          )}

          {data.tags.length > 0 && (
            <div style={{ border: '1px solid #99c', padding: 10, marginTop: 10, background: '#f5f5ff' }}>
              <h3>辅助标签</h3>
              {data.tags.map((t, i) => {
                const isConflict = t.tag_name === '分类冲突待确认';
                return (
                  <span key={i} title={`置信度: ${t.confidence_score ?? '-'}`} style={{
                    display: 'inline-block',
                    background: isConflict ? '#fdd' : '#dde',
                    color: isConflict ? '#900' : '#333',
                    border: isConflict ? '1px solid #c00' : 'none',
                    padding: '2px 8px', margin: '2px',
                    borderRadius: 12, fontSize: '0.85em',
                    fontWeight: isConflict ? 'bold' : 'normal',
                  }}>{isConflict ? '⚠ ' : ''}{t.tag_name}</span>
                );
              })}
            </div>
          )}

          <button onClick={handleReExtract} style={{ marginTop: 10 }}>重新提取</button>
        </div>
      </div>
    </div>
  );
}
