import { useEffect, useState, useRef, useCallback } from 'react';
import { Link } from 'react-router-dom';
import * as echarts from 'echarts';
import api from '../api/client';

interface StatItem {
  name: string;
  value: number;
  code?: string;
  ratio?: number;
}

interface CrossData {
  regions: string[];
  reasons: string[];
  data: number[][];
}

interface StatsData {
  total: number;
  total_doc_count: number;
  core_doc_count: number;
  extended_doc_count: number;
  excluded_doc_count: number;
  current_scope_doc_count: number;
  year_stats: StatItem[];
  reason_stats: StatItem[];
  related_case_stats: StatItem[];
  other_reason_stats: StatItem[];
  region_stats: StatItem[];
  region_reason_cross: CrossData;
  document_type_stats: StatItem[];
  procedure_stage_stats: StatItem[];
  applicant_stats: StatItem[];
  tag_stats: StatItem[];
  other_kw_breakdown?: StatItem[];
}

interface LegalBasisItem {
  name?: string;
  citation?: string;
  law_name?: string;
  article?: string;
  type: string;
  occurrence_count: number;
  document_count: number;
  occurrence_ratio: number;
  document_ratio: number;
}

interface LegalBasisData {
  by_law_name: LegalBasisItem[];
  by_citation: LegalBasisItem[];
  pending_count: number;
}

interface FilterValues {
  regions: string[];
  court_levels: string[];
  document_types: string[];
  procedure_stages: string[];
  primary_reason_codes: string[];
  tags: string[];
  batches: { batch_id: number; batch_name: string; imported_at: string | null }[];
}

function wrapChineseLabel(text: string, maxCharsPerLine: number = 10): string {
  if (!text || text.length <= maxCharsPerLine) return text;
  const lines: string[] = [];
  let remaining = text;
  while (remaining.length > maxCharsPerLine) {
    lines.push(remaining.slice(0, maxCharsPerLine));
    remaining = remaining.slice(maxCharsPerLine);
  }
  if (remaining) lines.push(remaining);
  return lines.join('\n');
}

function pieOption(data: StatItem[], title: string) {
  const total = data.reduce((s, x) => s + x.value, 0) || 1;
  return {
    title: { text: title, left: 'center', textStyle: { fontSize: 14 } },
    tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
    legend: { orient: 'vertical', left: 2, top: 30, itemGap: 18, textStyle: { fontSize: 11, lineHeight: 18 } },
    series: [{
      type: 'pie', radius: ['30%', '60%'], center: ['58%', '55%'],
      avoidLabelOverlap: true,
      labelLayout: { hideOverlap: false },
      data: data.map(d => {
        const pct = (d.value / total * 100).toFixed(1);
        const label = d.name + '\n' + pct + '%';
        return {
          name: d.name, value: d.value,
          label: { show: true, formatter: wrapChineseLabel(label, 10), fontSize: 10 },
        };
      }),
      labelLine: { length: 20, length2: 30 },
    }],
  };
}

function barOption(data: StatItem[], title: string) {
  return {
    title: { text: title, left: 'center', textStyle: { fontSize: 14 } },
    tooltip: { trigger: 'axis' },
    xAxis: { type: 'category', data: data.map(d => d.name), axisLabel: { rotate: 45, fontSize: 10, margin: 8 } },
    yAxis: { type: 'value', axisLabel: { margin: 8 } },
    series: [{ type: 'bar', data: data.map(d => d.value) }],
    grid: { bottom: 70, top: 60, left: 50, right: 10, containLabel: true },
  };
}

function useChart(option: any, deps: any[] = []) {
  const ref = useRef<HTMLDivElement>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    if (!ref.current) return;
    if (!chartRef.current) {
      chartRef.current = echarts.init(ref.current);
    }
    chartRef.current.setOption(option, true);
    setTimeout(() => chartRef.current?.resize(), 0);
  }, deps);

  useEffect(() => {
    const handleResize = () => chartRef.current?.resize();
    window.addEventListener('resize', handleResize);
    return () => {
      window.removeEventListener('resize', handleResize);
      chartRef.current?.dispose();
      chartRef.current = null;
    };
  }, []);

  return { ref, chartRef };
}

function ChartBox({ option, height = 320, deps = [], title = '' }: { option: any; height?: number; deps?: any[]; title?: string }) {
  const { ref, chartRef } = useChart(option, deps);

  const handleExportPNG = () => {
    if (!chartRef.current) return;
    const url = chartRef.current.getDataURL({ type: 'png', pixelRatio: 2, backgroundColor: '#fff' });
    const a = document.createElement('a');
    a.href = url;
    a.download = `${title || 'chart'}_${new Date().toISOString().slice(0, 10)}.png`;
    document.body.appendChild(a);
    a.click();
    a.remove();
  };

  return (
    <div>
      <div ref={ref} style={{ width: '100%', height, overflow: 'hidden' }} />
      <button onClick={handleExportPNG} style={{ fontSize: '0.8em', marginTop: 2, padding: '1px 6px' }}>
        导出 PNG
      </button>
    </div>
  );
}

const FIELD_OPTIONS = [
  { value: 'court_region', label: '法院地区' },
  { value: 'court_level', label: '法院层级' },
  { value: 'document_type', label: '文书类型' },
  { value: 'decision_year', label: '裁定年份' },
  { value: 'procedure_stage', label: '程序阶段' },
  { value: 'decision_result', label: '裁定结果' },
  { value: 'primary_reason_code', label: '主中止原因' },
  { value: 'related_case_type', label: '关联案件类型' },
  { value: 'secondary_reason', label: '二级分类' },
  { value: 'application_subject', label: '申请主体' },
];

export default function Dashboard() {
  const [data, setData] = useState<StatsData | null>(null);
  const [filters, setFilters] = useState<Record<string, string>>({ correction_status: 'exclude_excluded' });
  const [filterValues, setFilterValues] = useState<FilterValues | null>(null);
  const [loading, setLoading] = useState(true);

  const [legalBasis, setLegalBasis] = useState<LegalBasisData | null>(null);
  const [lbShowAll, setLbShowAll] = useState(false);
  const [sampleScope, setSampleScope] = useState<'core' | 'core_plus_extended' | 'all'>('core_plus_extended');
  const [customField1, setCustomField1] = useState('court_region');
  const [customField2, setCustomField2] = useState('');
  const [customChartOption, setCustomChartOption] = useState<any>(null);

  const fetchData = useCallback(() => {
    const params = new URLSearchParams();
    Object.entries(filters).forEach(([k, v]) => { if (v) params.append(k, v); });
    params.append('sample_scope', sampleScope);
    api.get(`/statistics/overview?${params.toString()}`).then((res) => {
      setData(res.data);
      setLoading(false);
    });
  }, [filters, sampleScope]);

  useEffect(() => {
    api.get('/statistics/filter-values').then((res) => setFilterValues(res.data));
    fetchData();
    const lbParams = new URLSearchParams();
    Object.entries(filters).forEach(([k, v]) => { if (v) lbParams.append(k, v); });
    lbParams.append('sample_scope', sampleScope);
    api.get(`/statistics/legal-basis?${lbParams.toString()}`).then((res) => setLegalBasis(res.data))
      .catch(() => setLegalBasis(null));
  }, [fetchData, filters, sampleScope]);

  const handleFilterChange = (key: string, value: string) => {
    setFilters(prev => {
      const next = { ...prev, [key]: value };
      if (!value) { const { [key]: _, ...rest } = next; return rest; }
      return next;
    });
  };

  const handleCustomStats = async () => {
    if (!customField1) return;
    const res = await api.post('/statistics/custom', {
      field1: customField1,
      field2: customField2 || undefined,
      filters,
    });
    const result = res.data;
    if (result.type === 'cross') {
      setCustomChartOption({
        title: { text: `${FIELD_OPTIONS.find(f => f.value === customField1)?.label || ''} × ${FIELD_OPTIONS.find(f => f.value === customField2)?.label || ''}`, left: 'center' },
        tooltip: { trigger: 'axis' },
        legend: { type: 'scroll', top: 35, textStyle: { fontSize: 10 } },
        xAxis: { type: 'category', data: result.field1, axisLabel: { rotate: 45, fontSize: 10, margin: 6 } },
        yAxis: { type: 'value', axisLabel: { margin: 8 } },
        series: result.field2.map((label: string, i: number) => ({
          name: label, type: 'bar', stack: 'total',
          data: result.data.map((row: number[]) => row[i] || 0),
        })),
        grid: { bottom: 70, top: 90, left: 50, right: 10, containLabel: true },
      });
    } else {
      setCustomChartOption(barOption(
        result.labels.map((l: string, i: number) => ({ name: l, value: result.values[i] })),
        '自定义单字段统计'
      ));
    }
  };

  if (loading || !data) return <p>加载统计数据...</p>;

  return (
    <div>
      <h1>统计看板</h1>
      <p>
        <Link to="/">返回首页</Link>
        {' | '}
        <label style={{ fontSize: '0.95em', marginRight: 8 }}>
          统计范围：
          <select value={sampleScope} onChange={e => setSampleScope(e.target.value as any)}
            style={{ marginLeft: 4, fontSize: '0.9em' }}>
            <option value="core">仅核心样本</option>
            <option value="core_plus_extended">核心 + 扩展样本</option>
            <option value="all">全部文书</option>
          </select>
        </label>
      </p>
      <p style={{ fontSize: '0.85em', color: '#666', lineHeight: 1.6 }}>
        全部文书: {data.total_doc_count ?? data.total} |
        核心样本: {data.core_doc_count ?? 0} |
        扩展样本: {data.extended_doc_count ?? 0} |
        排除: {data.excluded_doc_count ?? 0} |
        当前进入统计: <strong>{data.current_scope_doc_count ?? data.total}</strong>
        <br />
        <span style={{ fontSize: '0.8em' }}>
          扩展样本指未直接引用民诉法第150/153条，但命中特殊中止法条映射表的文书；其仅在中止原因分类中等效纳入153条体系，法律依据统计仍保留真实引用法条。
        </span>
      </p>

      {/* Filter Bar */}
      <div style={{ border: '1px solid #ccc', padding: 10, marginBottom: 10, background: '#fafafa' }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
          <select value={filters.batch_ids || ''} onChange={e => handleFilterChange('batch_ids', e.target.value)}>
            <option value="">全部批次</option>
            {filterValues?.batches.map(b => (
              <option key={b.batch_id} value={String(b.batch_id)}>
                {b.batch_name} (#{b.batch_id}{b.imported_at ? `, ${new Date(b.imported_at).toLocaleDateString()}` : ''})
              </option>
            ))}
          </select>
          <select value={filters.region || ''} onChange={e => handleFilterChange('region', e.target.value)}>
            <option value="">全部地区</option>
            {filterValues?.regions.map(r => <option key={r} value={r}>{r}</option>)}
          </select>
          <select value={filters.court_level || ''} onChange={e => handleFilterChange('court_level', e.target.value)}>
            <option value="">全部层级</option>
            {filterValues?.court_levels.map(r => <option key={r} value={r}>{r}</option>)}
          </select>
          <select value={filters.document_type || ''} onChange={e => handleFilterChange('document_type', e.target.value)}>
            <option value="">全部文书类型</option>
            {filterValues?.document_types.map(r => <option key={r} value={r}>{r}</option>)}
          </select>
          <select value={filters.procedure_stage || ''} onChange={e => handleFilterChange('procedure_stage', e.target.value)}>
            <option value="">全部程序阶段</option>
            {filterValues?.procedure_stages.map(r => <option key={r} value={r}>{r}</option>)}
          </select>
          <select value={filters.correction_status || 'exclude_excluded'} onChange={e => handleFilterChange('correction_status', e.target.value)}>
            <option value="exclude_excluded">排除已排除文书</option>
            <option value="">全部（含已排除）</option>
            <option value="未校对">仅未校对</option>
            <option value="已修改">仅已修改</option>
            <option value="存疑">仅存疑</option>
          </select>
        </div>
      </div>

      {/* Preset Charts Grid */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
        <div style={{ border: '1px solid #eee', padding: 4 }}>
          <ChartBox option={barOption(data.year_stats, '案件年份分布')} deps={[data]} />
        </div>
        <div style={{ border: '1px solid #eee', padding: 4 }}>
          <ChartBox option={pieOption(data.reason_stats, '中止事由一级分类')} deps={[data]} />
        </div>
        {data.related_case_stats.length > 0 && (
          <div style={{ border: '1px solid #eee', padding: 4 }}>
            <ChartBox option={pieOption(data.related_case_stats, '▸ 关联案件类型（下钻）')} deps={[data]} />
          </div>
        )}
        {data.other_reason_stats.length > 0 && (
          <div style={{ border: '1px solid #eee', padding: 4 }}>
            <ChartBox option={pieOption(data.other_reason_stats, '▸ 其他中止情形（下钻）')} deps={[data]} />
          </div>
        )}
        {data.other_kw_breakdown && data.other_kw_breakdown.length > 0 && (() => {
          const totalDocs = Math.max(...data.other_kw_breakdown.map(i => i.value), 1);
          return (
            <div style={{ border: '1px solid #eee', padding: 4 }}>
              <ChartBox option={{
                title: { text: '▸ 其他中止情形—关键词拆解', left: 'center', textStyle: { fontSize: 13 } },
                tooltip: { trigger: 'axis', formatter: (p: any) => {
                  const item = p[0]?.data;
                  return `${item?.name}<br/>命中文书数: ${item?.value}<br/>占比: ${(item?.ratio * 100).toFixed(1)}%`;
                }},
                xAxis: { type: 'value', name: '命中文书数', axisLabel: { margin: 8 } },
                yAxis: { type: 'category', data: data.other_kw_breakdown!.map(i => i.name).reverse(), axisLabel: { fontSize: 10 } },
                series: [{
                  type: 'bar', barMaxWidth: 20,
                  data: data.other_kw_breakdown!.map(i => ({
                    value: i.value, name: i.name, ratio: i.ratio,
                    itemStyle: i.name === '未命中关键词' ? { color: '#ccc' } : undefined,
                  })).reverse(),
                  label: { show: true, position: 'right', fontSize: 9,
                    formatter: (p: any) => {
                      const r2 = p.data?.ratio ?? (p.value / totalDocs);
                      return `${p.value} (${(r2 * 100).toFixed(1)}%)`;
                    }
                  },
                }],
                grid: { bottom: 30, top: 50, left: 10, right: 80, containLabel: true },
              }} height={Math.max(250, (data.other_kw_breakdown!.length || 0) * 36 + 80)} deps={[data]} />
              <p style={{ fontSize: '0.78em', color: '#666', margin: '4px 0 2px' }}>
                说明：统计范围为"其他应当中止诉讼的情形"中标记为"其他"的文书。一份文书可能命中多个关键词类别，因此各项占比之和可能超过 100%。未命中关键词表示中止理由上下文中未匹配到上述任一类关键词。
              </p>
            </div>
          );
        })()}
        <div style={{ border: '1px solid #eee', padding: 4 }}>
          <ChartBox option={pieOption(data.document_type_stats, '裁定结果（文书类型）')} deps={[data]} />
        </div>
        <div style={{ border: '1px solid #eee', padding: 4 }}>
          <ChartBox option={pieOption(data.procedure_stage_stats, '程序阶段分布')} deps={[data]} />
        </div>
        <div style={{ border: '1px solid #eee', padding: 4 }}>
          <ChartBox option={pieOption(data.applicant_stats, '中止申请主体')} deps={[data]} />
        </div>

        <div style={{ border: '1px solid #eee', padding: 4, gridColumn: '1 / -1' }}>
          <ChartBox option={barOption(data.region_stats, '地区文书数量')} height={350} deps={[data]} />
        </div>

        {legalBasis && (() => {
          const pendingCount = legalBasis.pending_count || 0;
          const allItems = legalBasis.by_citation;
          const chartItems = allItems.filter(i => i.law_name && i.law_name.trim());
          const displayForChart = lbShowAll ? chartItems : chartItems.slice(0, 20);
          const isEmpty = chartItems.length === 0;

          return (
          <div style={{ border: '1px solid #ddd', padding: 8, gridColumn: '1 / -1' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4, flexWrap: 'wrap', gap: 4 }}>
              <h3 style={{ margin: 0 }}>法律依据统计
                {pendingCount > 0 && (
                  <span style={{ color: '#e90', fontSize: '0.7em', marginLeft: 8, fontWeight: 'normal' }}>
                    {pendingCount} 条待校对
                  </span>
                )}
              </h3>
              {!isEmpty && (
                <label style={{ fontSize: '0.85em', display: 'flex', alignItems: 'center', gap: 4 }}>
                  <input type="checkbox" checked={lbShowAll} onChange={e => setLbShowAll(e.target.checked)} />
                  显示全部
                </label>
              )}
            </div>

            {isEmpty ? (
              <p style={{ color: '#e90', fontSize: '0.9em', padding: 16, textAlign: 'center' }}>
                暂无已确认法律依据。
                {pendingCount > 0 && <>当前存在 {pendingCount} 条待校对法律依据，请进入文书详情页完成校对后再查看正式统计。</>}
                {pendingCount === 0 && <>当前筛选范围内未提取到法律依据。</>}
              </p>
            ) : (
              <>
            {(() => {
              const titleSuffix = lbShowAll ? ` (全部 ${chartItems.length} 项)` : ` (Top 20 / 共 ${chartItems.length} 项)`;
              const maxLabelLen = 45;
              const yLabels = displayForChart.map(i => {
                const c = i.citation || '';
                return c.length > maxLabelLen ? c.slice(0, maxLabelLen) + '…' : c;
              });
              return (
                <ChartBox option={{
                  title: { text: '法律依据统计——按法律/司法解释名称 + 条款' + titleSuffix, left: 'center', textStyle: { fontSize: 13 } },
                  tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, formatter: (p: any) => {
                    const item = p[0]?.data?.itemData as LegalBasisItem | undefined;
                    if (!item) return '';
                    return `${item.citation || item.name || ''}<br/>法律: ${item.law_name || '未识别'}<br/>条款: ${item.article || '-'}<br/>类型: ${item.type}<br/>涉及文书: ${item.document_count} (${(item.document_ratio*100).toFixed(1)}%)<br/>出现次数: ${item.occurrence_count} (${(item.occurrence_ratio*100).toFixed(1)}%)`;
                  }},
                  grid: { left: 10, right: 80, bottom: 40, top: 50, containLabel: true },
                  xAxis: { type: 'value', name: '出现次数', axisLabel: { margin: 8 } },
                  yAxis: { type: 'category', data: yLabels, axisLabel: { width: 350, overflow: 'truncate', fontSize: 10 } },
                  series: [{ type: 'bar', data: displayForChart.map(item => ({ value: item.occurrence_count, itemData: item })), barMaxWidth: 24,
                    label: { show: true, position: 'right', fontSize: 9, formatter: (p: any) => {
                      const d = p.data as any;
                      const r = d.itemData as LegalBasisItem;
                      return r ? `${r.occurrence_count} (${(r.occurrence_ratio*100).toFixed(1)}%)` : '';
                    }}
                  }],
                }} height={Math.max(460, displayForChart.length * 40 + 100)} deps={[legalBasis, lbShowAll]} />
              );
            })()}

            <table style={{ fontSize: '0.82em', borderCollapse: 'collapse', marginTop: 20, width: '100%' }}>
              <thead>
                <tr style={{ background: '#f0f0f0' }}>
                  <th style={{ border: '1px solid #ddd', padding: '3px 6px', textAlign: 'left' }}>法律名称 + 条款</th>
                  <th style={{ border: '1px solid #ddd', padding: '3px 6px' }}>条款</th>
                  <th style={{ border: '1px solid #ddd', padding: '3px 6px' }}>类型</th>
                  <th style={{ border: '1px solid #ddd', padding: '3px 6px', textAlign: 'right' }}>出现次数</th>
                  <th style={{ border: '1px solid #ddd', padding: '3px 6px', textAlign: 'right' }}>出现占比</th>
                  <th style={{ border: '1px solid #ddd', padding: '3px 6px', textAlign: 'right' }}>涉及文书</th>
                  <th style={{ border: '1px solid #ddd', padding: '3px 6px', textAlign: 'right' }}>文书占比</th>
                </tr>
              </thead>
              <tbody>
                {displayForChart.map((item, i) => (
                  <tr key={i} style={{ background: !item.law_name ? '#fff8e1' : undefined }}>
                    <td style={{ border: '1px solid #eee', padding: '3px 6px', maxWidth: 320, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
                      title={(item.citation || '') + (item.law_name ? '' : ' [待人工校对]')}>
                      {item.citation || '法律名称未识别'}
                      {!item.law_name && <span style={{ color: '#e90', fontSize: '0.8em', marginLeft: 4 }}>待校对</span>}
                    </td>
                    <td style={{ border: '1px solid #eee', padding: '3px 6px' }}>{item.article || '-'}</td>
                    <td style={{ border: '1px solid #eee', padding: '3px 6px', fontSize: '0.85em' }}>
                      {item.type === 'law' ? '法律' : item.type === 'judicial_interpretation' ? '司法解释' : item.type === 'regulation' ? '行政法规' : '其他'}
                    </td>
                    <td style={{ border: '1px solid #eee', padding: '3px 6px', textAlign: 'right' }}>{item.occurrence_count}</td>
                    <td style={{ border: '1px solid #eee', padding: '3px 6px', textAlign: 'right' }}>{(item.occurrence_ratio * 100).toFixed(1)}%</td>
                    <td style={{ border: '1px solid #eee', padding: '3px 6px', textAlign: 'right' }}>{item.document_count}</td>
                    <td style={{ border: '1px solid #eee', padding: '3px 6px', textAlign: 'right' }}>{(item.document_ratio * 100).toFixed(1)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
              </>
            )}
          </div>
        );
        })()}
      </div>

      {/* Custom Stats */}
      <div style={{ border: '1px solid #ccc', padding: 10, marginTop: 15, background: '#fafafa' }}>
        <h3>自定义统计</h3>
        <p style={{ fontSize: '0.8em', color: '#666', margin: '0 0 4px' }}>
          常用组合：法院地区 × 中止原因、裁定年份 × 中止原因、程序阶段 × 裁定结果
        </p>
        <div style={{ display: 'flex', gap: 8, marginBottom: 10 }}>
          <select value={customField1} onChange={e => setCustomField1(e.target.value)}>
            {FIELD_OPTIONS.map(f => <option key={f.value} value={f.value}>{f.label}</option>)}
          </select>
          <select value={customField2} onChange={e => setCustomField2(e.target.value)}>
            <option value="">（无交叉字段）</option>
            {FIELD_OPTIONS.map(f => <option key={f.value} value={f.value}>{f.label}</option>)}
          </select>
          <button onClick={handleCustomStats}>生成统计</button>
        </div>
        {customChartOption && (
          <ChartBox option={customChartOption} height={400} deps={[customChartOption]} />
        )}
      </div>
    </div>
  );
}
