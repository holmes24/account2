import { useEffect, useState } from 'react';
import { Download, FileText, RotateCw, ZoomIn, ZoomOut } from 'lucide-react';
import { Button, EmptyState, Select } from './ui';

export interface ViewerFile {
  id: number | string;
  name: string;
  url: string;
  label?: string;
}

const kind = (name: string) => {
  const n = name.toLowerCase();
  if (/\.(png|jpe?g|webp|gif)$/.test(n)) return 'image';
  if (n.endsWith('.pdf')) return 'pdf';
  if (/\.(txt|csv)$/.test(n)) return 'text';
  return 'other';
};

/** The original document, kept beside the values that were read from it. Zoom and rotate for photos of bills. */
export function FileViewer({ files, title = 'Original document' }: { files: ViewerFile[]; title?: string }) {
  const [current, setCurrent] = useState(0);
  const [zoom, setZoom] = useState(1);
  const [turn, setTurn] = useState(0);
  const [text, setText] = useState<string | null>(null);
  const f = files[current];
  useEffect(() => {
    setZoom(1);
    setTurn(0);
    setText(null);
    if (f && kind(f.name) === 'text') fetch(f.url, { credentials: 'same-origin' }).then((r) => r.text()).then(setText).catch(() => setText('Could not open this file.'));
  }, [f]);
  return (
    <section className="panel viewer" aria-label={title}>
      <div className="panel-head">
        {files.length > 1 ? (
          <Select aria-label="Choose document" value={current} onChange={(e) => setCurrent(Number(e.target.value))}>
            {files.map((x, i) => <option key={x.id} value={i}>{x.label ? `${x.label}: ` : ''}{x.name}</option>)}
          </Select>
        ) : (
          <b className="row" style={{ gap: 6, minWidth: 0 }}><FileText size={15} /><span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{f ? (f.label ? `${f.label}: ` : '') + f.name : title}</span></b>
        )}
        {f && (
          <div className="row" style={{ gap: 2 }}>
            {kind(f.name) === 'image' && (
              <>
                <Button variant="ghost" size="sm" aria-label="Zoom out" onClick={() => setZoom((z) => Math.max(0.25, z - 0.25))} icon={<ZoomOut size={15} />} />
                <Button variant="ghost" size="sm" aria-label="Zoom in" onClick={() => setZoom((z) => Math.min(4, z + 0.25))} icon={<ZoomIn size={15} />} />
                <Button variant="ghost" size="sm" aria-label="Rotate" onClick={() => setTurn((t) => (t + 90) % 360)} icon={<RotateCw size={15} />} />
              </>
            )}
            <a className="btn ghost sm" href={f.url} target="_blank" rel="noopener" aria-label="Open or download the original"><Download size={15} /></a>
          </div>
        )}
      </div>
      <div className="viewer-stage">
        {!f ? (
          <EmptyState title="No original file" sub="This record was typed in. Attach the source file in the classic view if one exists." />
        ) : kind(f.name) === 'image' ? (
          <img src={f.url} alt={'Original: ' + f.name} style={{ transform: `scale(${zoom}) rotate(${turn}deg)`, maxWidth: zoom === 1 && turn % 180 === 0 ? '100%' : undefined }} />
        ) : kind(f.name) === 'pdf' ? (
          <iframe title={'Original: ' + f.name} src={f.url} />
        ) : kind(f.name) === 'text' ? (
          <pre>{text ?? 'Opening…'}</pre>
        ) : (
          <EmptyState title="Preview not available" sub="Spreadsheets and other files open in their own program." action={<a className="btn" href={f.url} target="_blank" rel="noopener"><Download size={15} />Open the original</a>} />
        )}
      </div>
    </section>
  );
}
