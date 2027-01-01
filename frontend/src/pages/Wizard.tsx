import { useMemo, useState } from 'react'; import { useNavigate } from 'react-router-dom'; import { useQuery } from '@tanstack/react-query';
import { Upload, Link2, FolderOpen, FileJson, FileText, Sparkles, ChevronLeft, ChevronRight, Play, Save, Eye, AlertTriangle, CheckCircle2 } from 'lucide-react';
import { api } from '../api/client'; import { Button, Card, PageTitle, SyntheticBanner, Badge, Input, Label, Select, Textarea, Tabs, Progress, Loading } from '../components/ui';
import { QUESTION_TYPE_LABELS, type Survey } from '../types'; import { demoSurveyFor } from '../utils/mock'; import { useAppStore } from '../stores/appStore'; import { fmtMoney, fmtNum, fmtDate } from '../utils/format';
import { useT, useLang, type I18nKey } from '../utils/i18n';
const STEP_KEYS: I18nKey[] = ['stepImport','stepConfirm','stepModel','stepSamples','stepStats','stepRun'];
export default function Wizard(){
  const nav=useNavigate(); const demo=useAppStore(s=>s.demoMode); const t=useT(); const lang=useLang();
  const [step,setStep]=useState(0); const [tab,setTab]=useState('existing'); const [url,setUrl]=useState(''); const [content,setContent]=useState(''); const [title,setTitle]=useState('');
  const [survey,setSurvey]=useState<Survey|null>(null); const [msg,setMsg]=useState(''); const [busy,setBusy]=useState(false);
  const [modelId,setModelId]=useState(''); const [objectiveModel,setObjectiveModel]=useState(''); const [subjectiveModel,setSubjectiveModel]=useState('');
  const [cfg,setCfg]=useState<any>({sample_count:100,requirement:'',per_question:'',min_words:20,max_words:200,language:useAppStore.getState().lang==='en'?'en':'zh-CN',batch_size:10,concurrency:4,seed:42,max_cost_usd:5,temperature:0.7});
  const [stats,setStats]=useState<any>({reliability:true,kmo:true,bartlett:true,efa:true,descriptive:true,correlation:true,missing:'listwise',export_format:'xlsx'});
  const [estimate,setEstimate]=useState<any>(null);
  const models=useQuery({queryKey:['models',demo,lang],queryFn:api.listModels,retry:false});
  const existing=useQuery({queryKey:['surveys',demo,lang],queryFn:api.listSurveys,retry:false,enabled:step===0});
  const typeStats=useMemo(()=>{const m:Record<string,number>={};survey?.questions.forEach(q=>m[q.type]=(m[q.type]||0)+1);return m;},[survey]);
  const anomalies=useMemo(()=>survey?survey.questions.filter(q=>(['single_choice','multiple_choice','dropdown'].includes(q.type)&&!(q.options?.length))||q.parse_status==='error'||!q.title):[],[survey]);
  async function doParse(kind:string){
    setBusy(true);setMsg('');
    try{
      let s:Survey;
      if(kind==='demo'){ s=demoSurveyFor(lang); if(!demo)setMsg(t('exampleLoadedNote')); }
      else if(kind==='url') s=await api.parseSurvey({source_type:'url',url,title:title||undefined});
      else if(kind==='json') s=await api.parseSurvey({source_type:'json',content,title:title||undefined});
      else if(kind==='html') s=await api.parseSurvey({source_type:'html',content,title:title||undefined});
      else s=await api.parseSurvey({source_type:'text',content,title:title||undefined});
      setSurvey(s); setStep(1);
    }catch(e:any){ setMsg(t('parseFailed',{message:e.message})); }
    finally{setBusy(false);}
  }
  async function pickExisting(id:string){
    setBusy(true);setMsg('');
    try{ const s=await api.getSurvey(id); setSurvey(s); setStep(1); }
    catch(e:any){ setMsg(t('existingSurveyLoadFailed',{message:e.message})); }
    finally{setBusy(false);}
  }
  async function onFile(e:React.ChangeEvent<HTMLInputElement>){
    const f=e.target.files?.[0]; if(!f)return;
    if(/\.(xlsx|xls|csv)$/i.test(f.name)){ setBusy(true); try{ const r:any=await api.importDataset(f); setMsg(t('datasetUploadedNote',{result:JSON.stringify(r)})); }catch(err:any){setMsg(t('uploadFailed',{message:err.message}));} finally{setBusy(false);} return; }
    const text=await f.text(); setContent(text); setTab(f.name.endsWith('.json')?'json':'html');
  }
  async function parseRequirement(){ setBusy(true); try{ const r=await api.parseRules({text:cfg.requirement,survey_id:survey?.id}); setMsg(t('requirementParseResult',{result:JSON.stringify(r)})); const pc=r?.config??r?.parsed; if(pc?.sample_count)setCfg({...cfg,sample_count:pc.sample_count}); }catch(e:any){setMsg(t('requirementParseFailed',{message:e.message}));} finally{setBusy(false);} }
  async function createAnd(action:'draft'|'preview'|'start'){
    if(!survey){setMsg(t('importSurveyFirst'));return;}
    setBusy(true);
    try{
      let sid=survey.id;
      if(!demo && (sid.startsWith('demo-')||!sid)){ const created=await api.createSurvey({...survey,id:undefined}); sid=created.id; }
      const config={name:title||survey.title+t('simulationTaskSuffix'),sample_count:action==='preview'?Math.min(5,cfg.sample_count):cfg.sample_count,batch_size:cfg.batch_size,concurrency:cfg.concurrency,random_seed:cfg.seed,language:cfg.language,subjective_max_length:cfg.max_words,natural_language:cfg.requirement,model_profile_id:modelId||undefined,objective_model_id:objectiveModel||undefined,subjective_model_id:subjectiveModel||undefined,statistics:{descriptive:stats.descriptive,cronbach_alpha:stats.reliability,omega:stats.reliability,citc:stats.reliability,kmo:stats.kmo,bartlett:stats.bartlett,efa:stats.efa,correlation:stats.correlation},budget:{enabled:true,max_cost_usd:cfg.max_cost_usd},output_formats:[stats.export_format||'xlsx','csv','json']};
      const task=await api.createTask({name:config.name,survey_id:sid,config});
      if(action!=='draft'){ const r=await api.taskAction(task.id,'start'); setMsg(JSON.stringify(r)); }
      nav('/monitor/'+task.id);
    }catch(e:any){ setMsg(t('createFailed',{message:e.message})); } finally{setBusy(false);}
  }
  async function doEstimate(){ setBusy(true); try{ if(demo||!survey?.id){ setEstimate({calls:cfg.sample_count,tokens:cfg.sample_count*(survey?.questions.length??5)*180,cost_usd:cfg.sample_count*0.004,demo:true}); } else { const task=await api.createTask({name:t('estimateDraftName'),survey_id:survey.id,config:{sample_count:cfg.sample_count,batch_size:cfg.batch_size,concurrency:cfg.concurrency,random_seed:cfg.seed}}); setEstimate(await api.taskAction(task.id,'estimate')); } }catch(e:any){ setEstimate({calls:cfg.sample_count,tokens:cfg.sample_count*(survey?.questions.length??5)*180,cost_usd:cfg.sample_count*0.004,note:t('estimateFallbackNote',{message:e.message})}); } finally{setBusy(false);} }
  return(<div><SyntheticBanner/><PageTitle title={t('newTask')} desc={t('wizardDesc')}/>
  <div className="flex flex-wrap gap-2 mb-4">{STEP_KEYS.map((k,i)=>(<button key={k} onClick={()=>i<step&&setStep(i)} className="btn" style={i===step?{background:'var(--color-primary)',color:'#fff'}:i<step?{background:'color-mix(in srgb, var(--color-success) 15%, transparent)'}:{background:'var(--color-surface)',border:'1px solid var(--color-border)'}}>{i+1}. {t(k)}</button>))}</div>
  <Progress value={(step+1)/6}/>
  {msg&&<Card className="my-4 text-sm whitespace-pre-wrap break-words">{msg}</Card>}
  <Card className="mt-4">
  {step===0&&(<div><h2 className="font-bold mb-3">{t('stepImport')}</h2>
    <Tabs active={tab} onChange={setTab} tabs={[{id:'existing',label:t('tabExisting')},{id:'url',label:t('tabUrlImport')},{id:'upload',label:t('tabUpload')},{id:'json',label:t('tabPasteJson')},{id:'text',label:t('tabPasteText')},{id:'demo',label:t('tabExample')}]}/>
    <div className="space-y-3"><div><Label>{t('surveyTitleOptional')}</Label><Input value={title} onChange={e=>setTitle(e.target.value)}/></div>
    {tab==='existing'&&<><p className="text-sm">{t('existingSurveyHint')}</p>
      {existing.isLoading?<Loading/>:existing.isError?<p className="text-sm" style={{color:'var(--color-error)'}}>{t('existingSurveyLoadFailed',{message:(existing.error as Error).message})} <Button variant="outline" onClick={()=>existing.refetch()}>{t('retry')}</Button></p>
      :(existing.data??[]).length===0?<p className="text-sm" style={{color:'var(--color-secondary)'}}>{t('existingSurveyEmpty')}</p>
      :<div className="space-y-2">{(existing.data??[]).map(sv=>(<div key={sv.id} className="flex flex-wrap items-center gap-3 border rounded-lg p-3" style={{borderColor:'var(--color-border)'}}>
        <FolderOpen size={18}/><div className="flex-1 min-w-[200px]"><div className="font-medium">{sv.title}</div>
        <div className="flex gap-2 flex-wrap mt-1"><Badge>{t('questionCount',{count:sv.question_count??sv.questions.length})}</Badge>{sv.source_type&&<Badge>{sv.source_type}</Badge>}<span className="text-xs" style={{color:'var(--color-secondary)'}}>{t('surveyCreatedAt',{date:fmtDate(sv.created_at)})}</span></div></div>
        <Button disabled={busy} onClick={()=>pickExisting(sv.id)}>{t('selectThisSurvey')}</Button></div>))}</div>}
    </>}
    {tab==='url'&&<><div><Label>{t('surveyLinkLabel')}</Label><Input value={url} onChange={e=>setUrl(e.target.value)} placeholder="https://..."/></div><Button disabled={!url||busy} onClick={()=>doParse('url')}><Link2 size={16}/>{busy?t('parsing'):t('parseLink')}</Button></>}
    {tab==='upload'&&<><Label>{t('uploadFileLabel')}</Label><Input type="file" accept=".html,.htm,.json,.xlsx,.xls,.csv,.txt" onChange={onFile}/><p className="text-xs" style={{color:'var(--color-secondary)'}}>{t('uploadHint')}</p>{content&&<Button disabled={busy} onClick={()=>doParse(content.trim().startsWith('{')?'json':'html')}><Upload size={16}/>{t('parseUploaded')}</Button>}</>}
    {tab==='json'&&<><Textarea rows={10} value={content} onChange={e=>setContent(e.target.value)} placeholder='{"title":"...","questions":[...]}'/><Button disabled={!content||busy} onClick={()=>doParse('json')}><FileJson size={16}/>{t('parseJson')}</Button></>}
    {tab==='text'&&<><Textarea rows={10} value={content} onChange={e=>setContent(e.target.value)} placeholder={t('pasteTextPlaceholder')}/><div className="flex gap-2"><Button disabled={!content||busy} onClick={()=>doParse('text')}><FileText size={16}/>{t('parseAsText')}</Button><Button variant="outline" disabled={!content||busy} onClick={()=>doParse('html')}>{t('parseAsHtml')}</Button></div></>}
    {tab==='demo'&&<><p className="text-sm">{t('exampleSurveyHint')}</p><Button onClick={()=>doParse('demo')}><Sparkles size={16}/>{t('useExampleSurvey')}</Button></>}
    </div></div>)}
  {step===1&&survey&&(<div><h2 className="font-bold">{survey.title}</h2><p className="text-sm" style={{color:'var(--color-secondary)'}}>{t('surveySummary',{description:survey.description??'',questions:survey.questions.length,dimensions:(survey.dimensions??[]).length})}</p>
    <div className="flex gap-2 flex-wrap my-3">{Object.entries(typeStats).map(([k,v])=><Badge key={k}>{QUESTION_TYPE_LABELS[k]?.[lang]||k} × {v}</Badge>)}</div>
    {anomalies.length>0&&<div className="flex gap-2 text-sm mb-3" style={{color:'var(--color-warning)'}}><AlertTriangle size={16}/>{t('anomaliesWarning',{count:anomalies.length})}</div>}
    <div className="space-y-3 max-h-[520px] overflow-auto">{survey.questions.map((q,i)=>(<div key={q.id} className="border rounded-lg p-3" style={{borderColor:'var(--color-border)'}}>
      <div className="flex flex-wrap gap-2 items-center"><span className="font-medium">{i+1}. </span><Input value={q.title} onChange={e=>{const s={...survey,questions:survey.questions.map(x=>x.id===q.id?{...x,title:e.target.value}:x)};setSurvey(s);}}/><Badge>{QUESTION_TYPE_LABELS[q.type]?.[lang]||q.type}</Badge>{q.required&&<Badge tone="var(--color-error)">{t('requiredBadge')}</Badge>}</div>
      {(q.options??[]).length>0&&<div className="mt-2 space-y-1">{q.options!.map(o=>(<div key={o.id} className="flex gap-2 items-center text-sm"><Input value={o.text} onChange={e=>setSurvey({...survey,questions:survey.questions.map(x=>x.id===q.id?{...x,options:x.options?.map(y=>y.id===o.id?{...y,text:e.target.value}:y)}:x)})}/><span style={{color:'var(--color-secondary)'}}>{t('optionValue',{value:String(o.value??'')})}</span></div>))}</div>}
      <div className="flex flex-wrap gap-4 mt-2 text-sm"><label className="flex gap-1"><input type="checkbox" checked={!!q.reverse_scored} onChange={e=>setSurvey({...survey,questions:survey.questions.map(x=>x.id===q.id?{...x,reverse_scored:e.target.checked}:x)})}/>{t('reverseScored')}</label>
      <label className="flex gap-1 items-center">{t('dimensionField')} <Input value={(q.dimension_ids??[]).join(',')} onChange={e=>setSurvey({...survey,questions:survey.questions.map(x=>x.id===q.id?{...x,dimension_ids:e.target.value.split(',').filter(Boolean)}:x)})}/></label></div>
    </div>))}</div>
    <div className="mt-3 text-sm">{t('dimensionsList')}{(survey.dimensions??[]).map(d=><Badge key={d.id}>{t('dimensionBadge',{name:d.name,count:d.question_ids.length})}</Badge>)}</div></div>)}
  {step===2&&(<div><h2 className="font-bold mb-3">{t('stepModel')}</h2>
    {models.isError&&<p className="text-sm mb-3" style={{color:'var(--color-error)'}}>{t('modelsLoadFailed',{message:(models.error as Error).message})}</p>}
    <div className="grid md:grid-cols-3 gap-3">
      {([[t('mainModel'),modelId,setModelId],[t('objectiveModel'),objectiveModel,setObjectiveModel],[t('subjectiveModel'),subjectiveModel,setSubjectiveModel]] as any[]).map(([label,val,set]:any)=>(<div key={label}><Label>{label}</Label><Select value={val} onChange={e=>set(e.target.value)}><option value="">{t('useDefaultModel')}</option>{(models.data??[]).map(m=><option key={m.id} value={m.id}>{m.name} ({m.provider}/{m.model})</option>)}</Select></div>))}
    </div>
    <div className="grid md:grid-cols-3 gap-3 mt-4">
      <div><Label>{t('temperature')}</Label><Input type="number" step="0.1" value={cfg.temperature} onChange={e=>setCfg({...cfg,temperature:Number(e.target.value)})}/></div>
      <div><Label>{t('concurrency')}</Label><Input type="number" value={cfg.concurrency} onChange={e=>setCfg({...cfg,concurrency:Number(e.target.value)})}/></div>
      <div className="flex items-end"><Button variant="outline" disabled={busy} onClick={async()=>{const id=modelId||models.data?.find(m=>m.is_default)?.id||models.data?.[0]?.id; if(!id){setMsg(t('noModelAvailable'));return;} setBusy(true); try{setMsg(t('connectionTestResult',{result:JSON.stringify(await api.testModel(id))}));}catch(e:any){setMsg(t('connectionTestFailed',{message:e.message}));} finally{setBusy(false);}}}>{t('testConnection')}</Button></div>
    </div><p className="text-xs mt-3" style={{color:'var(--color-secondary)'}}>{t('modelConfigHint')}</p></div>)}
  {step===3&&(<div><h2 className="font-bold mb-3">{t('stepSamples')}</h2><div className="grid md:grid-cols-3 gap-3">
    {([['sample_count','sampleCount'],['batch_size','batchSize'],['concurrency','concurrencyCount'],['seed','randomSeed'],['max_cost_usd','maxCostUsd'],['min_words','minWords'],['max_words','maxWords']] as [string,I18nKey][]).map(([k,labelKey])=>(<div key={k}><Label>{t(labelKey)}</Label><Input type="number" value={cfg[k]} onChange={e=>setCfg({...cfg,[k]:Number(e.target.value)})}/></div>))}
    <div><Label>{t('language')}</Label><Select value={cfg.language} onChange={e=>setCfg({...cfg,language:e.target.value})}><option value="zh-CN">{t('langNameZh')}</option><option value="en">English</option></Select></div></div>
    <div className="mt-3"><Label>{t('requirementLabel')}</Label><Textarea rows={3} value={cfg.requirement} onChange={e=>setCfg({...cfg,requirement:e.target.value})}/><Button variant="outline" className="mt-2" disabled={!cfg.requirement||busy} onClick={parseRequirement}>{t('parseRequirement')}</Button></div>
    <div className="mt-3"><Label>{t('perQuestionLabel')}</Label><Textarea rows={2} value={cfg.per_question} onChange={e=>setCfg({...cfg,per_question:e.target.value})} placeholder={t('perQuestionPlaceholder')}/></div>
    <details className="mt-3"><summary className="cursor-pointer text-sm font-medium">{t('advancedJsonConfig')}</summary><Textarea rows={6} value={JSON.stringify(cfg,null,2)} onChange={e=>{try{setCfg(JSON.parse(e.target.value));}catch{}}} /></details></div>)}
  {step===4&&(<div><h2 className="font-bold mb-3">{t('stepStats')}</h2><div className="grid md:grid-cols-3 gap-3">
    {([['reliability','statReliability'],['kmo','statKmo'],['bartlett','statBartlett'],['efa','statEfa'],['descriptive','statDescriptive'],['correlation','statCorrelation']] as [string,I18nKey][]).map(([k,labelKey])=>(<label key={k} className="flex gap-2 items-center border rounded-lg p-3" style={{borderColor:'var(--color-border)'}}><input type="checkbox" checked={stats[k]} onChange={e=>setStats({...stats,[k]:e.target.checked})}/>{t(labelKey)}</label>))}
    <div><Label>{t('missingStrategy')}</Label><Select value={stats.missing} onChange={e=>setStats({...stats,missing:e.target.value})}><option value="listwise">{t('missingListwise')}</option><option value="pairwise">{t('missingPairwise')}</option><option value="mean">{t('missingMean')}</option></Select></div>
    <div><Label>{t('exportFormat')}</Label><Select value={stats.export_format} onChange={e=>setStats({...stats,export_format:e.target.value})}><option value="xlsx">Excel (.xlsx)</option><option value="csv">CSV</option><option value="json">JSON</option><option value="pdf">{t('pdfReport')}</option></Select></div></div>
    <p className="text-sm mt-3" style={{color:'var(--color-secondary)'}}>{t('statsCarryover',{dimensions:(survey?.dimensions??[]).map(d=>d.name).join(lang==='en'?', ':'、')||t('notSet'),reverse:(survey?.questions.filter(q=>q.reverse_scored).map(q=>q.id).join(lang==='en'?', ':'、'))||t('none')})}</p></div>)}
  {step===5&&(<div><h2 className="font-bold mb-3">{t('stepRun')}</h2>
    <dl className="grid md:grid-cols-2 gap-2 text-sm">
      <div>{t('confirmSurvey',{title:survey?.title??'',count:survey?.questions.length??0})}</div><div>{t('confirmSampleSize',{count:cfg.sample_count})}</div>
      <div>{t('confirmModel',{name:(models.data??[]).find(m=>m.id===modelId)?.name||t('defaultModelName')})}</div><div>{t('confirmConcurrencyBatch',{concurrency:cfg.concurrency,batch:cfg.batch_size})}</div>
      <div>{t('confirmSeed',{seed:cfg.seed})}</div><div>{t('confirmCostCap',{amount:fmtMoney(cfg.max_cost_usd)})}</div></dl>
    <Button variant="outline" className="mt-4" disabled={busy} onClick={doEstimate}>{t('estimateButton')}</Button>
    {estimate&&<Card className="mt-3 text-sm">{t('estimateResult',{calls:fmtNum(estimate.calls??estimate.call_count),tokens:fmtNum(estimate.tokens??estimate.total_tokens),cost:fmtMoney(estimate.cost_usd??estimate.cost)})}{estimate.demo?t('estimateDemoSuffix'):''}{estimate.note?' · '+estimate.note:''}</Card>}
    <div className="flex flex-wrap gap-2 mt-4">
      <Button variant="outline" disabled={busy||!survey} onClick={()=>createAnd('draft')}><Save size={16}/>{t('saveDraft')}</Button>
      <Button variant="outline" disabled={busy||!survey} onClick={()=>createAnd('preview')}><Eye size={16}/>{t('previewSmallSample')}</Button>
      <Button disabled={busy||!survey} onClick={()=>createAnd('start')}><Play size={16}/>{t('startRun')}</Button></div>
    <p className="text-xs mt-3 flex gap-1" style={{color:'var(--color-secondary)'}}><CheckCircle2 size={14}/>{t('runDisclaimer')}</p></div>)}
  </Card>
  <div className="flex justify-between mt-4">
    <Button variant="outline" disabled={step===0} onClick={()=>setStep(step-1)}><ChevronLeft size={16}/>{t('prevStep')}</Button>
    <Button disabled={step>=5||(step===0&&!survey)||(step===1&&!survey)} onClick={()=>setStep(step+1)}>{t('nextStep')}<ChevronRight size={16}/></Button>
  </div></div>);
}
