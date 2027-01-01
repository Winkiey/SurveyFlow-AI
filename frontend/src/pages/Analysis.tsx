import { useEffect, useState } from 'react'; import { useQuery } from '@tanstack/react-query';
import { Upload, Play, Download } from 'lucide-react';
import { api } from '../api/client'; import { Button, Card, PageTitle, SyntheticBanner, Input, Label, Select, Tabs, Empty } from '../components/ui';
import Chart from '../components/Chart'; import { useAppStore } from '../stores/appStore';
import { useT, useLang, translate, type I18nKey } from '../utils/i18n';
const KIND_LABEL: Record<string,I18nKey> = { descriptive:'kindDescriptive', reliability:'kindReliability', correlation:'kindCorrelation', factor:'kindFactor' };
export default function Analysis(){
  const demo=useAppStore(s=>s.demoMode); const t=useT(); const lang=useLang();
  const datasets=useQuery({queryKey:['datasets',demo,lang],queryFn:api.listDatasets,retry:false});
  const [datasetId,setDatasetId]=useState(''); const [tab,setTab]=useState('reliability');
  const [reverse,setReverse]=useState('q2'); const [dimensions,setDimensions]=useState(()=>translate(useAppStore.getState().lang,'dimensionsDefault'));
  const [result,setResult]=useState<any>(null); const [msg,setMsg]=useState(''); const [busy,setBusy]=useState(false); const [preview,setPreview]=useState<any>(null);
  // Keep the untouched default dimension spec in the current UI language.
  useEffect(()=>{ setDimensions(prev=> (prev===translate('zh','dimensionsDefault')||prev===translate('en','dimensionsDefault')) ? translate(lang,'dimensionsDefault') : prev); },[lang]);
  const id=datasetId||datasets.data?.[0]?.id||'';
  async function upload(e:React.ChangeEvent<HTMLInputElement>){const f=e.target.files?.[0];if(!f)return;setBusy(true);try{const r:any=await api.importDataset(f);setMsg(t('uploadSuccess',{result:JSON.stringify(r)}));datasets.refetch();if(r?.id)setDatasetId(r.id);}catch(err:any){setMsg(t('uploadFailed',{message:err.message}));}finally{setBusy(false);}}
  async function run(kind:string){setBusy(true);setTab(kind);try{const r=await api.analysis(kind,{dataset_id:id||undefined,reverse_items:reverse.split(',').map(s=>s.trim()).filter(Boolean),dimensions});setResult((p:any)=>({...p,[kind]:r}));setMsg(t('analysisDone',{kind:t(KIND_LABEL[kind]),demoSuffix:r?.demo?t('analysisDemoSuffix'):''}));}catch(e:any){setMsg(t('analysisFailed',{message:e.message}));}finally{setBusy(false);}}
  async function runAll(){for(const k of ['descriptive','reliability','correlation','factor'])await run(k);}
  async function doPreview(){try{setPreview(await api.datasetPreview(id));}catch(e:any){setMsg(t('previewFailed',{message:e.message}));}}
  async function downloadReport(){try{const r:any=await api.createExport({dataset_id:id,format:'pdf',type:'report'});if(r?.id&&!r.demo)window.open(api.exportDownloadUrl(r.id),'_blank');setMsg(t('reportResult',{result:JSON.stringify(r)}));}catch(e:any){setMsg(t('reportDownloadFailed',{message:e.message}));}}
  const rel=result?.reliability, desc=result?.descriptive, corr=result?.correlation, fac=result?.factor;
  return(<div><SyntheticBanner/><PageTitle title={t('analysisTitle')} desc={t('analysisDesc')} actions={<Button variant="outline" onClick={downloadReport}><Download size={16}/>{t('downloadReport')}</Button>}/>
  {msg&&<Card className="mb-4 text-sm break-words">{msg}</Card>}
  <div className="grid lg:grid-cols-3 gap-4 mb-4">
    <Card><h3 className="font-bold mb-3">{t('dataSource')}</h3>
      <Label>{t('uploadExcelCsv')}</Label><Input type="file" accept=".xlsx,.xls,.csv" onChange={upload}/>
      <div className="mt-3"><Label>{t('existingDataset')}</Label><Select value={id} onChange={e=>setDatasetId(e.target.value)}>{(datasets.data??[]).map(d=><option key={d.id} value={d.id}>{t('datasetRows',{name:d.name,rows:d.row_count??'?'})}</option>)}</Select></div>
      {datasets.isError&&<p className="text-sm mt-2" style={{color:'var(--color-error)'}}>{t('datasetsLoadFailed',{message:(datasets.error as Error).message})}</p>}
      <Button variant="outline" className="mt-3" disabled={!id} onClick={doPreview}>{t('previewData')}</Button>
      {preview&&<pre className="text-xs overflow-auto max-h-48 mt-2 whitespace-pre-wrap">{JSON.stringify(preview,null,2).slice(0,3000)}</pre>}</Card>
    <Card><h3 className="font-bold mb-3">{t('dimensionConfig')}</h3>
      <Label>{t('dimensionsLabel')}</Label><Input value={dimensions} onChange={e=>setDimensions(e.target.value)}/>
      <div className="mt-3"><Label>{t('reverseItemsLabel')}</Label><Input value={reverse} onChange={e=>setReverse(e.target.value)}/></div>
      <div className="mt-3"><Label>{t('missingStrategy')}</Label><Select><option value="listwise">{t('missingListwise')}</option><option value="pairwise">{t('missingPairwise')}</option><option value="mean">{t('missingMean')}</option></Select></div></Card>
    <Card><h3 className="font-bold mb-3">{t('runAnalysis')}</h3><div className="flex flex-wrap gap-2">
      <Button disabled={busy} onClick={runAll}><Play size={16}/>{t('runAll')}</Button>
      {(['descriptive','reliability','correlation','factor'] as const).map(k=>(<Button key={k} variant="outline" disabled={busy} onClick={()=>run(k)}>{t(KIND_LABEL[k])}</Button>))}
      </div><p className="text-xs mt-3" style={{color:'var(--color-secondary)'}}>{t('analysisIntegrityNote')}</p></Card>
  </div>
  <Tabs active={tab} onChange={setTab} tabs={[{id:'reliability',label:t('tabReliability')},{id:'descriptive',label:t('tabDescriptive')},{id:'correlation',label:t('tabCorrelation')},{id:'factor',label:t('tabFactor')}]}/>
  {!result?<Card><Empty text={t('analysisNotRun')}/></Card>:(
  <div className="grid lg:grid-cols-2 gap-4">
    {tab==='reliability'&&rel&&<Card><Chart title={t('chartReliability',{alpha:rel.overall_alpha??'—'})} option={{tooltip:{},xAxis:{type:'category',data:(rel.dimensions??[]).map((d:any)=>d.name)},yAxis:{type:'value',max:1},series:[{type:'bar',data:(rel.dimensions??[]).map((d:any)=>d.alpha),itemStyle:{color:'#2563EB'}}]}}/></Card>}
    {tab==='descriptive'&&desc&&<><Card><Chart title={t('chartItemMeans')} option={{tooltip:{},xAxis:{type:'category',data:(desc.items??[]).map((d:any)=>d.name)},yAxis:{type:'value'},series:[{type:'bar',data:(desc.items??[]).map((d:any)=>d.mean),itemStyle:{color:'#16A34A'}}]}}/></Card>
      <Card><Chart title={t('chartOptionDistribution')} option={{tooltip:{},xAxis:{type:'category',data:(desc.distribution??[]).map((d:any)=>d.name)},yAxis:{type:'value'},series:[{type:'bar',data:(desc.distribution??[]).map((d:any)=>d.value),itemStyle:{color:'#D97706'}}]}}/></Card></>}
    {tab==='correlation'&&corr&&<Card className="lg:col-span-2"><Chart title={t('chartCorrelationHeatmap')} height={360} option={{tooltip:{position:'top'},xAxis:{type:'category',data:corr.labels??[]},yAxis:{type:'category',data:corr.labels??[]},visualMap:{min:-1,max:1,calculable:true,orient:'horizontal',left:'center'},series:[{type:'heatmap',data:(corr.matrix??[]).flatMap((row:number[],i:number)=>row.map((v,j)=>[j,i,v])),label:{show:true}}]}}/></Card>}
    {tab==='factor'&&fac&&<><Card><div className="text-sm space-y-1"><div>KMO: <strong>{fac.kmo??'—'}</strong></div><div>Bartlett χ²: {fac.bartlett_chi2??'—'}, p={fac.bartlett_p??'—'}</div></div>
      <Chart title={t('chartScree')} option={{tooltip:{},xAxis:{type:'category',data:(fac.eigenvalues??[]).map((_:any,i:number)=>t('factorLabel',{index:i+1}))},yAxis:{type:'value'},series:[{type:'line',data:fac.eigenvalues??[],itemStyle:{color:'#2563EB'}}]}}/></Card>
      <Card><Chart title="CITC" option={{tooltip:{},xAxis:{type:'category',data:(fac.citc??[]).map((d:any)=>d.name)},yAxis:{type:'value',max:1},series:[{type:'bar',data:(fac.citc??[]).map((d:any)=>d.value),itemStyle:{color:'#7C3AED'}}]}}/></Card></>}
    <Card className="lg:col-span-2"><h3 className="font-bold mb-2">{t('rawResultJson')}</h3><pre className="text-xs overflow-auto max-h-72 whitespace-pre-wrap">{JSON.stringify(result[tab]??result,null,2)}</pre></Card>
  </div>)}
  </div>);
}
