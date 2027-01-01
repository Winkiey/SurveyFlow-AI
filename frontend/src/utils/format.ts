import { useAppStore } from '../stores/appStore';
import { tr } from './i18n';
const locale = () => (useAppStore.getState().lang === 'en' ? 'en-US' : 'zh-CN');
export const fmtNum=(n?:number|null)=> n==null||Number.isNaN(n)?'—':new Intl.NumberFormat(locale()).format(n);
export const fmtMoney=(n?:number|null)=> n==null||Number.isNaN(n)?'—':'$'+n.toFixed(4);
export const fmtPct=(n?:number|null)=>{ if(n==null||Number.isNaN(n))return '—'; const v=n<=1?n*100:n; return v.toFixed(1)+'%'; };
export const fmtDate=(s?:string)=>{ if(!s)return '—'; const d=new Date(s); return Number.isNaN(d.getTime())?s:d.toLocaleString(locale()); };
export const fmtDuration=(sec?:number|null)=>{ if(sec==null||Number.isNaN(sec))return '—'; const m=Math.floor(sec/60),s=Math.floor(sec%60); return m>0?`${m}m ${s}s`:`${s}s`; };
export function maskKey(k?:string){ if(!k)return tr('notConfigured'); if(k.includes('***')||k.includes('••'))return k; return k.length<=8?'••••':k.slice(0,3)+'••••'+k.slice(-4); }
export function unwrap<T>(payload:any):T{ if(payload&&typeof payload==='object'&&'data' in payload) return payload.data as T; return payload as T; }
export function asList<T>(payload:any):T[]{ const d=unwrap<any>(payload); if(Array.isArray(d))return d; if(d&&Array.isArray(d.items))return d.items; if(d&&Array.isArray(d.results))return d.results; if(d&&Array.isArray(d.list))return d.list; return []; }
export function downloadJson(name:string,data:unknown){ const blob=new Blob([JSON.stringify(data,null,2)],{type:'application/json'}); const a=document.createElement('a'); a.href=URL.createObjectURL(blob); a.download=name; a.click(); URL.revokeObjectURL(a.href); }
