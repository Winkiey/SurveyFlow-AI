import { NavLink, Outlet, useNavigate } from 'react-router-dom';
import { LayoutDashboard, PlusCircle, Workflow, Activity, Cpu, FileQuestion, Database, BarChart3, History, Settings, Moon, Sun, PanelLeft, FlaskConical } from 'lucide-react';
import { useAppStore, PAGES_DEMO } from '../stores/appStore';
import { useT } from '../utils/i18n';
import { useQuery } from '@tanstack/react-query';
import { api } from '../api/client';
import { Button, Badge } from '../components/ui';
export default function AppLayout(){
  const {lang,setLang,theme,setTheme,collapsed,toggleCollapsed,demoMode,setDemoMode}=useAppStore();
  const t=useT(); const nav=useNavigate();
  const health=useQuery({queryKey:['health',demoMode],queryFn:api.health,retry:false});
  const items=[{to:'/',icon:LayoutDashboard,label:t('dashboard')},{to:'/pipeline',icon:Workflow,label:t('pipeline')},{to:'/tasks/new',icon:PlusCircle,label:t('newTask')},{to:'/monitor',icon:Activity,label:t('monitor')},{to:'/models',icon:Cpu,label:t('models')},{to:'/surveys',icon:FileQuestion,label:t('surveys')},{to:'/data',icon:Database,label:t('data')},{to:'/analysis',icon:BarChart3,label:t('analysis')},{to:'/history',icon:History,label:t('history')},{to:'/settings',icon:Settings,label:t('settings')}];
  return(<div className="min-h-screen flex">
    <aside className="shrink-0 border-r flex flex-col" style={{width:collapsed?64:220,background:'var(--color-surface)',borderColor:'var(--color-border)'}}>
      <div className="p-4 flex items-center gap-2"><FlaskConical style={{color:'var(--color-primary)'}}/>{!collapsed&&<div><div className="font-bold">SurveyFlow AI</div><div className="text-xs" style={{color:'var(--color-secondary)'}}>{t('appTagline')}</div></div>}</div>
      <nav className="flex-1 px-2 space-y-1" aria-label={t('mainNav')}>{items.map(({to,icon:Icon,label})=>(<NavLink key={to} to={to} end={to==='/'} className={({isActive})=>`flex items-center gap-3 px-3 py-2 rounded-lg text-sm ${isActive?'font-semibold':''}`} style={({isActive})=>isActive?{background:'color-mix(in srgb, var(--color-primary) 12%, transparent)',color:'var(--color-primary)'}:{color:'var(--color-text)'}}><Icon size={18}/>{!collapsed&&label}</NavLink>))}</nav>
      <div className="p-3"><Button variant="ghost" onClick={toggleCollapsed} aria-label={t('collapseNav')}><PanelLeft size={18}/>{!collapsed&&t('collapse')}</Button></div>
    </aside>
    <div className="flex-1 min-w-0 flex flex-col">
      <header className="h-14 border-b flex items-center justify-between px-4 gap-3" style={{background:'var(--color-surface)',borderColor:'var(--color-border)'}}>
        <div className="flex items-center gap-2 text-sm"><Badge tone={demoMode?'var(--color-warning)':health.isSuccess?'var(--color-success)':'var(--color-error)'}>{demoMode?t('demoModeShort'):health.isSuccess?t('backendConnected'):health.isLoading?t('backendChecking'):t('backendDisconnected')}</Badge>{demoMode&&!PAGES_DEMO&&<Button variant="outline" onClick={()=>setDemoMode(false)}>{t('exitDemo')}</Button>}</div>
        <div className="flex items-center gap-2">
          <Button variant="ghost" onClick={()=>setLang(lang==='zh'?'en':'zh')} aria-label={t('switchLanguage')}>{lang==='zh'?'EN':t('langNameZh')}</Button>
          <Button variant="ghost" onClick={()=>setTheme(theme==='light'?'dark':'light')} aria-label={t('switchTheme')}>{theme==='light'?<Moon size={18}/>:<Sun size={18}/>}</Button>
          <Button onClick={()=>nav('/tasks/new')}><PlusCircle size={16}/>{t('newTask')}</Button>
        </div>
      </header>
      <main className="p-4 md:p-6 max-w-[1400px] w-full mx-auto"><Outlet/></main>
      <footer className="text-center text-xs py-4" style={{color:'var(--color-secondary)'}}>{t('footerNote')}</footer>
    </div>
  </div>);
}
