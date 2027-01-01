import { useEffect, useRef, useState } from 'react'; import { useParams, Link } from 'react-router-dom'; import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Pause, Play, Square, RotateCcw, Download, FileBarChart } from 'lucide-react';
import { api } from '../api/client'; import { Button, Card, PageTitle, Loading, Empty, ErrorState, SyntheticBanner, Badge, Progress, statusTone, Select } from '../components/ui';
import { fmtNum, fmtMoney, fmtPct, fmtDuration, asList } from '../utils/format'; import { useAppStore } from '../stores/appStore';
import { useT, useLang, statusLabel, translate, type I18nKey } from '../utils/i18n'; import { tokenLabel } from '../utils/usage';
export default function Monitor(){
  const {id:routeId}=useParams(); const demo=useAppStore(s=>s.demoMode); const qc=useQueryClient(); const t=useT(); const lang=useLang();
  const tasks=useQuery({queryKey:['tasks',demo,lang],queryFn:api.listTasks,retry:false});
  const [selected,setSelected]=useState(routeId||'');
  const id=routeId||selected||tasks.data?.[0]?.id||'';
  const [msg,setMsg]=useState(''); const [sseLogs,setSseLogs]=useState<string[]>([]); const [sseKey,setSseKey]=useState<I18nKey>('sseDisconnected');
  const runningRef=useRef(false);
  const task=useQuery({queryKey:['task',id,demo,lang],queryFn:()=>api.getTask(id),enabled:!!id,retry:false,refetchInterval:(q)=>{const s=(q.state.data as any)?.status;return s&&['RUNNING','PENDING','ANALYZING','EXPORTING'].includes(s)?3000:false;}});
  const logs=useQuery({queryKey:['logs',id,demo,lang],queryFn:()=>api.taskLogs(id),enabled:!!id,retry:false,refetchInterval:5000});
  const samples=useQuery({queryKey:['samples',id,demo,lang],queryFn:()=>api.taskSamples(id,1,5),enabled:!!id,retry:false,refetchInterval:5000});
  useEffect(()=>{ if(!id||demo){setSseKey(demo?'sseDemoPolling':'sseDisconnected');return;}
    let es:EventSource|null=null;
    try{ es=new EventSource(api.eventsUrl(id)); setSseKey('sseConnecting');
      es.onmessage=(e)=>{setSseKey('sseConnected');setSseLogs(prev=>[...prev.slice(-49),e.data]);qc.invalidateQueries({queryKey:['task',id]});};
      es.onerror=()=>{setSseKey('sseFallback');es?.close();};
    }catch{ setSseKey('sseFallbackShort'); }
    return ()=>es?.close();
  },[id,demo]);
  const taskData=task.data; const logList:string[]=[...asList<any>(logs.data).map((l:any)=>typeof l==='string'?l:(l.message||JSON.stringify(l))),...sseLogs];
  const sampleList=asList<any>(samples.data);
  async function act(action:string){ try{ const r=await api.taskAction(id,action); setMsg(t('actionResult',{action,result:JSON.stringify(r)})); qc.invalidateQueries(); }catch(e:any){setMsg(t('actionFailed',{action,message:e.message}));} }
  async function doExport(){ try{ const r:any=await api.createExport({task_id:id,format:'xlsx'}); if(r?.id&&!r.demo)window.open(api.exportDownloadUrl(r.id),'_blank'); setMsg(t('exportResult',{result:JSON.stringify(r)})); }catch(e:any){setMsg(t('exportFailed',{message:e.message}));} }
  const elapsed=taskData?.created_at?Math.max(0,(Date.now()-new Date(taskData.created_at).getTime())/1000):undefined;
  const speed=taskData&&elapsed? (taskData.completed_count/Math.max(1,elapsed/60)).toFixed(1):'—';
  return(<div><SyntheticBanner/><PageTitle title={t('monitor')} desc={t('monitorDesc')}/>
  {tasks.isError&&<ErrorState error={tasks.error} onRetry={()=>tasks.refetch()}/>}
  {!routeId&&<div className="mb-4 max-w-md"><Select value={id} onChange={e=>setSelected(e.target.value)} aria-label={t('selectTask')}>{(tasks.data??[]).map(x=><option key={x.id} value={x.id}>{x.name} ({statusLabel(lang,x.status)})</option>)}</Select></div>}
  {msg&&<Card className="mb-4 text-sm break-words">{msg}</Card>}
  {!id?<Empty text={t('noTaskCreateFirst')}/>:task.isLoading?<Loading/>:task.isError?<ErrorState error={task.error} onRetry={()=>task.refetch()}/>:taskData&&(<>
    <Card className="mb-4"><div className="flex flex-wrap justify-between gap-3"><div><h2 className="font-bold text-lg">{taskData.name}</h2><div className="text-sm" style={{color:'var(--color-secondary)'}}>{t('stageLabel',{status:statusLabel(lang,taskData.status),sse:translate(lang,sseKey)})}</div></div><Badge tone={statusTone(taskData.status)}>{statusLabel(lang,taskData.status)}</Badge></div>
      <div className="my-3"><Progress value={taskData.progress}/><div className="text-sm mt-1">{t('progressSummary',{pct:fmtPct(taskData.progress),done:taskData.completed_count,remaining:Math.max(0,taskData.sample_count-taskData.completed_count-taskData.failed_count),failed:taskData.failed_count,total:taskData.sample_count})}</div></div>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 text-sm">
        <div>{t('speed')}<br/><strong>{t('speedValue',{value:speed})}</strong></div><div>{t('elapsed')}<br/><strong>{fmtDuration(elapsed)}</strong></div>
        <div>{t('eta')}<br/><strong>{fmtDuration(taskData.eta_seconds)}</strong></div><div>{t('callCount')}<br/><strong>{taskData.call_count==null?t('usageNotRecorded'):fmtNum(taskData.call_count)}</strong></div>
        <div>Token<br/><strong>{tokenLabel(lang,taskData)}</strong></div><div>{t('cost')}<br/><strong>{taskData.cost_usd==null?t('usageNotRecorded'):fmtMoney(taskData.cost_usd)}</strong></div>
        <div>{t('usageProviderModel')}<br/><strong>{taskData.provider?`${taskData.provider} / ${taskData.model??''}`:'—'}</strong></div><div>{t('usagePromptCompletion')}<br/><strong>{taskData.prompt_tokens==null?t('usageNotRecorded'):`${fmtNum(taskData.prompt_tokens)} / ${fmtNum(taskData.completion_tokens)}`}</strong></div></div>
      <div className="flex flex-wrap gap-2 mt-4">
        <Button variant="outline" disabled={taskData.status!=='RUNNING'} onClick={()=>act('pause')}><Pause size={16}/>{t('pause')}</Button>
        <Button variant="outline" disabled={taskData.status!=='PAUSED'} onClick={()=>act('resume')}><Play size={16}/>{t('resume')}</Button>
        <Button variant="danger" disabled={['COMPLETED','CANCELLED','FAILED'].includes(taskData.status)} onClick={()=>{if(confirm(t('confirmStopTask')))act('cancel');}}><Square size={16}/>{t('stop')}</Button>
        <Button variant="outline" disabled={taskData.failed_count===0&&taskData.status!=='FAILED'} onClick={()=>act('retry')}><RotateCcw size={16}/>{t('retryFailed')}</Button>
        <Link to={`/pipeline/${id}`}><Button><FileBarChart size={16}/>{t('pipeGenerateReport')}</Button></Link>
        <Button variant="outline" onClick={doExport}><Download size={16}/>{t('export')}</Button>
        <Link to="/data"><Button variant="ghost">{t('viewData')}</Button></Link>
      </div></Card>
    <div className="grid lg:grid-cols-2 gap-4">
      <Card><h3 className="font-bold mb-2">{t('latestSyntheticAnswer')}</h3>{sampleList.length===0?<Empty/>:<pre className="text-xs overflow-auto max-h-80 whitespace-pre-wrap">{JSON.stringify(sampleList[sampleList.length-1]?.answers??sampleList[sampleList.length-1],null,2)}</pre>}</Card>
      <Card><h3 className="font-bold mb-2">{t('liveLogs')}</h3><div className="text-xs font-mono space-y-1 max-h-80 overflow-auto">{logList.length===0?<Empty text={t('noLogs')}/>:logList.map((l,i)=><div key={i}>{l}</div>)}</div></Card>
    </div></>)}
  </div>);
}
