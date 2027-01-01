import { useState } from 'react'; import { useQuery, useQueryClient } from '@tanstack/react-query'; import { Link } from 'react-router-dom';
import { Search, Copy, Download, Trash2, RotateCcw, FileBarChart } from 'lucide-react';
import { api } from '../api/client'; import { Button, Card, PageTitle, Loading, Empty, ErrorState, SyntheticBanner, Badge, Input, Select, Dialog, statusTone } from '../components/ui';
import { fmtDate, fmtMoney, fmtNum } from '../utils/format'; import { useAppStore } from '../stores/appStore'; import type { Task } from '../types';
import { useT, useLang, statusLabel } from '../utils/i18n'; import { tokenLabel } from '../utils/usage';
export default function History(){
  const demo=useAppStore(s=>s.demoMode); const qc=useQueryClient(); const t=useT(); const lang=useLang();
  const q=useQuery({queryKey:['tasks',demo,lang],queryFn:api.listTasks,retry:false});
  const [kw,setKw]=useState(''); const [status,setStatus]=useState('ALL'); const [snapshot,setSnapshot]=useState<Task|null>(null); const [msg,setMsg]=useState('');
  const list=(q.data??[]).filter(x=>(status==='ALL'||x.status===status)&&x.name.includes(kw));
  async function copyTask(x:Task){try{await api.createTask({name:x.name+t('copySuffix'),survey_id:x.survey_id,sample_count:x.sample_count,config:x.config});qc.invalidateQueries({queryKey:['tasks']});setMsg(t('copiedAsDraft'));}catch(e:any){setMsg(t('copyFailed',{message:e.message}));}}
  async function restore(x:Task){try{const r=await api.taskAction(x.id,'retry');setMsg(t('restoreResult',{result:JSON.stringify(r)}));qc.invalidateQueries();}catch(e:any){setMsg(t('restoreFailed',{message:e.message}));}}
  async function exportTask(x:Task){try{const r:any=await api.createExport({task_id:x.id,format:'xlsx'});if(r?.id&&!r.demo)window.open(api.exportDownloadUrl(r.id),'_blank');setMsg(t('exportResult',{result:JSON.stringify(r)}));}catch(e:any){setMsg(t('exportFailed',{message:e.message}));}}
  return(<div><SyntheticBanner/><PageTitle title={t('history')} desc={t('historyDesc')}/>
  <div className="flex flex-wrap gap-3 mb-4"><div className="flex items-center gap-2"><Search size={16}/><Input placeholder={t('searchTasksPlaceholder')} value={kw} onChange={e=>setKw(e.target.value)}/></div>
  <Select value={status} onChange={e=>setStatus(e.target.value)} aria-label={t('statusFilter')}>{['ALL','DRAFT','RUNNING','PAUSED','COMPLETED','FAILED','CANCELLED'].map(s=><option key={s} value={s}>{s==='ALL'?t('statusAll'):statusLabel(lang,s)}</option>)}</Select></div>
  {msg&&<Card className="mb-4 text-sm">{msg}</Card>}
  {q.isError?<ErrorState error={q.error} onRetry={()=>q.refetch()}/>:q.isLoading?<Loading/>:list.length===0?<Empty/>:(
  <Card><div className="overflow-auto"><table className="tbl"><thead><tr><th>{t('colTask')}</th><th>{t('status')}</th><th>{t('colSyntheticSamples')}</th><th>Token</th><th>{t('colCost')}</th><th>{t('colCreatedAt')}</th><th>{t('actions')}</th></tr></thead>
  <tbody>{list.map(x=>(<tr key={x.id}><td><Link style={{color:'var(--color-primary)'}} to={`/monitor/${x.id}`}>{x.name}</Link></td>
    <td><Badge tone={statusTone(x.status)}>{statusLabel(lang,x.status)}</Badge></td><td>{x.completed_count}/{x.sample_count}</td><td>{tokenLabel(lang,x)}</td><td>{x.cost_usd==null?t('usageNotRecorded'):fmtMoney(x.cost_usd)}</td><td>{fmtDate(x.created_at)}</td>
    <td><div className="flex gap-1 flex-wrap">
      <Button variant="ghost" onClick={()=>setSnapshot(x)}>{t('configSnapshot')}</Button>
      <Button variant="ghost" onClick={()=>copyTask(x)}><Copy size={14}/>{t('copy')}</Button>
      <Button variant="ghost" onClick={()=>restore(x)}><RotateCcw size={14}/>{t('restore')}</Button>
      <Link to={`/pipeline/${x.id}`}><Button variant="ghost"><FileBarChart size={14}/>{t('pipeGenerateReport')}</Button></Link>
      <Button variant="ghost" onClick={()=>exportTask(x)}><Download size={14}/>{t('export')}</Button>
      <Button variant="ghost" onClick={async()=>{if(!confirm(t('confirmDeleteTask')))return;try{await api.deleteTask(x.id);setMsg(t('taskDeleted'));qc.invalidateQueries();}catch(e:any){setMsg(t('deleteFailed',{message:e.message}));}}}><Trash2 size={14}/>{t('delete')}</Button>
    </div></td></tr>))}</tbody></table></div></Card>)}
  <Dialog open={!!snapshot} title={t('configSnapshot')} onClose={()=>setSnapshot(null)}><pre className="text-xs overflow-auto whitespace-pre-wrap">{JSON.stringify(snapshot,null,2)}</pre></Dialog>
  </div>);
}
