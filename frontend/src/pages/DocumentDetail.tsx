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
  application_subject: string | null;
  correction_status: string;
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
  legal_basis_type: string | null;
  review_status: string | null;
  confidence_score: number | null;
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

interface Correction {
  correction_id: number;
  field_name: string;
  old_value: string;
  new_value: string;
  corrected_at: string | null;
  correction_note: string;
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
  corrections: Correction[];
}

const FIELD_LABELS: Record<string, string> = {
  case_number: '案号',
  court_name: '法院',
  court_region: '地区',
  court_level: '层级',
  decision_date: '裁定日期',
  decision_year: '裁定年份',
  document_title: '文书标题',
  document_type: '文书类型',
  cause_of_action: '案由',
  procedure_stage: '程序阶段',
  plaintiff_or_applicant: '原告/申请人',
  defendant_or_respondent: '被告/被申请人',
  decision_result: '裁定结果',
  application_subject: '申请主体',
};

const EDITABLE_FIELDS = Object.keys(FIELD_LABELS);

export default function DocumentDetail() {
  const { id } = useParams<{ id: string }>();
  const [data, setData] = useState<DocDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [editingField, setEditingField] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveMsg, setSaveMsg] = useState('');

  const fetchData = () => {
    if (!id) return;
    api.get(`/batches/documents/${id}`).then((res) => {
      setData(res.data);
      setEdits({});
      setLoading(false);
    });
  };

  useEffect(() => {
    fetchData();
  }, [id]);

  const startEdit = (field: string, currentValue: string | null) => {
    setEditingField(field);
    setEdits((prev) => ({ ...prev, [field]: currentValue ?? '' }));
  };

  const handleFieldChange = (field: string, value: string) => {
    setEdits((prev) => ({ ...prev, [field]: value }));
  };

  const commitEdit = () => {
    setEditingField(null);
  };

  const hasChanges = Object.entries(edits).some(([k, v]) => {
    const cr = data?.case_record;
    if (!cr) return false;
    const orig = (cr as any)[k];
    return String(orig ?? '') !== v;
  });

  const handleSave = async () => {
    if (!id) return;
    const changed: Record<string, string> = {};
    const cr = data?.case_record;
    if (!cr) return;
    for (const [k, v] of Object.entries(edits)) {
      const orig = (cr as any)[k];
      if (String(orig ?? '') !== v) {
        changed[k] = v;
      }
    }
    if (Object.keys(changed).length === 0 && !statusChange) return;

    setSaving(true);
    setSaveMsg('');
    try {
      await api.put(`/batches/documents/${id}/correct`, {
        fields: changed,
        correction_status: statusChange || (data?.case_record?.correction_status ?? '未校对'),
        correction_note: '',
      });
      setStatusChange('');
      fetchData();
      setSaveMsg('保存成功');
    } catch {
      setSaveMsg('保存失败');
    } finally {
      setSaving(false);
    }
  };

  const [statusChange, setStatusChange] = useState('');

  // Legal basis editing
  const [editingLbId, setEditingLbId] = useState<number | null>(null);
  const [lbForm, setLbForm] = useState<Record<string, string>>({});
  const [showNewLb, setShowNewLb] = useState(false);
  const [lbMsg, setLbMsg] = useState('');

  const startEditLb = (lb: LegalBasis) => {
    setEditingLbId(lb.legal_basis_id);
    setLbForm({
      original_law_name: lb.original_law_name || '',
      original_article_number: lb.original_article_number || '',
      original_item_number: lb.original_item_number || '',
      legal_basis_type: lb.legal_basis_type || 'unknown',
    });
    setLbMsg('');
  };

  const cancelEditLb = () => {
    setEditingLbId(null);
    setLbForm({});
    setShowNewLb(false);
    setLbMsg('');
  };

  const saveEditLb = async (legalBasisId: number) => {
    setLbMsg('');
    try {
      await api.put(`/batches/legal-bases/${legalBasisId}`, { ...lbForm, review_status: 'confirmed' });
      cancelEditLb();
      fetchData();
    } catch { setLbMsg('保存失败'); }
  };

  const handleConfirmLb = async (legalBasisId: number) => {
    try {
      await api.patch(`/batches/legal-bases/${legalBasisId}/confirm`);
      fetchData();
    } catch { setLbMsg('确认失败'); }
  };

  const handleDeleteLb = async (lb: LegalBasis) => {
    const desc = lb.original_law_name ? `${lb.original_law_name} 第${lb.original_article_number || '?'}条` : `第${lb.original_article_number || '?'}条`;
    if (!confirm(`确定删除"${desc}"？`)) return;
    try {
      await api.delete(`/batches/legal-bases/${lb.legal_basis_id}`);
      fetchData();
    } catch { setLbMsg('删除失败'); }
  };

  const handleCreateLb = async () => {
    if (!id) return;
    setLbMsg('');
    try {
      await api.post(`/batches/documents/${id}/legal-bases`, { ...lbForm, review_status: 'confirmed' });
      cancelEditLb();
      fetchData();
    } catch { setLbMsg('新增失败'); }
  };

  const handleStatusAction = async (newStatus: string) => {
    if (!id) return;
    setSaving(true);
    setSaveMsg('');
    try {
      const changed: Record<string, string> = {};
      for (const [k, v] of Object.entries(edits)) {
        const cr = data?.case_record;
        if (!cr) continue;
        const orig = (cr as any)[k];
        if (String(orig ?? '') !== v) changed[k] = v;
      }
      await api.put(`/batches/documents/${id}/correct`, {
        fields: changed,
        correction_status: newStatus,
        correction_note: '',
      });
      setStatusChange('');
      setEdits({});
      fetchData();
      setSaveMsg(`已标记为"${newStatus}"`);
    } catch {
      setSaveMsg('操作失败');
    } finally {
      setSaving(false);
    }
  };

  const handleReExtract = async () => {
    if (!id) return;
    const correctedCount = data?.corrections?.length || 0;
    if (correctedCount > 0) {
      const msg = `该文档已有 ${correctedCount} 条人工修改记录。\n\n重新提取将仅覆盖未修改的字段，已人工修改的字段会被保留。\n\n确定继续？`;
      if (!confirm(msg)) return;
    } else if (!confirm('重新提取将覆盖当前所有自动识别字段。确定继续？')) {
      return;
    }
    setLoading(true);
    const res = await api.post(`/batches/documents/${id}/re-extract`);
    const skipped = res.data?._skipped_manual_corrections;
    if (skipped && skipped.length > 0) {
      setSaveMsg(`重新提取完成。保护了 ${skipped.length} 个人工修正字段: ${skipped.join(', ')}`);
    } else {
      setSaveMsg('重新提取完成');
    }
    fetchData();
  };

  const handleUndo = async (correctionId: number) => {
    if (!id) return;
    if (!confirm('确定撤回此条修改？将恢复到修改前的值。')) return;
    try {
      await api.delete(`/batches/corrections/${correctionId}`);
      fetchData();
      setSaveMsg('已撤回修改');
    } catch {
      setSaveMsg('撤回失败');
    }
  };

  if (loading || !data) return <p>加载中...</p>;

  const cr = data.case_record;
  const doc = data.document;
  const cstatus = cr?.correction_status || '未校对';

  const statusColor: Record<string, string> = {
    '未校对': '#888',
    '已修改': '#4a4',
    '存疑': '#e90',
    '排除': '#c00',
  };

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <h1>文档校对</h1>
        <span style={{
          background: statusColor[cstatus] || '#888', color: '#fff',
          padding: '4px 12px', borderRadius: 4, fontWeight: 'bold',
        }}>{cstatus}</span>
      </div>
      <p>
        <Link to={`/batches/${doc.batch_id}`}>返回批次</Link>
        {' | '}
        文件名: {doc.file_name} | 类型: {doc.file_type}
        {cr?.case_number && ` | 案号: ${cr.case_number}`}
      </p>

      <div style={{ display: 'flex', gap: 20 }}>
        {/* Left: Original Text */}
        <div style={{ flex: 1, border: '1px solid #ccc', padding: 10 }}>
          <h3>原文</h3>
          <pre style={{ whiteSpace: 'pre-wrap', maxHeight: '75vh', overflow: 'auto', background: '#f5f5f5', padding: 8, fontSize: '0.9em' }}>
            {doc.original_text || '(无文本)'}
          </pre>
        </div>

        {/* Right: Editable Fields */}
        <div style={{ flex: 1, border: '1px solid #ccc', padding: 10, maxHeight: '75vh', overflow: 'auto' }}>
          <h3>结构化字段（点击值可编辑）</h3>
          {cr ? (
            <table>
              <tbody>
                {EDITABLE_FIELDS.map((field) => {
                  const isEditing = editingField === field;
                  const displayValue = isEditing ? edits[field] ?? '' : String((cr as any)[field] ?? '-');
                  return (
                    <tr key={field}>
                      <td style={{ fontWeight: 'bold', width: 110, padding: '4px 8px' }}>{FIELD_LABELS[field]}</td>
                      <td style={{ padding: '4px 8px' }}>
                        {isEditing ? (
                          <div style={{ display: 'flex', gap: 4 }}>
                            <input
                              autoFocus
                              value={edits[field] ?? ''}
                              onChange={(e) => handleFieldChange(field, e.target.value)}
                              onBlur={commitEdit}
                              onKeyDown={(e) => { if (e.key === 'Enter') commitEdit(); }}
                              style={{ width: '100%', padding: '2px 6px' }}
                            />
                          </div>
                        ) : (
                          <span
                            onClick={() => startEdit(field, (cr as any)[field])}
                            style={{
                              cursor: 'pointer',
                              borderBottom: '1px dashed #ccc',
                              color: displayValue === '-' ? '#999' : '#333',
                              background: edits[field] !== undefined && String((cr as any)[field] ?? '') !== (edits[field] ?? '') ? '#fff3cd' : 'transparent',
                              padding: '2px 4px',
                            }}
                          >
                            {displayValue}
                          </span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          ) : (
            <p>暂无提取结果</p>
          )}

          {/* Suspension Reason (read-only) */}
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

          {/* Tags */}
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

          {/* Legal Bases (editable) */}
          <div style={{ marginTop: 10 }}>
            {(() => {
              const lbs = data.legal_bases;
              const pending = lbs.filter(lb => lb.review_status !== 'confirmed' || !lb.original_law_name);
              return (
                <h3>法律依据 ({lbs.length})
                  {pending.length > 0 && (
                    <span style={{ color: '#e90', fontSize: '0.8em', marginLeft: 8 }}>
                      {pending.length} 条待校对
                    </span>
                  )}
                </h3>
              );
            })()}
            {lbMsg && <p style={{ color: lbMsg.includes('失败') ? 'red' : 'green', fontSize: '0.85em', margin: '4px 0' }}>{lbMsg}</p>}
            {data.legal_bases.map((lb) => {
              const isEditing = editingLbId === lb.legal_basis_id;
              const citation = lb.original_law_name
                ? `《${lb.original_law_name}》第${lb.original_article_number || '?'}条${lb.original_item_number ? `第${lb.original_item_number}项` : ''}`
                : `第${lb.original_article_number || '?'}条`;
              const typeLabel = lb.legal_basis_type === 'law' ? '法律' : lb.legal_basis_type === 'judicial_interpretation' ? '司法解释' : lb.legal_basis_type === 'regulation' ? '行政法规' : '未识别';
              const isPending = lb.review_status !== 'confirmed' || !lb.original_law_name;
              return (
                <div key={lb.legal_basis_id} style={{
                  border: isPending ? '1px solid #e90' : '1px solid #ddd',
                  padding: 8, marginBottom: 4, fontSize: '0.9em',
                  background: isPending ? '#fffdf0' : '#fff',
                }}>
                  {isEditing ? (
                    <div>
                      <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap', marginBottom: 4 }}>
                        <input value={lbForm.original_law_name || ''} onChange={e => setLbForm({...lbForm, original_law_name: e.target.value})}
                          placeholder="法律/司法解释名称" style={{ flex: 2, minWidth: 120, fontSize: '0.85em' }} />
                        <input value={lbForm.original_article_number || ''} onChange={e => setLbForm({...lbForm, original_article_number: e.target.value})}
                          placeholder="条号" style={{ width: 60, fontSize: '0.85em' }} />
                        <input value={lbForm.original_item_number || ''} onChange={e => setLbForm({...lbForm, original_item_number: e.target.value})}
                          placeholder="项号" style={{ width: 60, fontSize: '0.85em' }} />
                        <select value={lbForm.legal_basis_type || 'unknown'} onChange={e => setLbForm({...lbForm, legal_basis_type: e.target.value})}
                          style={{ fontSize: '0.85em' }}>
                          <option value="law">法律</option>
                          <option value="judicial_interpretation">司法解释</option>
                          <option value="regulation">行政法规</option>
                          <option value="unknown">未识别</option>
                        </select>
                      </div>
                      <div style={{ display: 'flex', gap: 4 }}>
                        <button onClick={() => saveEditLb(lb.legal_basis_id)} style={{ fontSize: '0.85em' }}>保存</button>
                        <button onClick={cancelEditLb} style={{ fontSize: '0.85em' }}>取消</button>
                      </div>
                    </div>
                  ) : (
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: 4 }}>
                      <div style={{ flex: 1 }}>
                        <div>
                          <strong title={citation}>{citation.length > 60 ? citation.slice(0, 60) + '…' : citation}</strong>
                          <span style={{ color: '#888', marginLeft: 6, fontSize: '0.85em' }}>[{typeLabel}]</span>
                          {isPending && <span style={{ color: '#e90', marginLeft: 4, fontSize: '0.8em' }}>待校对</span>}
                          {lb.review_status === 'confirmed' && <span style={{ color: '#4a4', marginLeft: 4, fontSize: '0.8em' }}>已确认</span>}
                        </div>
                        {lb.original_legal_text && (
                          <div style={{ color: '#999', fontSize: '0.8em', marginTop: 2 }}>
                            原文: {(lb.original_legal_text || '').length > 80 ? lb.original_legal_text!.slice(0, 80) + '…' : lb.original_legal_text}
                          </div>
                        )}
                      </div>
                      <div style={{ display: 'flex', gap: 3, flexWrap: 'wrap' }}>
                        <button onClick={() => startEditLb(lb)} style={{ fontSize: '0.8em', padding: '1px 6px' }}>编辑</button>
                        {isPending && <button onClick={() => handleConfirmLb(lb.legal_basis_id)} style={{ fontSize: '0.8em', padding: '1px 6px', background: '#e8f5e9' }}>确认</button>}
                        <button onClick={() => handleDeleteLb(lb)} style={{ fontSize: '0.8em', padding: '1px 6px', color: '#c00' }}>删除</button>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}

            {showNewLb ? (
              <div style={{ border: '1px dashed #4a4', padding: 8, marginBottom: 4, fontSize: '0.9em', background: '#f0faf0' }}>
                <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap', marginBottom: 4 }}>
                  <input value={lbForm.original_law_name || ''} onChange={e => setLbForm({...lbForm, original_law_name: e.target.value})}
                    placeholder="法律/司法解释名称" style={{ flex: 2, minWidth: 120, fontSize: '0.85em' }} />
                  <input value={lbForm.original_article_number || ''} onChange={e => setLbForm({...lbForm, original_article_number: e.target.value})}
                    placeholder="条号" style={{ width: 60, fontSize: '0.85em' }} />
                  <input value={lbForm.original_item_number || ''} onChange={e => setLbForm({...lbForm, original_item_number: e.target.value})}
                    placeholder="项号" style={{ width: 60, fontSize: '0.85em' }} />
                  <select value={lbForm.legal_basis_type || 'unknown'} onChange={e => setLbForm({...lbForm, legal_basis_type: e.target.value})}
                    style={{ fontSize: '0.85em' }}>
                    <option value="law">法律</option>
                    <option value="judicial_interpretation">司法解释</option>
                    <option value="regulation">行政法规</option>
                    <option value="unknown">未识别</option>
                  </select>
                </div>
                <div style={{ display: 'flex', gap: 4 }}>
                  <button onClick={handleCreateLb} style={{ fontSize: '0.85em', background: '#e8f5e9' }}>新增</button>
                  <button onClick={cancelEditLb} style={{ fontSize: '0.85em' }}>取消</button>
                </div>
              </div>
            ) : (
              <button onClick={() => { setShowNewLb(true); setLbForm({}); setLbMsg(''); }}
                style={{ fontSize: '0.85em', marginTop: 4 }}>+ 新增法律依据</button>
            )}
          </div>

          {/* Correction History */}
          {data.corrections.length > 0 && (
            <div style={{ marginTop: 10, border: '1px solid #ddd', padding: 10 }}>
              <h3>修改记录 ({data.corrections.length})</h3>
              {data.corrections.map((c) => (
                <div key={c.correction_id} style={{ fontSize: '0.85em', borderBottom: '1px solid #eee', padding: '4px 0' }}>
                  <strong>{FIELD_LABELS[c.field_name] || c.field_name}</strong>: "
                  <span style={{ textDecoration: 'line-through', color: '#c00' }}>{c.old_value || '(空)'}</span>
                  " → "<span style={{ color: '#4a4' }}>{c.new_value || '(空)'}</span>"
                  <span style={{ color: '#999', marginLeft: 8 }}>
                    {c.corrected_at ? new Date(c.corrected_at).toLocaleString() : ''}
                  </span>
                  <button
                    onClick={() => handleUndo(c.correction_id)}
                    style={{ marginLeft: 8, fontSize: '0.8em', padding: '0 4px', color: '#c00' }}
                    title="撤回到修改前的值"
                  >撤回</button>
                </div>
              ))}
            </div>
          )}

          {/* Action Buttons */}
          <div style={{ marginTop: 15, borderTop: '1px solid #ccc', paddingTop: 10 }}>
            {saveMsg && <p style={{ color: saveMsg.includes('失败') ? 'red' : 'green' }}>{saveMsg}</p>}
            <button onClick={handleSave} disabled={saving || !hasChanges} style={{ marginRight: 6 }}>
              {saving ? '保存中...' : '保存修改'}
            </button>
            <button onClick={() => handleStatusAction('存疑')} disabled={saving} style={{ marginRight: 6, background: '#fff3cd' }}>
              标记存疑
            </button>
            {cstatus === '排除' ? (
              <button onClick={() => handleStatusAction('已修改')} disabled={saving} style={{ marginRight: 6 }}>
                取消排除
              </button>
            ) : (
              <button onClick={() => handleStatusAction('排除')} disabled={saving} style={{ marginRight: 6, background: '#fdd' }}>
                排除此文
              </button>
            )}
            <button onClick={handleReExtract} disabled={saving} style={{ marginRight: 6 }}>
              重新提取
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
