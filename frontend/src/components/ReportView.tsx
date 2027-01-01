import { useState } from 'react';
import { AlertTriangle, CheckCircle2, Download, Info, XCircle } from 'lucide-react';
import { api } from '../api/client';
import { Button, Card } from './ui';
import Chart from './Chart';
import { useT } from '../utils/i18n';
import { fmtNum } from '../utils/format';

const fmt = (v: any, d = 3) => (v == null || Number.isNaN(Number(v)) ? '—' : Number(v).toFixed(d));

function Metric({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="rounded-lg p-3" style={{ background: 'var(--color-surface)', border: '1px solid var(--color-border)' }}>
      <div className="text-xs" style={{ color: 'var(--color-secondary)' }}>{label}</div>
      <div className="text-2xl font-bold mt-1">{value}</div>
      {sub && <div className="text-xs mt-1" style={{ color: 'var(--color-secondary)' }}>{sub}</div>}
    </div>
  );
}

const LEVEL_ICON: Record<string, any> = {
  ok: <CheckCircle2 size={16} style={{ color: 'var(--color-success)' }} />,
  warn: <AlertTriangle size={16} style={{ color: 'var(--color-warning)' }} />,
  bad: <XCircle size={16} style={{ color: 'var(--color-error)' }} />,
  info: <Info size={16} style={{ color: 'var(--color-secondary)' }} />,
};

/** 一站式报告视图：概览/结论/描述/信度/效度/相关/数据质量/下载（含问卷星格式）。 */
export default function ReportView({ report }: { report: any }) {
  const t = useT();
  const [includeSource, setIncludeSource] = useState(true);
  const [exporting, setExporting] = useState('');
  const [msg, setMsg] = useState('');
  const task = report?.task ?? {};
  const survey = report?.survey ?? {};
  const a = report?.analysis ?? {};
  const usage = task.usage ?? {};
  const rel = a.reliability ?? {};
  const desc = a.descriptive ?? {};
  const corr = a.correlation ?? {};
  const kmo = a.kmo ?? {};
  const bart = a.bartlett ?? {};
  const efa = a.efa ?? {};
  const quality = a.data_quality ?? {};
  const conclusions = report?.conclusions ?? a.conclusions ?? [];
  const wjx = report?.wjx_limits ?? {};
  const titles: Record<string, string> = {};
  (survey.questions ?? []).forEach((q: any) => { titles[q.id] = q.title; });
  const descRows = Object.entries(desc).filter(([, v]: any) => v && typeof v === 'object' && ('mean' in v || 'frequencies' in v));

  async function download(format: string) {
    setExporting(format); setMsg('');
    try {
      const r: any = await api.createExport({
        task_id: task.id, format,
        ...(format === 'wjx' ? { include_source_col: includeSource } : {}),
      });
      if (r?.demo) { setMsg(t('demoNoRealFile')); return; }
      (r?.exports ?? []).forEach((e: any) => window.open(api.exportDownloadUrl(e.id), '_blank'));
      if (r?.warnings?.length) setMsg(r.warnings.join(' '));
    } catch (e: any) { setMsg(t('pipeExportFailed', { message: e.message })); }
    finally { setExporting(''); }
  }

  return (
    <div className="space-y-4">
      <Card>
        <h3 className="font-bold mb-3">{t('pipeOverview')}</h3>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <Metric label={t('pipeSurveyName')} value={survey.title || '—'} sub={t('pipeQuestionCount') + ' ' + (survey.questions?.length ?? '—')} />
          <Metric label={t('pipeSampleTotal')} value={fmtNum(report.sample_count ?? quality.n)} />
          <Metric label={t('pipeModelUsed')} value={`${usage.provider || task.provider || '—'}`} sub={usage.model || task.model || ''} />
          <Metric label={t('pipeTokenUsage')}
            value={usage.recorded ? fmtNum(usage.total_tokens) : t('usageNotRecorded')}
            sub={usage.recorded ? t('pipeTokenDetail', {
              prompt: fmtNum(usage.prompt_tokens), completion: fmtNum(usage.completion_tokens),
              total: fmtNum(usage.total_tokens), requests: fmtNum(usage.requests),
            }) : undefined} />
        </div>
      </Card>

      {conclusions.length > 0 && (
        <Card>
          <h3 className="font-bold mb-2">{t('pipeConclusions')}</h3>
          <ul className="space-y-2 text-sm">
            {conclusions.map((c: any, i: number) => (
              <li key={i} className="flex gap-2 items-start">
                <span className="mt-0.5 shrink-0">{LEVEL_ICON[c.level] ?? LEVEL_ICON.info}</span>
                <span>{c.text}</span>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Card>
        <h3 className="font-bold mb-3">{t('tabReliability')}</h3>
        {rel.applicable === false || rel.alpha == null ? (
          <p className="text-sm" style={{ color: 'var(--color-error)' }}>{rel.error || t('notApplicable')}</p>
        ) : (
          <>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
              <Metric label={t('metricAlpha')} value={fmt(rel.alpha)} />
              <Metric label={t('metricStdAlpha')} value={fmt(rel.standardized_alpha)} />
              <Metric label={t('metricOmega')} value={fmt(rel.mcdonalds_omega)} />
              <Metric label={t('metricNK')} value={`${rel.n ?? '—'} / ${rel.k ?? '—'}`} />
            </div>
            <p className="text-sm mt-3"><strong>{t('metricItemsUsed')}：</strong>{(rel.question_ids ?? []).join(', ')}</p>
            {rel.interpretation && <p className="text-sm mt-1">{rel.interpretation}</p>}
            {rel.citc && Object.keys(rel.citc).length > 0 && (
              <div className="overflow-auto mt-3">
                <table className="tbl"><thead><tr><th>{t('colItem')}</th><th>CITC</th><th>{t('colAlphaIfDeleted')}</th></tr></thead>
                  <tbody>{Object.entries(rel.citc).map(([q, v]: any) => (
                    <tr key={q}><td>{q} {titles[q] ?? ''}</td>
                      <td style={v != null && v < 0.3 ? { color: 'var(--color-error)', fontWeight: 600 } : undefined}>{fmt(v)}</td>
                      <td>{fmt(rel.alpha_if_deleted?.[q])}</td></tr>
                  ))}</tbody></table>
              </div>
            )}
            {rel.per_dimension && Object.keys(rel.per_dimension).length > 0 && (
              <div className="overflow-auto mt-3">
                <table className="tbl"><thead><tr><th>{t('colDimension')}</th><th>α</th><th>k</th><th>n</th></tr></thead>
                  <tbody>{Object.entries(rel.per_dimension).map(([name, d]: any) => (
                    <tr key={name}><td>{name}</td><td>{d.applicable === false ? d.error : fmt(d.alpha)}</td><td>{d.k ?? '—'}</td><td>{d.n ?? '—'}</td></tr>
                  ))}</tbody></table>
              </div>
            )}
          </>
        )}
      </Card>

      <Card>
        <h3 className="font-bold mb-3">{t('pipeValidity')}</h3>
        <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
          <Metric label={t('metricKmo')} value={fmt(kmo.overall)} sub={kmo.interpretation} />
          <Metric label={t('metricBartlett')} value={bart.chi2 == null ? '—' : `χ²=${fmt(bart.chi2, 1)}`}
            sub={bart.chi2 == null ? bart.error : `df=${bart.df ?? '—'}, p=${bart.p_value == null ? '—' : bart.p_value < 0.001 ? '<0.001' : fmt(bart.p_value)}`} />
          <Metric label={t('metricItemsUsed')} value={String((kmo.question_ids ?? efa.question_ids ?? []).length)}
            sub={(kmo.question_ids ?? efa.question_ids ?? []).join(', ')} />
        </div>
        {efa.eigenvalues?.length > 0 && (
          <div className="mt-3">
            <Chart title={t('chartScree')} option={{ tooltip: {}, xAxis: { type: 'category', data: efa.eigenvalues.map((_: any, i: number) => t('factorLabel', { index: i + 1 })) }, yAxis: { type: 'value' }, series: [{ type: 'line', data: efa.eigenvalues, itemStyle: { color: '#2563EB' } }] }} />
            <p className="text-sm">{t('pipeEigenvalues')}：{efa.eigenvalues.map((v: number) => fmt(v, 2)).join(', ')}</p>
          </div>
        )}
        {efa.loadings && Object.keys(efa.loadings).length > 0 && (
          <div className="overflow-auto mt-3">
            <h4 className="font-bold mb-2">{t('loadingsTable')}</h4>
            <table className="tbl"><thead><tr><th>{t('colItem')}</th>{(efa.factor_names ?? []).map((f: string) => <th key={f}>{f}</th>)}</tr></thead>
              <tbody>{Object.entries(efa.loadings).map(([q, vals]: any) => (
                <tr key={q}><td>{q} {titles[q] ?? ''}</td>{(vals as number[]).map((v, i) => <td key={i}>{fmt(v, 2)}</td>)}</tr>
              ))}</tbody></table>
          </div>
        )}
      </Card>

      {corr.question_ids?.length > 0 && corr.matrix && (
        <Card>
          <Chart title={t('chartCorrelationHeatmap')} height={360} option={{ tooltip: { position: 'top' }, xAxis: { type: 'category', data: corr.question_ids }, yAxis: { type: 'category', data: corr.question_ids }, visualMap: { min: -1, max: 1, calculable: true, orient: 'horizontal', left: 'center' }, series: [{ type: 'heatmap', data: corr.matrix.flatMap((row: number[], i: number) => row.map((v, j) => [j, i, v == null ? null : Number(v.toFixed(2))])), label: { show: true } }] }} />
        </Card>
      )}

      <Card>
        <h3 className="font-bold mb-2">{t('descriptiveTable')}</h3>
        <div className="overflow-auto max-h-96">
          <table className="tbl"><thead><tr><th>{t('colItem')}</th><th>{t('colValid')}</th><th>{t('colMean')}</th><th>{t('colStd')}</th><th>{t('colMinMax')}</th><th>{t('colMode')}</th></tr></thead>
            <tbody>{descRows.map(([q, d]: any) => (
              <tr key={q}><td>{q} {titles[q] ?? ''}</td><td>{d.valid ?? '—'}</td><td>{fmt(d.mean, 2)}</td><td>{fmt(d.std, 2)}</td>
                <td>{d.min == null ? '—' : `${fmt(d.min, 1)}–${fmt(d.max, 1)}`}</td><td>{d.mode ?? '—'}</td></tr>
            ))}</tbody></table>
        </div>
        {descRows.some(([, d]: any) => d.mean != null) && (
          <Chart title={t('chartItemMeans')} option={{ tooltip: {}, xAxis: { type: 'category', data: descRows.filter(([, d]: any) => d.mean != null).map(([q]: any) => q) }, yAxis: { type: 'value' }, series: [{ type: 'bar', data: descRows.filter(([, d]: any) => d.mean != null).map(([, d]: any) => d.mean), itemStyle: { color: '#16A34A' } }] }} />
        )}
      </Card>

      <Card>
        <h3 className="font-bold mb-2">{t('pipeDataQuality')}</h3>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <Metric label={t('pipeDuplicates')} value={String(quality.duplicate_answer_rows ?? '—')} />
          <Metric label={t('pipeStraightline')} value={String(quality.straightline_count ?? '—')} />
          <Metric label={t('pipeMissingRate')} value={quality.missing_rate_overall == null ? '—' : `${(quality.missing_rate_overall * 100).toFixed(1)}%`} />
          <Metric label={t('pipeSourceCounts')} value={Object.entries(quality.source_counts ?? {}).map(([k, v]) => `${k}:${v}`).join(' ')} />
        </div>
      </Card>

      <Card>
        <h3 className="font-bold mb-3">{t('pipeDownloads')}</h3>
        <div className="flex flex-wrap gap-2">
          <Button disabled={!!exporting} onClick={() => download('pdf')}><Download size={16} />{exporting === 'pdf' ? t('pipeExporting') : t('pipeDownloadPdf')}</Button>
          <Button variant="outline" disabled={!!exporting} onClick={() => download('html')}><Download size={16} />{t('pipeDownloadHtml')}</Button>
          <Button variant="outline" disabled={!!exporting} onClick={() => download('xlsx')}><Download size={16} />{t('pipeDownloadExcel')}</Button>
          <Button variant="outline" disabled={!!exporting} onClick={() => download('csv')}><Download size={16} />{t('pipeDownloadCsv')}</Button>
          <Button variant="outline" disabled={!!exporting} onClick={() => download('wjx')}><Download size={16} />{t('pipeDownloadWjx')}</Button>
        </div>
        <p className="text-xs mt-3" style={{ color: 'var(--color-secondary)' }}>{t('pipeWjxHint')}</p>
        <p className="text-sm mt-1">{t('pipeWjxCols', { cols: (wjx.columns ?? '—') + (includeSource ? 0 : -1), rows: wjx.rows ?? report.sample_count ?? '—' })}</p>
        {(wjx.warnings ?? []).map((w: string, i: number) => (
          <p key={i} className="text-sm mt-2 flex gap-2" style={{ color: 'var(--color-warning)' }}>
            <AlertTriangle size={16} className="shrink-0" />{w}
          </p>
        ))}
        <label className="flex gap-2 items-center text-sm mt-3">
          <input type="checkbox" checked={includeSource} onChange={(e) => setIncludeSource(e.target.checked)} />
          {t('pipeWjxSourceCol')}
        </label>
        {msg && <p className="text-sm mt-3" style={{ color: 'var(--color-warning)' }}>{msg}</p>}
      </Card>
    </div>
  );
}
