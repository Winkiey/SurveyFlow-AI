import { useEffect, useState, lazy, Suspense } from 'react'; import { BrowserRouter, HashRouter, Routes, Route, Navigate } from 'react-router-dom';
import AppLayout from './layouts/AppLayout'; import { Loading } from './components/ui';
import { useAppStore, PAGES_DEMO } from './stores/appStore';
// Pages has no SPA fallback: HashRouter keeps refresh/deep links working there.
// Local full-stack keeps clean BrowserRouter URLs.
const Router = PAGES_DEMO ? HashRouter : BrowserRouter;
import { translate, useT } from './utils/i18n';
import { Button, Card, Input } from './components/ui';
// Optional access-password gate (public deployments). No password configured
// on the backend -> status says not required and nothing renders.
function AccessGate(){
  const t=useT(); const demo=useAppStore(s=>s.demoMode);
  const [needed,setNeeded]=useState(false); const [pw,setPw]=useState(''); const [err,setErr]=useState(false);
  useEffect(()=>{ if(demo) return; let live=true;
    fetch('/api/v1/auth/status').then(r=>r.json()).then(j=>{ const d=j?.data??j; if(live&&d?.auth_required&&!d?.authenticated) setNeeded(true); }).catch(()=>{});
    return ()=>{live=false;}; },[demo]);
  if(!needed) return null;
  const submit=async()=>{ setErr(false);
    const r=await fetch('/api/v1/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({password:pw})});
    if(r.ok){ setNeeded(false); window.location.reload(); } else setErr(true); };
  return(<div className="fixed inset-0 z-50 flex items-center justify-center p-4" style={{background:'rgba(15,23,42,.55)'}}>
    <Card className="w-full max-w-sm"><h2 className="font-bold text-lg mb-2">{t('accessPasswordTitle')}</h2>
    <p className="text-sm mb-4" style={{color:'var(--color-secondary)'}}>{t('accessPasswordHint')}</p>
    <Input type="password" value={pw} placeholder={t('accessPasswordPlaceholder')} aria-label={t('accessPasswordPlaceholder')}
      onChange={(e:any)=>setPw(e.target.value)} onKeyDown={(e:any)=>{if(e.key==='Enter')submit();}}/>
    {err&&<p className="text-sm mt-2" style={{color:'var(--color-error)'}}>{t('accessPasswordWrong')}</p>}
    <Button className="w-full mt-4" onClick={submit}>{t('accessPasswordSubmit')}</Button></Card></div>);
}
const Dashboard=lazy(()=>import('./pages/Dashboard')); const Wizard=lazy(()=>import('./pages/Wizard')); const Pipeline=lazy(()=>import('./pages/Pipeline'));
const Monitor=lazy(()=>import('./pages/Monitor')); const Models=lazy(()=>import('./pages/Models'));
const Surveys=lazy(()=>import('./pages/Surveys')); const DataPage=lazy(()=>import('./pages/DataPage'));
const Analysis=lazy(()=>import('./pages/Analysis')); const History=lazy(()=>import('./pages/History'));
const SettingsPage=lazy(()=>import('./pages/SettingsPage'));
export default function App(){
  const theme=useAppStore(s=>s.theme); const lang=useAppStore(s=>s.lang);
  useEffect(()=>{document.documentElement.classList.toggle('dark',theme==='dark');},[theme]);
  useEffect(()=>{document.documentElement.lang=lang==='en'?'en':'zh-CN';document.title=translate(lang,'docTitle');},[lang]);
  return(<Router><AccessGate/><Suspense fallback={<Loading/>}><Routes><Route element={<AppLayout/>}>
    <Route index element={<Navigate to="/pipeline" replace/>}/>
    <Route path="dashboard" element={<Dashboard/>}/>
    <Route path="tasks/new" element={<Wizard/>}/>
    <Route path="pipeline" element={<Pipeline/>}/><Route path="pipeline/:taskId" element={<Pipeline/>}/>
    <Route path="monitor" element={<Monitor/>}/><Route path="monitor/:id" element={<Monitor/>}/>
    <Route path="models" element={<Models/>}/><Route path="surveys" element={<Surveys/>}/>
    <Route path="data" element={<DataPage/>}/><Route path="analysis" element={<Analysis/>}/>
    <Route path="history" element={<History/>}/><Route path="settings" element={<SettingsPage/>}/>
    <Route path="*" element={<Navigate to="/pipeline" replace/>}/>
  </Route></Routes></Suspense></Router>);
}
