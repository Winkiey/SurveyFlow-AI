import { useEffect, lazy, Suspense } from 'react'; import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import AppLayout from './layouts/AppLayout'; import { Loading } from './components/ui';
import { useAppStore } from './stores/appStore';
import { translate } from './utils/i18n';
const Dashboard=lazy(()=>import('./pages/Dashboard')); const Wizard=lazy(()=>import('./pages/Wizard'));
const Monitor=lazy(()=>import('./pages/Monitor')); const Models=lazy(()=>import('./pages/Models'));
const Surveys=lazy(()=>import('./pages/Surveys')); const DataPage=lazy(()=>import('./pages/DataPage'));
const Analysis=lazy(()=>import('./pages/Analysis')); const History=lazy(()=>import('./pages/History'));
const SettingsPage=lazy(()=>import('./pages/SettingsPage'));
export default function App(){
  const theme=useAppStore(s=>s.theme); const lang=useAppStore(s=>s.lang);
  useEffect(()=>{document.documentElement.classList.toggle('dark',theme==='dark');},[theme]);
  useEffect(()=>{document.documentElement.lang=lang==='en'?'en':'zh-CN';document.title=translate(lang,'docTitle');},[lang]);
  return(<BrowserRouter><Suspense fallback={<Loading/>}><Routes><Route element={<AppLayout/>}>
    <Route index element={<Dashboard/>}/>
    <Route path="tasks/new" element={<Wizard/>}/>
    <Route path="monitor" element={<Monitor/>}/><Route path="monitor/:id" element={<Monitor/>}/>
    <Route path="models" element={<Models/>}/><Route path="surveys" element={<Surveys/>}/>
    <Route path="data" element={<DataPage/>}/><Route path="analysis" element={<Analysis/>}/>
    <Route path="history" element={<History/>}/><Route path="settings" element={<SettingsPage/>}/>
    <Route path="*" element={<Navigate to="/" replace/>}/>
  </Route></Routes></Suspense></BrowserRouter>);
}
