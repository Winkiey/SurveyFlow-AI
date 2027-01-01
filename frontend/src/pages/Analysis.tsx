import { useState } from 'react'; import { useQuery } from '@tanstack/react-query';
import { Play, Download } from 'lucide-react';
import { api } from '../api/client'; import { Button, Card, PageTitle, SyntheticBanner, Input, Label, Select, Tabs, Empty } from '../components/ui';
import Chart from '../components/Chart'; import { useAppStore } from '../stores/appStore';
import { useT, useLang, statusLabel, type I18nKey } from '../utils/i18n';
const KIND_LABEL: Record<string,I18nKey> = { descriptive:'kindDescriptive', reliability:'kindReliability', correlation:'kindCorrelation', factor:'kindFactor' };
const fmt=(v:any,d=3)=> v==null||Number.isNaN(Number(v))?'—':Number(v).toFixed(d);
function Metric({label,value,sub}:{label:string;value:string;sub?:string}){
  return(<div className="rounded-lg p-3" style={{background:'var(--color-surface)',border:'1px solid var(--color-border)'}}>
    <div className="text-xs" style={{color:'var(--color-secondary)'}}>{label}</div>
    <div className="text-2xl font-bold mt-1">{value}</div>
    {sub&&<div className="text-xs mt-1" style={{color:'var(--color-secondary)'}}>{sub}</div>}</div>);
}
export default function Analysis(){
  const demo=useAppStore(s=>s.demoMode); const t=useT(); const lang=useLang();
  const datasets=useQuery({queryKey:['datasets',demo,lang],queryFn:api.listDatasets,retry:false});
  const tasks=useQuery({queryKey:['tasks',demo,lang],queryFn:api.listTasks,retry:false});
  const completedTasks=(tasks.data??[]).filter(x=>x.status==='COMPLETED'||x.completed_count>0);
  const [source,setSource]=useState<'task'|'dataset'>('task');
  const [datasetId,setDatasetId]=useState(''); const [taskId,setTaskId]=useState('');
  const [tab,setTab]=useState('reliability');
  // 维度与反向题默认留空：留空自动识别数值量表题算总信度，不再写死示例值。
  const [reverse,setReverse]=useState(''); const [dimensions,setDimensions]=useState('');
  const [missing,setMissing]=useState('listwise');
  const [result,setResult]=useState<any>(null); const [msg,setMsg]=useState(''); const [busy,setBusy]=useState(false); const [preview,setPreview]=useState<any>(null);
  const dsId=datasetId||datasets.data?.[0]?.id||'';
  const tkId=taskId||completedTasks[0]?.id||'';
  const useTask=source==='task'&&!!tkId;
  async function upload(e:React.ChangeEvent<HTMLInputElement>){const f=e.target.files?.[0];if(!f)return;setBusy(true);try{const r:any=await api.importDataset(f);setMsg(t('uploadSuccess',{result:JSON.stringify(r)}));datasets.refetch();if(r?.id){setDatasetId(r.id);setSource('dataset');}}catch(err:any){setMsg(t('uploadFailed',{message:err.message}));}finally{setBusy(false);}}
  async function run(kind:string){setBusy(true);setTab(kind);try{
    const body:any={reverse_items:reverse.split(',').map(s=>s.trim()).filter(Boolean),dimensions:dimensions.trim(),missing_strategy:missing};
    if(useTask)body.task_id=tkId; else if(dsId)body.dataset_id=dsId;
    const r=await api.analysis(kind,body);
    setResult((p:any)=>({...p,[kind]:r}));setMsg(t('analysisDone',{kind:t(KIND_LABEL[kind]),demoSuffix:r?.demo?t('analysisDemoSuffix'):''}));
  }catch(e:any){setMsg(t('analysisFailed',{message:e.message}));}finally{setBusy(false);}}
  async function runAll(){for(const k of ['descriptive','reliability','correlation','factor'])await run(k);}
  async function doPreview(){try{setPreview(await api.datasetPreview(dsId));}catch(e:any){setMsg(t('previewFailed',{message:e.message}));}}
  async function downloadReport(){try{const r:any=await api.createExport(useTask?{task_id:tkId,format:'pdf',type:'report'}:{dataset_id:dsId,format:'pdf',type:'report'});if(r?.id&&!r.demo)window.open(api.exportDownloadUrl(r.id),'_blank');setMsg(t('reportResult',{result:JSON.stringify(r)}));}catch(e:any){setMsg(t('reportDownloadFailed',{message:e.message}));}}
  const rel=result?.reliability;
  const desc=result?.descriptive?.descriptive??result?.descriptive;
  const corr=result?.correlation?.correlation??result?.correlation;
  const fac=result?.factor;
  const kmo=fac?.kmo, bart=fac?.bartlett, efa=fac?.efa;
  const descRows=desc&&typeof desc==='object'?Object.entries(desc).filter(([,v]:any)=>v&&typeof v==='object'&&('mean' in v||'frequencies' in v)):[];
  const notApplicable=(r:any)=>r&&r.applicable===false?(
    <Card className="lg:col-span-2"><h3 className="font-bold mb-2" style={{color:'var(--color-error)'}}>{t('notApplicable')}</h3>
    <p className="text-sm">{r.error}</p><p className="text-sm mt-2" style={{color:'var(--color-secondary)'}}>{t('howToFix')}</p></Card>):null;
  return(<div><SyntheticBanner/><PageTitle title={t('analysisTitle')} desc={t('analysisDesc')} actions={<Button variant="outline" onClick={downloadReport}><Download size={16}/>{t('downloadReport')}</Button>}/>
  {msg&&<Card className="mb-4 text-sm break-words">{msg}</Card>}
  <div className="grid lg:grid-cols-3 gap-4 mb-4">
    <Card><h3 className="font-bold mb-3">{t('dataSource')}</h3>
      <div className="flex gap-2 mb-3">
        <Button variant={source==='task'?'primary':'outline'} onClick={()=>setSource('task')}>{t('sourceTask')}</Button>
        <Button variant={source==='dataset'?'primary':'outline'} onClick={()=>setSource('dataset')}>{t('sourceDataset')}</Button>
      </div>
      {source==='task'?<><Label>{t('selectTaskSource')}</Label>
        <Select value={tkId} onChange={e=>setTaskId(e.target.value)}>{completedTasks.map(x=><option key={x.id} value={x.id}>{t('taskSourceRows',{name:x.name,done:x.completed_count})} · {statusLabel(lang,x.status)}</option>)}</Select>
        {completedTasks.length===0&&<p className="text-sm mt-2" style={{color:'var(--color-secondary)'}}>{t('noCompletedTask')}</p>}
        {tasks.isError&&<p className="text-sm mt-2" style={{color:'var(--color-error)'}}>{t('tasksLoadFailed',{message:(tasks.error as Error).message})}</p>}</>
      :<><Label>{t('uploadExcelCsv')}</Label><Input type="file" accept=".xlsx,.xls,.csv" onChange={upload}/>
        <div className="mt-3"><Label>{t('existingDataset')}</Label><Select value={dsId} onChange={e=>setDatasetId(e.target.value)}>{(datasets.data??[]).map(d=><option key={d.id} value={d.id}>{t('datasetRows',{name:d.name,rows:d.row_count??'?'})}</option>)}</Select></div>
        {datasets.isError&&<p className="text-sm mt-2" style={{color:'var(--color-error)'}}>{t('datasetsLoadFailed',{message:(datasets.error as Error).message})}</p>}
        <Button variant="outline" className="mt-3" disabled={!dsId} onClick={doPreview}>{t('previewData')}</Button>
        {preview&&<pre className="text-xs overflow-auto max-h-48 mt-2 whitespace-pre-wrap">{JSON.stringify(preview,null,2).slice(0,3000)}</pre>}</>}
    </Card>
    <Card><h3 className="font-bold mb-3">{t('dimensionConfig')}</h3>
      <Label>{t('dimensionsLabel')}</Label><Input value={dimensions} placeholder={t('dimensionsPlaceholder')} onChange={e=>setDimensions(e.target.value)}/>
      <div className="mt-3"><Label>{t('reverseItemsLabel')}</Label><Input value={reverse} placeholder={t('reverseItemsPlaceholder')} onChange={e=>setReverse(e.target.value)}/></div>
      <div className="mt-3"><Label>{t('missingStrategy')}</Label><Select value={missing} onChange={e=>setMissing(e.target.value)}><option value="listwise">{t('missingListwise')}</option><option value="pairwise">{t('missingPairwise')}</option></Select></div></Card>
    <Card><h3 className="font-bold mb-3">{t('runAnalysis')}</h3><div className="flex flex-wrap gap-2">
      <Button disabled={busy||(!useTask&&!dsId)} onClick={runAll}><Play size={16}/>{t('runAll')}</Button>
      {(['descriptive','reliability','correlation','factor'] as const).map(k=>(<Button key={k} variant="outline" disabled={busy||(!useTask&&!dsId)} onClick={()=>run(k)}>{t(KIND_LABEL[k])}</Button>))}
      </div><p className="text-xs mt-3" style={{color:'var(--color-secondary)'}}>{t('analysisIntegrityNote')}</p></Card>
  </div>
  <Tabs active={tab} onChange={setTab} tabs={[{id:'reliability',label:t('tabReliability')},{id:'descriptive',label:t('tabDescriptive')},{id:'correlation',label:t('tabCorrelation')},{id:'factor',label:t('tabFactor')}]}/>
  {!result?<Card><Empty text={t('analysisNotRun')}/></Card>:(
  <div className="grid lg:grid-cols-2 gap-4">
    {tab==='reliability'&&rel&&(notApplicable(rel)||<>
      <Card className="lg:col-span-2"><div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <Metric label={t('metricAlpha')} value={fmt(rel.alpha)}/>
        <Metric label={t('metricStdAlpha')} value={fmt(rel.standardized_alpha)}/>
        <Metric label={t('metricOmega')} value={fmt(rel.mcdonalds_omega)}/>
        <Metric label={t('metricNK')} value={`${rel.n??'—'} / ${rel.k??'—'}`}/>
      </div>
      <p className="text-sm mt-3"><strong>{t('metricItemsUsed')}：</strong>{(rel.question_ids??[]).join(', ')||'—'}</p>
      {rel.interpretation&&<p className="text-sm mt-1"><strong>{t('interpretation')}：</strong>{rel.interpretation}</p>}
      {(rel.warnings??[]).map((w:string,i:number)=><p key={i} className="text-sm mt-1" style={{color:'var(--color-warning)'}}>{w}</p>)}
      </Card>
      {rel.per_dimension&&Object.keys(rel.per_dimension).length>0&&<Card><h3 className="font-bold mb-2">{t('perDimension')}</h3>
        <div className="overflow-auto"><table className="tbl"><thead><tr><th>{t('colDimension')}</th><th>α</th><th>k</th><th>n</th></tr></thead>
        <tbody>{Object.entries(rel.per_dimension).map(([name,d]:any)=>(<tr key={name}><td>{name}</td><td>{d.applicable===false?d.error:fmt(d.alpha)}</td><td>{d.k??'—'}</td><td>{d.n??'—'}</td></tr>))}</tbody></table></div></Card>}
      {rel.citc&&Object.keys(rel.citc).length>0&&<Card><h3 className="font-bold mb-2">{t('citcTable')}</h3>
        <div className="overflow-auto"><table className="tbl"><thead><tr><th>{t('colItem')}</th><th>CITC</th><th>{t('colAlphaIfDeleted')}</th></tr></thead>
        <tbody>{Object.entries(rel.citc).map(([q,v]:any)=>(<tr key={q}><td>{q}</td><td style={v!=null&&v<0.3?{color:'var(--color-error)'}:undefined}>{fmt(v)}</td><td>{fmt(rel.alpha_if_deleted?.[q])}</td></tr>))}</tbody></table></div></Card>}
    </>)}
    {tab==='descriptive'&&desc&&<>
      <Card className="lg:col-span-2"><h3 className="font-bold mb-2">{t('descriptiveTable')}</h3>
        <div className="overflow-auto max-h-96"><table className="tbl"><thead><tr><th>{t('colItem')}</th><th>{t('colValid')}</th><th>{t('colMean')}</th><th>{t('colStd')}</th><th>{t('colMinMax')}</th><th>{t('colMode')}</th></tr></thead>
        <tbody>{descRows.map(([q,d]:any)=>(<tr key={q}><td>{q}</td><td>{d.valid??'—'}</td><td>{fmt(d.mean,2)}</td><td>{fmt(d.std,2)}</td><td>{d.min==null?'—':`${fmt(d.min,1)}–${fmt(d.max,1)}`}</td><td>{d.mode??'—'}</td></tr>))}</tbody></table></div></Card>
      <Card className="lg:col-span-2"><Chart title={t('chartItemMeans')} option={{tooltip:{},xAxis:{type:'category',data:descRows.filter(([,d]:any)=>d.mean!=null).map(([q]:any)=>q)},yAxis:{type:'value'},series:[{type:'bar',data:descRows.filter(([,d]:any)=>d.mean!=null).map(([,d]:any)=>d.mean),itemStyle:{color:'#16A34A'}}]}}/></Card>
    </>}
    {tab==='correlation'&&corr&&(notApplicable(corr)||<Card className="lg:col-span-2">
      <p className="text-sm mb-2">{t('correlationItems',{items:(corr.question_ids??[]).join(', ')})}</p>
      <Chart title={t('chartCorrelationHeatmap')} height={360} option={{tooltip:{position:'top'},xAxis:{type:'category',data:corr.question_ids??[]},yAxis:{type:'category',data:corr.question_ids??[]},visualMap:{min:-1,max:1,calculable:true,orient:'horizontal',left:'center'},series:[{type:'heatmap',data:(corr.matrix??[]).flatMap((row:number[],i:number)=>row.map((v,j)=>[j,i,v==null?null:Number(v.toFixed(2))])),label:{show:true}}]}}/></Card>)}
    {tab==='factor'&&fac&&<>
      <Card className="lg:col-span-2"><div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <Metric label={t('metricKmo')} value={fmt(kmo?.overall)} sub={kmo?.interpretation}/>
        <Metric label={t('metricBartlett')} value={bart?.chi2==null?'—':`χ²=${fmt(bart.chi2,1)}`} sub={bart?`df=${bart.df??'—'}, p=${bart.p_value==null?'—':bart.p_value<0.001?'<0.001':fmt(bart.p_value)} ${bart.interpretation??''}`:undefined}/>
        <Metric label={t('metricItemsUsed')} value={String((kmo?.question_ids??efa?.question_ids??[]).length)} sub={(kmo?.question_ids??efa?.question_ids??[]).join(', ')}/>
        <Metric label={t('metricNK')} value={`${kmo?.n??efa?.n??'—'} / ${(efa?.question_ids??[]).length||'—'}`}/>
      </div>
      {[kmo,bart,efa].filter((r:any)=>r?.applicable===false).map((r:any,i:number)=><p key={i} className="text-sm mt-2" style={{color:'var(--color-error)'}}>{r.error}</p>)}
      </Card>
      {efa?.eigenvalues?.length>0&&<Card><Chart title={t('chartScree')} option={{tooltip:{},xAxis:{type:'category',data:efa.eigenvalues.map((_:any,i:number)=>t('factorLabel',{index:i+1}))},yAxis:{type:'value'},series:[{type:'line',data:efa.eigenvalues,itemStyle:{color:'#2563EB'}}]}}/></Card>}
      {efa?.loadings&&Object.keys(efa.loadings).length>0&&<Card><h3 className="font-bold mb-2">{t('loadingsTable')}</h3>
        <div className="overflow-auto"><table className="tbl"><thead><tr><th>{t('colItem')}</th>{(efa.factor_names??[]).map((f:string)=><th key={f}>{f}</th>)}</tr></thead>
        <tbody>{Object.entries(efa.loadings).map(([q,vals]:any)=>(<tr key={q}><td>{q}</td>{(vals as number[]).map((v,i)=><td key={i}>{fmt(v,2)}</td>)}</tr>))}</tbody></table></div></Card>}
    </>}
    <Card className="lg:col-span-2"><h3 className="font-bold mb-2">{t('rawResultJson')}</h3><pre className="text-xs overflow-auto max-h-72 whitespace-pre-wrap">{JSON.stringify(result[tab]??result,null,2)}</pre></Card>
  </div>)}
  </div>);
}
