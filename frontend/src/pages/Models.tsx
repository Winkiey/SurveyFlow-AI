import { useState } from 'react'; import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Plus, Pencil, Trash2, Copy, Star, PlugZap, Eye } from 'lucide-react';
import { api } from '../api/client'; import { Button, Card, PageTitle, Loading, Empty, ErrorState, SyntheticBanner, Badge, Dialog, Input, Label, Select } from '../components/ui';
import { maskKey } from '../utils/format'; import { useAppStore } from '../stores/appStore'; import type { ModelConfig } from '../types';
import { useT, useLang } from '../utils/i18n';
const empty={name:'',provider:'openai',base_url:'https://api.openai.com/v1',model:'',api_key:'',temperature:0.7,max_tokens:2048,is_default:false};
export default function Models(){
  const demo=useAppStore(s=>s.demoMode); const qc=useQueryClient(); const t=useT(); const lang=useLang();
  const q=useQuery({queryKey:['models',demo,lang],queryFn:api.listModels,retry:false});
  const [open,setOpen]=useState(false); const [editing,setEditing]=useState<ModelConfig|null>(null); const [form,setForm]=useState<any>(empty); const [msg,setMsg]=useState('');
  const invalidate=()=>qc.invalidateQueries({queryKey:['models']});
  const save=useMutation({mutationFn:async()=>{ const body={...form}; if(!body.api_key)delete body.api_key; return editing?api.updateModel(editing.id,body):api.createModel(body); },onSuccess:()=>{setOpen(false);setForm(empty);invalidate();setMsg(t('modelSavedNote'));},onError:(e:any)=>setMsg(t('saveFailed',{message:e.message}))});
  const del=useMutation({mutationFn:(id:string)=>api.deleteModel(id),onSuccess:invalidate,onError:(e:any)=>setMsg(e.message)});
  const test=useMutation({mutationFn:(id:string)=>api.testModel(id),onSuccess:(r:any)=>setMsg(t('testResult',{result:JSON.stringify(r)})),onError:(e:any)=>setMsg(t('testFailed',{message:e.message}))});
  const startEdit=(m?:ModelConfig)=>{setEditing(m??null);setForm(m?{...empty,...m,api_key:''}:empty);setOpen(true);};
  return(<div><SyntheticBanner/><PageTitle title={t('models')} desc={t('modelsDesc')} actions={<Button onClick={()=>startEdit()}><Plus size={16}/>{t('addModel')}</Button>}/>
  {msg&&<Card className="mb-4 text-sm">{msg}</Card>}
  {q.isError?<ErrorState error={q.error} onRetry={()=>q.refetch()}/>:q.isLoading?<Loading/>:(q.data?.length??0)===0?<Empty text={t('noModelsYet')}/>:(
  <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-4">{q.data!.map(m=>(<Card key={m.id}>
    <div className="flex justify-between"><h3 className="font-bold">{m.name}</h3>{m.is_default&&<Badge tone="var(--color-primary)">{t('defaultBadge')}</Badge>}</div>
    <dl className="text-sm mt-2 space-y-1" style={{color:'var(--color-secondary)'}}>
      <div>{t('providerLabel',{provider:m.provider})}</div><div>Model: {m.model}</div><div className="break-all">Base URL: {m.base_url||'—'}</div>
      <div>API Key: {maskKey(m.api_key_masked)}</div><div>{t('temperatureLabel',{value:m.temperature??'—'})}</div>
      <div className="flex gap-1 flex-wrap">{(m.capabilities??[]).map(c=><Badge key={c}>{c}</Badge>)}</div></dl>
    <div className="flex flex-wrap gap-2 mt-3">
      <Button variant="outline" disabled={test.isPending} onClick={()=>test.mutate(m.id)}><PlugZap size={14}/>{t('testConnection')}</Button>
      <Button variant="ghost" onClick={()=>startEdit(m)}><Pencil size={14}/>{t('edit')}</Button>
      <Button variant="ghost" onClick={async()=>{await api.createModel({name:m.name+t('copySuffix'),provider:m.provider,base_url:m.base_url,model:m.model,temperature:m.temperature});invalidate();}}><Copy size={14}/>{t('copy')}</Button>
      {!m.is_default&&<Button variant="ghost" onClick={async()=>{await api.updateModel(m.id,{is_default:true});invalidate();}}><Star size={14}/>{t('setDefault')}</Button>}
      <Button variant="ghost" onClick={()=>alert(t('capabilitiesAlert',{list:(m.capabilities??[]).join(', ')||t('capabilitiesUnknown')}))}><Eye size={14}/>{t('capabilities')}</Button>
      <Button variant="ghost" onClick={()=>{if(confirm(t('confirmDeleteModel')))del.mutate(m.id);}}><Trash2 size={14}/>{t('delete')}</Button>
    </div></Card>))}</div>)}
  <Dialog open={open} title={editing?t('editModel'):t('addModel')} onClose={()=>setOpen(false)}>
    <div className="space-y-3">
      <div><Label>{t('name')}</Label><Input value={form.name} onChange={e=>setForm({...form,name:e.target.value})} placeholder={t('modelNamePlaceholder')}/></div>
      <div><Label>{t('provider')}</Label><Select value={form.provider} onChange={e=>setForm({...form,provider:e.target.value})}>{['openai','anthropic','deepseek','qwen','moonshot','ollama','custom'].map(p=><option key={p} value={p}>{p}</option>)}</Select></div>
      <div><Label>Base URL</Label><Input value={form.base_url} onChange={e=>setForm({...form,base_url:e.target.value})}/></div>
      <div><Label>Model</Label><Input value={form.model} onChange={e=>setForm({...form,model:e.target.value})} placeholder="gpt-4o-mini"/></div>
      <div><Label>{t('apiKeyLabel')}</Label><Input type="password" autoComplete="off" value={form.api_key} onChange={e=>setForm({...form,api_key:e.target.value})} placeholder="sk-..."/></div>
      <div className="grid grid-cols-2 gap-3"><div><Label>{t('temperature')}</Label><Input type="number" step="0.1" min="0" max="2" value={form.temperature} onChange={e=>setForm({...form,temperature:Number(e.target.value)})}/></div>
      <div><Label>Max Tokens</Label><Input type="number" value={form.max_tokens} onChange={e=>setForm({...form,max_tokens:Number(e.target.value)})}/></div></div>
      <label className="flex gap-2 text-sm"><input type="checkbox" checked={!!form.is_default} onChange={e=>setForm({...form,is_default:e.target.checked})}/>{t('setAsDefaultModel')}</label>
      <div className="flex justify-end gap-2"><Button variant="outline" onClick={()=>setOpen(false)}>{t('cancel')}</Button><Button disabled={!form.name||!form.model||save.isPending} onClick={()=>save.mutate()}>{save.isPending?t('saving'):t('save')}</Button></div>
    </div></Dialog></div>);
}
