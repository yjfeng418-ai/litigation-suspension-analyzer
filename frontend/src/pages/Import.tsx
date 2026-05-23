import { useState, useRef } from 'react';
import { Link } from 'react-router-dom';
import api from '../api/client';

interface ImportResult {
  total: number;
  success: number;
  failed: number;
  duplicate: number;
  unsupported: number;
  errors: { file: string; error: string }[];
}

interface FileEntry {
  id: number;
  file: File;
}

let _nextId = 0;

export default function Import() {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const folderInputRef = useRef<HTMLInputElement>(null);

  const [step, setStep] = useState<'create' | 'upload'>('create');
  const [batchName, setBatchName] = useState('');
  const [sourcePlatform, setSourcePlatform] = useState('');
  const [searchKeywords, setSearchKeywords] = useState('');
  const [notes, setNotes] = useState('');
  const [batchId, setBatchId] = useState<number | null>(null);

  const [selectedEntries, setSelectedEntries] = useState<FileEntry[]>([]);
  const [uploading, setUploading] = useState(false);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [error, setError] = useState('');

  const handleCreateBatch = async () => {
    if (!batchName.trim()) return;
    setError('');
    try {
      const form = new FormData();
      form.append('batch_name', batchName);
      form.append('source_platform', sourcePlatform);
      form.append('search_keywords', searchKeywords);
      form.append('notes', notes);
      const res = await api.post('/batches/', form);
      setBatchId(res.data.batch_id);
      setStep('upload');
    } catch {
      setError('创建批次失败');
    }
  };

  const addFiles = (files: FileList | null) => {
    if (!files) return;
    const entries: FileEntry[] = Array.from(files).map((f) => ({ id: ++_nextId, file: f }));
    setSelectedEntries((prev) => [...prev, ...entries]);
  };

  const removeFile = (id: number) => {
    setSelectedEntries((prev) => prev.filter((e) => e.id !== id));
  };

  const readDir = (entry: any, acc: File[]): Promise<File[]> => {
    if (entry.isFile) {
      return new Promise((resolve) => {
        entry.file((f: File) => resolve([...acc, f]));
      });
    }
    if (entry.isDirectory) {
      const reader = entry.createReader();
      return new Promise((resolve) => {
        reader.readEntries(async (entries: any[]) => {
          for (const e of entries) {
            acc = await readDir(e, acc);
          }
          resolve(acc);
        });
      });
    }
    return Promise.resolve(acc);
  };

  const handleDrop = async (e: React.DragEvent) => {
    e.preventDefault();
    const items = e.dataTransfer.items;
    if (items && items.length > 0) {
      let files: File[] = [];
      for (let i = 0; i < items.length; i++) {
        const item = items[i];
        if (item.kind === 'file') {
          const file = item.getAsFile();
          if (file) files.push(file);
        } else if (item.webkitGetAsEntry) {
          const entry = item.webkitGetAsEntry();
          if (entry) files = await readDir(entry, files);
        }
      }
      if (files.length > 0) {
        const entries: FileEntry[] = files.map((f) => ({ id: ++_nextId, file: f }));
        setSelectedEntries((prev) => [...prev, ...entries]);
      }
    } else {
      addFiles(e.dataTransfer.files);
    }
  };

  const handleUpload = async () => {
    if (!batchId) { setError('批次创建失败，请返回重新创建'); return; }
    if (selectedEntries.length === 0) { setError('未选择文件'); return; }
    setUploading(true);
    setError('');
    try {
      const form = new FormData();
      selectedEntries.forEach((e) => form.append('files', e.file));
      form.append('source_platform', sourcePlatform);
      const res = await api.post(`/batches/${batchId}/upload`, form);
      setResult(res.data);
    } catch (err: any) {
      console.error('Upload failed:', err);
      setError('上传失败');
    } finally {
      setUploading(false);
    }
  };

  if (result) {
    return (
      <div>
        <h1>导入完成</h1>
        <table>
          <tbody>
            <tr><td>文件总数</td><td>{result.total}</td></tr>
            <tr><td>成功导入</td><td>{result.success}</td></tr>
            <tr><td>失败</td><td>{result.failed}</td></tr>
            <tr><td>重复</td><td>{result.duplicate}</td></tr>
            <tr><td>不支持格式</td><td>{result.unsupported}</td></tr>
          </tbody>
        </table>
        {result.errors && result.errors.length > 0 && (
          <div>
            <h3>错误详情</h3>
            <ul>
              {result.errors.map((e, i) => (
                <li key={i}>{e.file}: {e.error}</li>
              ))}
            </ul>
          </div>
        )}
        <Link to={`/batches/${batchId}`}>查看批次详情</Link>
        {' | '}
        <button onClick={() => { setResult(null); setStep('create'); setBatchId(null); setSelectedEntries([]); }}>
          新建导入
        </button>
      </div>
    );
  }

  if (step === 'create') {
    return (
      <div>
        <h1>新建导入批次</h1>
        {error && <p style={{ color: 'red' }}>{error}</p>}
        <div>
          <label>批次名称: </label>
          <input value={batchName} onChange={(e) => setBatchName(e.target.value)} placeholder="如：北大法宝2024年裁定书" />
        </div>
        <div>
          <label>数据来源: </label>
          <select value={sourcePlatform} onChange={(e) => setSourcePlatform(e.target.value)}>
            <option value="">-- 选择来源 --</option>
            <option value="北大法宝">北大法宝</option>
            <option value="威科先行">威科先行</option>
            <option value="中国裁判文书网">中国裁判文书网</option>
            <option value="其他">其他</option>
          </select>
        </div>
        <div>
          <label>检索关键词: </label>
          <input value={searchKeywords} onChange={(e) => setSearchKeywords(e.target.value)} placeholder="如：中止诉讼" />
        </div>
        <div>
          <label>备注: </label>
          <input value={notes} onChange={(e) => setNotes(e.target.value)} />
        </div>
        <button onClick={handleCreateBatch}>下一步：选择文件</button>
        <Link to="/batches">返回列表</Link>
      </div>
    );
  }

  return (
    <div>
      <h1>导入文件 - 批次 #{batchId}</h1>
      {error && <p style={{ color: 'red' }}>{error}</p>}

      <div
        onDragOver={(e) => e.preventDefault()}
        onDrop={handleDrop}
        style={{ border: '2px dashed #999', padding: 40, textAlign: 'center', margin: '10px 0' }}
      >
        <p>拖拽文件或文件夹到此处</p>
        <p>或</p>
        <input ref={fileInputRef} type="file" multiple hidden onChange={(e) => addFiles(e.target.files)} />
        <input ref={folderInputRef} type="file" multiple hidden {...{ webkitdirectory: '' } as any} onChange={(e) => addFiles(e.target.files)} />
        <button onClick={() => fileInputRef.current?.click()}>选择文件</button>
        <button onClick={() => folderInputRef.current?.click()}>选择文件夹</button>
      </div>

      <p>支持格式: PDF, Word (.docx/.doc), TXT, Markdown (.md), ZIP 压缩包</p>

      {selectedEntries.length > 0 && (
        <div>
          <h3>已选文件 ({selectedEntries.length})</h3>
          <ul>
            {selectedEntries.map((e) => (
              <li key={e.id}>
                {e.file.name}
                <button onClick={() => removeFile(e.id)}>删除</button>
              </li>
            ))}
          </ul>
          <button onClick={handleUpload} disabled={uploading}>
            {uploading ? '正在导入...' : '开始导入'}
          </button>
        </div>
      )}

      <Link to="/batches">返回列表</Link>
    </div>
  );
}
