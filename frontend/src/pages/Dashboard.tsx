import { useQuery } from '@tanstack/react-query'; import { Link, useNavigate } from 'react-router-dom';
import { PlusCircle, Cpu, FileQuestion, BarChart3, Activity, Coins, Layers, ListTodo } from 'lucide-react';
import { api } from '../api/client'; import { Button, Card, PageTitle, Loading, Empty, ErrorState, SyntheticBanner, Badge, Progress, statusTone } from '../components/ui';
import { fmtNum, fmtMoney, fmtDate, fmtPct } from '../utils/format'; import { useAppStore } from '../stores/appStore';
import { useT, useLang, statusLabel } from '../utils/i18n';
export default function Dashboard(){
  const demo=useAppStore(s=>s.demoMode); const nav=useNavigate(); const t=useT(); const lang=useLang();
  const tasks=useQuery({queryKey:['tasks',demo,lang],queryFn:api.listTasks,retry:false});
  const models=useQuery({queryKey:['models',demo,lang],queryFn:api.listModels,retry:false});
  const list=tasks.data??[]; const active=list.filter(x=>['RUNNING','PENDING','PARSING','VALIDATING','ANALYZING','EXPORTING'].includes(x.status)).length;
  const samples=list.reduce((a,x)=>a+(x.completed_count||0),0); const recorded=list.filter(x=>x.total_tokens!=null); const tokens=recorded.reduce((a,x)=>a+(x.total_tokens||0),0); const cost=list.reduce((a,x)=>a+(x.cost_usd||0),0);
  return(<div><SyntheticBanner/><PageTitle title={t('dashboard')} desc={t('dashboardDesc')} actions={<Button onClick={()=>nav('/tasks/new')}><PlusCircle size={16}/>{t('newTask')}</Button>}/>
  {tasks.isError&&<ErrorState error={tasks.error} onRetry={()=>tasks.refetch()}/>}
  <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-4">
    {[{icon:ListTodo,label:t('statActiveTasks'),value:`${active} / ${list.length}`},{icon:Layers,label:t('statSamples'),value:fmtNum(samples)},{icon:Coins,label:t('statTokenCost'),value:recorded.length?`${fmtNum(tokens)} · ${fmtMoney(cost)}`:t('usageNotRecorded')},{icon:Cpu,label:t('statModels'),value:models.isLoading?t('checking'):models.isError?t('notConnected'):t('modelCount',{count:models.data?.length??0})}].map(({icon:Icon,label,value})=>(<Card key={label}><div className="flex items-center gap-2 text-sm" style={{color:'var(--color-secondary)'}}><Icon size={16}/>{label}</div><div className="text-xl font-bold mt-2">{value}</div></Card>))}
  </div>
  <div className="grid lg:grid-cols-3 gap-4">
    <Card className="lg:col-span-2"><h2 className="font-bold mb-3">{t('recentTasks')}</h2>
      {tasks.isLoading?<Loading/>:list.length===0?<Empty text={t('noTasksYet')}/>:(<div className="space-y-3">{list.slice(0,6).map(x=>(<div key={x.id} className="border rounded-lg p-3" style={{borderColor:'var(--color-border)'}}><div className="flex justify-between gap-2 flex-wrap"><Link className="font-medium" style={{color:'var(--color-primary)'}} to={`/monitor/${x.id}`}>{x.name}</Link><Badge tone={statusTone(x.status)}>{statusLabel(lang,x.status)}</Badge></div><div className="text-xs my-2" style={{color:'var(--color-secondary)'}}>{fmtDate(x.created_at)} · {t('syntheticSamplesProgress',{done:x.completed_count,total:x.sample_count})} · {fmtPct(x.progress)}</div><Progress value={x.progress}/></div>))}</div>)}
    </Card>
    <div className="space-y-4">
      <Card><h2 className="font-bold mb-3">{t('quickLinks')}</h2><div className="grid grid-cols-2 gap-2">
        <Button variant="outline" onClick={()=>nav('/models')}><Cpu size={16}/>{t('configureModel')}</Button>
        <Button variant="outline" onClick={()=>nav('/surveys')}><FileQuestion size={16}/>{t('importSurvey')}</Button>
        <Button variant="outline" onClick={()=>nav('/monitor')}><Activity size={16}/>{t('monitor')}</Button>
        <Button variant="outline" onClick={()=>nav('/analysis')}><BarChart3 size={16}/>{t('analysis')}</Button></div></Card>
      <Card><h2 className="font-bold mb-2">{t('gettingStarted')}</h2><ol className="list-decimal ml-5 text-sm space-y-2"><li>{t('guide1')}</li><li>{t('guide2')}</li><li>{t('guide3')}</li><li>{t('guide4')}</li></ol>
      <Button className="mt-3" onClick={()=>nav('/tasks/new')}>{t('runExampleSurvey')}</Button></Card>
    </div>
  </div></div>);
}
