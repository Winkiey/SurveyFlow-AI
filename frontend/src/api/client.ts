import { asList, unwrap } from '../utils/format';
import { useAppStore } from '../stores/appStore';
import { tr } from '../utils/i18n';
import { demoAnalysisFor, demoLogsFor, demoModelsFor, demoReportFor, demoSamplesFor, demoSurveyFor, demoTasksFor } from '../utils/mock';
import type { AnyRecord, Dataset, ModelConfig, Survey, Task } from '../types';

const BASE = (import.meta as any).env?.VITE_API_BASE || '/api/v1';
export class ApiError extends Error { status?: number; constructor(msg:string,status?:number){super(msg);this.status=status;} }
const demo = () => useAppStore.getState().demoMode;
const lang = () => useAppStore.getState().lang;

async function request<T>(path:string, init?:RequestInit):Promise<T>{
  let res: Response;
  try { res = await fetch(BASE+path, { headers:{'Content-Type':'application/json', ...(init?.headers||{})}, ...init }); }
  catch(e){ throw new ApiError(tr('apiUnreachable',{base:BASE})); }
  const text = await res.text(); let json:any=null; try{ json=text?JSON.parse(text):null; }catch{ json=text; }
  if(!res.ok){ const msg=json?.error?.message||json?.error||json?.detail||tr('apiRequestFailed',{status:res.status}); throw new ApiError(typeof msg==='string'?msg:JSON.stringify(msg), res.status); }
  return unwrap<T>(json);
}
const post=(path:string,body?:unknown)=>request<any>(path,{method:'POST',body:body===undefined?undefined:JSON.stringify(body)});
const patch=(path:string,body:unknown)=>request<any>(path,{method:'PATCH',body:JSON.stringify(body)});

function normalizeSurvey(s:any):Survey{ return { id:String(s?.id??''), title:s?.title??tr('untitledSurvey'), description:s?.description??'', version:s?.version, source_type:s?.source_type??s?.source, question_count:s?.question_count??s?.questions?.length, created_at:s?.created_at, updated_at:s?.updated_at, dimensions:s?.dimensions??[], questions:(s?.questions??[]).map((q:any,i:number)=>({ id:String(q.id??`q${i+1}`), type:q.type??'text_short', title:q.title??q.text??tr('questionFallback',{index:i+1}), required:!!q.required, options:(q.options??[]).map((o:any,j:number)=> typeof o==='string'?{id:`o${j+1}`,text:o,value:j+1}:{id:String(o.id??`o${j+1}`),text:o.text??o.label??String(o.value??''),value:o.value}), scale_min:q.scale_min, scale_max:q.scale_max, dimension_ids:q.dimension_ids??[], reverse_scored:!!q.reverse_scored, parse_status:q.parse_status })) }; }
function normalizeTask(t:any):Task{ const total=t?.sample_count??t?.total_count??t?.total??t?.config?.sample_count??0; const done=t?.completed_count??t?.done_count??t?.completed??0; const usage=t?.usage??undefined; return { id:String(t?.id??''), name:t?.name??t?.title??tr('untitledTask'), status:String(t?.status??'DRAFT').toUpperCase(), sample_count:total, completed_count:done, failed_count:t?.failed_count??t?.failed??0, progress: t?.progress!=null?t.progress:(t?.percent!=null?t.percent/100:(total?done/total:0)), cost_usd:t?.cost_usd??t?.cost??usage?.cost_usd??null, total_tokens:t?.total_tokens??t?.tokens??usage?.total_tokens??null, prompt_tokens:t?.prompt_tokens??usage?.prompt_tokens??null, completion_tokens:t?.completion_tokens??usage?.completion_tokens??null, provider:t?.provider??usage?.provider??null, model:t?.model??usage?.model??null, usage, created_at:t?.created_at, config:t?.config??{}, survey_id:t?.survey_id, model_id:t?.model_id, call_count:t?.call_count??usage?.requests??null, eta_seconds:t?.eta_seconds }; }
function normalizeModel(m:any):ModelConfig{ return { id:String(m?.id??''), name:m?.name??m?.model??tr('untitledModel'), provider:m?.provider??'custom', base_url:m?.base_url??'', model:m?.model??'', api_key_masked:m?.api_key_masked??m?.masked_key??(m?.has_api_key?tr('configuredMasked'):undefined), is_default:!!m?.is_default, temperature:m?.temperature, max_tokens:m?.max_tokens, capabilities:m?.capabilities??[], status:m?.status }; }

export const api = {
  base: BASE,
  health: async()=> demo()?{status:'demo'}:request<any>('/health'),
  version: async()=> demo()?{version:'demo'}:request<any>('/version'),
  getSettings: async()=> demo()?{concurrency:4,timeout_seconds:60,max_retries:2}:request<any>('/settings'),
  patchSettings: async(body:AnyRecord)=> demo()?{...body,demo:true}:patch('/settings',body),
  listModels: async():Promise<ModelConfig[]>=> demo()?demoModelsFor(lang()):asList<any>(await request('/models')).map(normalizeModel),
  createModel: async(body:AnyRecord)=> demo()?{...body,id:'demo-model-'+Date.now(),api_key_masked:tr('demoMasked')}:normalizeModel(await post('/models',body)),
  updateModel: async(id:string,body:AnyRecord)=> demo()?{...body,id}:normalizeModel(await patch(`/models/${id}`,body)),
  deleteModel: async(id:string)=> demo()?{ok:true}:request(`/models/${id}`,{method:'DELETE'}),
  testModel: async(id:string,body?:AnyRecord)=> demo()?{ok:true,message:tr('demoTestModelMessage')}:post(`/models/${id}/test`,body??{}),
  listSurveys: async():Promise<Survey[]>=> demo()?[demoSurveyFor(lang())]:asList<any>(await request('/surveys')).map(normalizeSurvey),
  getSurvey: async(id:string)=> demo()?demoSurveyFor(lang()):normalizeSurvey(await request(`/surveys/${id}`)),
  createSurvey: async(body:AnyRecord)=> demo()?normalizeSurvey({...body,id:'demo-'+Date.now()}):normalizeSurvey(await post('/surveys',body)),
  updateSurvey: async(id:string,body:AnyRecord)=> demo()?normalizeSurvey({...body,id}):normalizeSurvey(await patch(`/surveys/${id}`,body)),
  importSurvey: async(body:AnyRecord)=>{ if(demo())return demoSurveyFor(lang()); const r=await post('/surveys/import',body); return normalizeSurvey(r?.survey??r); },
  parseSurvey: async(body:{source_type:string;content?:string;url?:string;title?:string})=>{ if(demo())return demoSurveyFor(lang()); const r=await post('/surveys/parse',{...body,format:body.source_type,explicit_fetch:body.source_type==='url'?true:undefined}); return normalizeSurvey(r?.survey??r); },
  parseRules: async(body:{text:string;survey_id?:string})=> demo()?{parsed:{sample_count:100,language:'zh-CN',note:tr('demoParseNote')},demo:true}:post('/rules/parse',body),
  validateRules: async(body:AnyRecord)=> demo()?{valid:true,warnings:[tr('demoValidateWarning')]}:post('/rules/validate',body),
  listTasks: async():Promise<Task[]>=> demo()?demoTasksFor(lang()):asList<any>(await request('/tasks')).map(normalizeTask),
  getTask: async(id:string)=> demo()?(demoTasksFor(lang()).find(t=>t.id===id)??demoTasksFor(lang())[0]):normalizeTask(await request(`/tasks/${id}`)),
  createTask: async(body:AnyRecord)=> demo()?normalizeTask({...body,id:'demo-task-'+Date.now(),status:'DRAFT'}):normalizeTask(await post('/tasks',body)),
  taskAction: async(id:string,action:string,body?:AnyRecord)=> demo()?{ok:true,demo:true,message:tr('demoActionNotExecuted',{action})}:post(`/tasks/${id}/${action}`,body??{}),
  taskSamples: async(id:string,page=1,pageSize=20)=>{ if(demo()){ const all=demoSamplesFor(lang()); return {items:all.slice((page-1)*pageSize,page*pageSize),total:all.length}; } return request<any>(`/tasks/${id}/samples?page=${page}&page_size=${pageSize}`); },
  taskLogs: async(id:string)=> demo()?demoLogsFor(lang()):request<any>(`/tasks/${id}/logs`),
  listDatasets: async():Promise<Dataset[]>=> demo()?[{id:'demo-dataset-1',name:tr('demoDatasetName'),row_count:demoSamplesFor(lang()).length,column_count:5,columns:['q1','q2','q3','q4','q5'],source:'synthetic_demo'}]:asList<any>(await request('/datasets')),
  datasetPreview: async(id:string)=> demo()?{columns:['q1','q2','q3','q4','q5'],rows:demoSamplesFor(lang()).map(s=>s.answers)}:request<any>(`/datasets/${id}/preview`),
  importDataset: async(file:File)=>{ if(demo())return {id:'demo-dataset-'+Date.now(),name:file.name,demo:true}; const fd=new FormData(); fd.append('file',file); const res=await fetch(BASE+'/datasets/import',{method:'POST',body:fd}); if(!res.ok)throw new ApiError(tr('apiUploadFailed',{status:res.status}),res.status); return unwrap(await res.json().catch(()=>({}))); },
  analysis: async(kind:string,body:AnyRecord)=> demo()?{...(demoAnalysisFor(lang()) as any)[kind],demo:true}:post(`/analysis/${kind}`,body),
  getReport: async(id:string)=> demo()?{id,demo:true,...demoAnalysisFor(lang())}:request<any>(`/reports/${id}`),
  // 一站式报告聚合：任务+用量+问卷+全量统计+结论+问卷星限制（后端现算）
  getTaskReport: async(taskId:string,body?:AnyRecord)=> demo()?demoReportFor(lang()):post(`/tasks/${taskId}/report`,body??{}),
  createExport: async(body:AnyRecord)=>{ if(demo())return {id:'demo-export',demo:true,message:tr('demoNoRealFile')}; const r=await post('/exports',body); return {...r,id:r?.id??r?.exports?.[0]?.id}; },
  deleteTask: async(id:string)=> demo()?{ok:true}:request(`/tasks/${id}`,{method:'DELETE'}),
  exportDownloadUrl: (id:string)=> `${BASE}/exports/${id}/download`,
  eventsUrl: (id:string)=> `${BASE}/tasks/${id}/events`,
};
export { normalizeSurvey, normalizeTask, normalizeModel };
