import React from 'react';
import { AlertTriangle, Check, FlaskConical, Info, Loader2, Inbox, PlayCircle, XCircle } from 'lucide-react';
import { useAppStore, PAGES_DEMO } from '../stores/appStore';
import { useT } from '../utils/i18n';
// Local primitives sharing one design-token scale (see styles/index.css).
export const Button = ({ variant = 'primary', className = '', ...p }: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'primary' | 'outline' | 'ghost' | 'danger' }) =>
  (<button className={`btn btn-${variant} ${className}`} {...p} />);
export const Card = ({ className = '', children }: { className?: string; children: React.ReactNode }) =>
  (<div className={`card ${className}`}>{children}</div>);
export const Input = (p: React.InputHTMLAttributes<HTMLInputElement>) => (<input className="input" {...p} />);
export const Textarea = (p: React.TextareaHTMLAttributes<HTMLTextAreaElement>) => (<textarea className="input" {...p} />);
export const Select = ({ children, ...p }: React.SelectHTMLAttributes<HTMLSelectElement>) => (<select className="input" {...p}>{children}</select>);
export const Label = ({ children, htmlFor }: { children: React.ReactNode; htmlFor?: string }) => (<label className="label" htmlFor={htmlFor}>{children}</label>);
/** Plain-language explanation under a field/term. */
export const Hint = ({ children }: { children: React.ReactNode }) => (<p className="hint">{children}</p>);
export const Badge = ({ children, tone }: { children: React.ReactNode; tone?: string }) =>
  (<span className="badge" style={tone ? { color: tone, borderColor: tone } : undefined}>{children}</span>);
export const Progress = ({ value }: { value: number }) => {
  const v = Math.max(0, Math.min(100, value <= 1 ? value * 100 : value));
  return (<div role="progressbar" aria-valuenow={Math.round(v)} className="w-full h-2.5 rounded-full overflow-hidden" style={{ background: 'var(--color-border)' }}>
    <div className="h-full rounded-full transition-all" style={{ width: v + '%', background: 'var(--color-primary)' }} /></div>);
};
export const PageTitle = ({ title, desc, actions }: { title: string; desc?: string; actions?: React.ReactNode }) => (
  <div className="flex flex-wrap items-start justify-between gap-3 mb-5">
    <div className="min-w-0"><h1 className="text-[22px] md:text-2xl font-bold">{title}</h1>
      {desc && <p className="text-sm mt-1 max-w-2xl" style={{ color: 'var(--color-secondary)' }}>{desc}</p>}</div>
    <div className="flex gap-2 flex-wrap">{actions}</div></div>);
export const SectionTitle = ({ children, sub }: { children: React.ReactNode; sub?: string }) => (
  <div className="mb-3"><h3 className="font-bold">{children}</h3>
    {sub && <p className="hint" style={{ marginTop: 2 }}>{sub}</p>}</div>);
export const Loading = () => { const t = useT(); return (<div className="flex items-center gap-2 py-10 justify-center" style={{ color: 'var(--color-secondary)' }}><Loader2 className="animate-spin" size={18} />{t('loading')}</div>); };
export const Empty = ({ text, action }: { text?: string; action?: React.ReactNode }) => {
  const t = useT();
  return (<div className="flex flex-col items-center gap-2 py-10 text-center" style={{ color: 'var(--color-secondary)' }}>
    <Inbox size={28} /><span className="text-sm">{text || t('empty')}</span>{action}</div>);
};
export function Alert({ tone = 'warn', children, className = '' }: { tone?: 'warn' | 'error' | 'info'; children: React.ReactNode; className?: string }) {
  const Icon = tone === 'error' ? XCircle : tone === 'info' ? Info : AlertTriangle;
  const color = tone === 'error' ? 'var(--color-error)' : tone === 'info' ? 'var(--color-primary)' : 'var(--color-warning)';
  return (<div className={`alert alert-${tone} ${className}`} role="alert">
    <Icon size={17} className="shrink-0 mt-0.5" style={{ color }} /><div className="min-w-0">{children}</div></div>);
}
export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const t = useT(); const setDemo = useAppStore(s => s.setDemoMode); const demo = useAppStore(s => s.demoMode);
  return (<div className="my-4"><Alert tone="error"><div>
    <p className="font-semibold">{t('backendRequestFailed')}</p>
    <p className="text-sm mt-1" style={{ color: 'var(--color-secondary)' }}>{error instanceof Error ? error.message : String(error)}</p>
    <div className="flex gap-2 mt-3 flex-wrap">{onRetry && <Button variant="outline" onClick={onRetry}>{t('retry')}</Button>}
      {!demo && <Button onClick={() => setDemo(true)}><PlayCircle size={16} />{t('enterDemo')}</Button>}</div>
    <p className="hint">{t('demoModeNote')}</p></div></Alert></div>);
}
/** Synthetic-data strip: always present, deliberately quiet. Demo mode is loud instead. */
export function SyntheticBanner() {
  const t = useT(); const demo = useAppStore(s => s.demoMode); const setDemo = useAppStore(s => s.setDemoMode);
  if (demo || PAGES_DEMO) {
    return (<div className="demo-strip" role="note">
      <AlertTriangle size={18} className="shrink-0" />
      <span className="flex-1 min-w-[200px]">{PAGES_DEMO ? t('pagesDemoBanner') : t('demoModeBanner')}</span>
      {!PAGES_DEMO && <Button variant="outline" onClick={() => setDemo(false)}>{t('exitDemo')}</Button>}
    </div>);
  }
  return (<div className="synthetic-strip" role="note">
    <FlaskConical size={14} className="shrink-0" /><span>{t('synthetic')}</span></div>);
}
/** Numbered step bar for the one-stop flow. Labels come without the "1." prefix stripped by caller if desired. */
export function Steps({ labels, current }: { labels: string[]; current: number }) {
  return (<ol className="steps" aria-label="steps">
    {labels.map((label, i) => {
      const n = i + 1; const state = n < current ? 'done' : n === current ? 'current' : '';
      const text = label.replace(/^\d+[.、]\s*/, '');
      return (<React.Fragment key={label}>
        {i > 0 && <li className="step-line" aria-hidden="true" />}
        <li className={`step ${state}`} aria-current={n === current ? 'step' : undefined}>
          <span className="dot">{n < current ? <Check size={15} /> : n}</span><span>{text}</span></li>
      </React.Fragment>);
    })}</ol>);
}
export function Dialog({ open, title, onClose, children }: { open: boolean; title: string; onClose: () => void; children: React.ReactNode }) {
  const t = useT(); if (!open) return null;
  return (<div className="fixed inset-0 z-50 flex items-center justify-center p-4" style={{ background: 'rgba(0,0,0,.45)' }} role="dialog" aria-modal="true" aria-label={title}>
    <div className="card w-full max-w-lg max-h-[90vh] overflow-auto">
      <div className="flex justify-between items-center mb-3"><h2 className="font-bold text-lg">{title}</h2>
        <Button variant="ghost" onClick={onClose} aria-label={t('close')}>✕</Button></div>{children}</div></div>);
}
export function Tabs({ tabs, active, onChange }: { tabs: { id: string; label: string }[]; active: string; onChange: (id: string) => void }) {
  return (<div className="flex gap-1 mb-4 flex-wrap p-1 rounded-xl w-fit max-w-full" role="tablist"
    style={{ background: 'var(--color-surface-muted)', border: '1px solid var(--color-border)' }}>
    {tabs.map(tab => (<button key={tab.id} role="tab" aria-selected={active === tab.id} onClick={() => onChange(tab.id)}
      className="btn" style={active === tab.id
        ? { background: 'var(--color-surface)', color: 'var(--color-primary)', fontWeight: 650, boxShadow: 'var(--shadow)' }
        : { background: 'transparent', color: 'var(--color-secondary)' }}>{tab.label}</button>))}</div>);
}
export const statusTone = (s: string) => s === 'COMPLETED' ? 'var(--color-success)' : s === 'FAILED' || s === 'CANCELLED' ? 'var(--color-error)' : s === 'RUNNING' ? 'var(--color-primary)' : s === 'PAUSED' ? 'var(--color-warning)' : 'var(--color-secondary)';
