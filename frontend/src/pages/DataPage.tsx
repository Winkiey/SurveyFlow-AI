import { useMemo, useState } from 'react'; import { useQuery } from '@tanstack/react-query';
import { Search, Download, Eye } from 'lucide-react';
import { api } from '../api/client'; import { Button, Card, PageTitle, Loading, Empty, ErrorState, SyntheticBanner, Badge, Input, Select, Dialog } from '../components/ui';
import { asList } from '../utils/format'; import { useAppStore } from '../stores/appStore';
import { useT, useLang } from '../utils/i18n';
export default function DataPage(){
  const demo=useAppStore(s=>s.demoMode); const t=useT(); const lang=useLang();
  const tasks=useQuery({queryKey:['tasks',demo,lang],queryFn:api.listTasks,retry:false});
  const [taskId,setTaskId]=useState(''); const id=taskId||tasks.data?.[0]?.id||'';
  const [page,setPage]=useState(1); const pageSize=10; const [kw,setKw]=useState(''); const [source,setSource]=useState('all');
  const [hidden,setHidden]=useState<Record<string,boolean>>({}); const [detail,setDetail]=useState<any>(null); const [msg,setMsg]=useState('');
  const samples=useQuery({queryKey:['samples-all',id,page,demo,lang],queryFn:()=>api.taskSamples(id,page,pageSize),enabled:!!id,retry:false});
  const rows=asList<any>(samples.data); const total=(samples.data as any)?.total??rows.length;
  const columns=useMemo(()=>{const s=new Set<string>();rows.forEach(r=>Object.keys(r.answers??{}).forEach(k=>s.add(k)));return [...s];},[rows]);
  const filtered=rows.filter(r=>(source==='all'||String(r.source??'synthetic').includes(source))&&(!kw||JSON.stringify(r).includes(kw)));
  async function doExport(fmt:string){ try{ const r:any=await api.createExport({task_id:id,format:fmt}); if(r?.id&&!r.demo)window.open(api.exportDownloadUrl(r.id),'_blank'); setMsg(t('exportResult',{result:JSON.stringify(r)})); }catch(e:any){setMsg(t('exportFailed',{message:e.message}));} }
  return(<div><SyntheticBanner/><PageTitle title={t('data')} desc={t('dataDesc')} actions={<><Button variant="outline" onClick={()=>doExport('xlsx')}><Download size={16}/>{t('exportExcel')}</Button><Button variant="outline" onClick={()=>doExport('csv')}>{t('exportCsv')}</Button></>}/>
  {tasks.isError&&<ErrorState error={tasks.error} onRetry={()=>tasks.refetch()}/>}
  <div className="flex flex-wrap gap-3 mb-4">
    <Select value={id} onChange={e=>{setTaskId(e.target.value);setPage(1);}} aria-label={t('selectTask')} className="input" ><>{(tasks.data??[]).map(x=><option key={x.id} value={x.id}>{x.name}</option>)}</></Select>
    <div className="flex items-center gap-2"><Search size={16}/><Input placeholder={t('searchSamplesPlaceholder')} value={kw} onChange={e=>setKw(e.target.value)}/></div>
    <Select value={source} onChange={e=>setSource(e.target.value)} aria-label={t('sourceFilter')}><option value="all">{t('allSources')}</option><option value="synthetic">{t('sourceSynthetic')}</option><option value="demo">{t('sourceDemo')}</option></Select>
  </div>
  {msg&&<Card className="mb-4 text-sm">{msg}</Card>}
  <div className="flex gap-3 flex-wrap mb-3 text-sm">{columns.map(c=>(<label key={c} className="flex gap-1"><input type="checkbox" checked={!hidden[c]} onChange={e=>setHidden({...hidden,[c]:!e.target.checked})}/>{c}</label>))}</div>
  <Card>{samples.isLoading?<Loading/>:samples.isError?<ErrorState error={samples.error} onRetry={()=>samples.refetch()}/>:filtered.length===0?<Empty/>:(
    <div className="overflow-auto"><table className="tbl"><thead><tr><th>#</th><th>{t('source')}</th>{columns.filter(c=>!hidden[c]).map(c=><th key={c}>{c}</th>)}<th>{t('actions')}</th></tr></thead>
    <tbody>{filtered.map((r,i)=>(<tr key={r.id||i}><td>{r.index??((page-1)*pageSize+i+1)}</td><td><Badge tone="var(--color-warning)">{r.source||'synthetic'} · {t('syntheticShort')}</Badge></td>{columns.filter(c=>!hidden[c]).map(c=><td key={c}>{String(r.answers?.[c]??'—')}</td>)}<td><Button variant="ghost" onClick={()=>setDetail(r)}><Eye size={14}/>{t('details')}</Button></td></tr>))}</tbody></table></div>)}
    <div className="flex items-center gap-3 mt-3 text-sm"><Button variant="outline" disabled={page<=1} onClick={()=>setPage(page-1)}>{t('prevPage')}</Button><span>{t('pageInfo',{page,total})}</span><Button variant="outline" disabled={page*pageSize>=total} onClick={()=>setPage(page+1)}>{t('nextPage')}</Button></div>
  </Card>
  <Dialog open={!!detail} title={t('sampleDetailTitle')} onClose={()=>setDetail(null)}><pre className="text-xs overflow-auto whitespace-pre-wrap">{JSON.stringify(detail,null,2)}</pre></Dialog>
  </div>);
}
