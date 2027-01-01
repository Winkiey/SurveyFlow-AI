import { useState } from 'react'; import { useQuery, useQueryClient } from '@tanstack/react-query'; import { Link } from 'react-router-dom';
import { Search, Copy, Download, Pencil, Plus } from 'lucide-react';
import { api } from '../api/client'; import { Button, Card, PageTitle, Loading, Empty, ErrorState, SyntheticBanner, Badge, Input, Dialog, Textarea } from '../components/ui';
import { fmtDate, downloadJson } from '../utils/format'; import { useAppStore } from '../stores/appStore'; import type { Survey } from '../types';
import { useT, useLang } from '../utils/i18n';
export default function Surveys(){
  const demo=useAppStore(s=>s.demoMode); const qc=useQueryClient(); const t=useT(); const lang=useLang();
  const q=useQuery({queryKey:['surveys',demo,lang],queryFn:api.listSurveys,retry:false});
  const [kw,setKw]=useState(''); const [editing,setEditing]=useState<Survey|null>(null); const [msg,setMsg]=useState('');
  const list=(q.data??[]).filter(s=>s.title.includes(kw));
  return(<div><SyntheticBanner/><PageTitle title={t('surveys')} desc={t('surveysDesc')} actions={<Link to="/tasks/new"><Button><Plus size={16}/>{t('importSurvey')}</Button></Link>}/>
  <div className="flex items-center gap-2 mb-4 max-w-md"><Search size={16}/><Input placeholder={t('searchSurveyPlaceholder')} value={kw} onChange={e=>setKw(e.target.value)} aria-label={t('searchSurvey')}/></div>
  {msg&&<Card className="mb-4 text-sm">{msg}</Card>}
  {q.isError?<ErrorState error={q.error} onRetry={()=>q.refetch()}/>:q.isLoading?<Loading/>:list.length===0?<Empty/>:(
  <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-4">{list.map(s=>(<Card key={s.id}>
    <h3 className="font-bold">{s.title}</h3><p className="text-sm mt-1" style={{color:'var(--color-secondary)'}}>{s.description||t('noDescription')}</p>
    <div className="flex gap-2 mt-2 flex-wrap"><Badge>{t('questionCount',{count:s.questions.length})}</Badge><Badge>{t('dimensionCount',{count:(s.dimensions??[]).length})}</Badge>{s.version!=null&&<Badge>{t('versionBadge',{version:s.version})}</Badge>}{s.source_type&&<Badge>{s.source_type}</Badge>}</div>
    <div className="text-xs mt-2" style={{color:'var(--color-secondary)'}}>{t('updatedAt',{date:fmtDate(s.updated_at||s.created_at)})}</div>
    <div className="flex flex-wrap gap-2 mt-3">
      <Button variant="outline" onClick={()=>setEditing(JSON.parse(JSON.stringify(s)))}><Pencil size={14}/>{t('edit')}</Button>
      <Button variant="ghost" onClick={async()=>{try{await api.createSurvey({...s,id:undefined,title:s.title+t('copySuffix')});qc.invalidateQueries({queryKey:['surveys']});setMsg(t('copied'));}catch(e:any){setMsg(t('copyFailed',{message:e.message}));}}}><Copy size={14}/>{t('copy')}</Button>
      <Button variant="ghost" onClick={()=>downloadJson(s.title+'.json',s)}><Download size={14}/>{t('exportJson')}</Button>
    </div></Card>))}</div>)}
  <Dialog open={!!editing} title={t('editSurvey')} onClose={()=>setEditing(null)}>{editing&&<div className="space-y-3">
    <div><label className="label">{t('title')}</label><Input value={editing.title} onChange={e=>setEditing({...editing,title:e.target.value})}/></div>
    <div><label className="label">{t('description')}</label><Textarea value={editing.description||''} onChange={e=>setEditing({...editing,description:e.target.value})}/></div>
    <p className="text-sm" style={{color:'var(--color-secondary)'}}>{t('editSurveyHint',{count:editing.questions.length})}</p>
    <div className="flex justify-end gap-2"><Button variant="outline" onClick={()=>setEditing(null)}>{t('cancel')}</Button>
    <Button onClick={async()=>{try{await api.updateSurvey(editing.id,editing);setEditing(null);qc.invalidateQueries({queryKey:['surveys']});setMsg(t('savedVersionNote'));}catch(e:any){setMsg(t('saveFailed',{message:e.message}));}}}>{t('save')}</Button></div>
  </div>}</Dialog></div>);
}
