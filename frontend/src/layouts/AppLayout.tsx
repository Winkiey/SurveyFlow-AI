import { useState } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import {
  LayoutDashboard, PlusCircle, Workflow, Activity, Cpu, FileQuestion, Database,
  BarChart3, History, Settings, Moon, Sun, PanelLeft, FlaskConical, ChevronDown,
} from 'lucide-react';
import { useAppStore, PAGES_DEMO } from '../stores/appStore';
import { useT } from '../utils/i18n';
import { useQuery } from '@tanstack/react-query';
import { api } from '../api/client';
import { Button, Badge } from '../components/ui';

/**
 * Navigation is deliberately small: the one-stop flow first, then the user's
 * own surveys/tasks, then configuration. Legacy step pages stay reachable
 * under "more tools" instead of competing with the main path.
 */
export default function AppLayout() {
  const { lang, setLang, theme, setTheme, collapsed, toggleCollapsed, demoMode, setDemoMode } = useAppStore();
  const t = useT(); const nav = useNavigate(); const loc = useLocation();
  const health = useQuery({ queryKey: ['health', demoMode], queryFn: api.health, retry: false });

  const core = [
    { group: t('navMainFlow'), items: [{ to: '/pipeline', icon: Workflow, label: t('pipeline') }] },
    {
      group: t('navMyContent'), items: [
        { to: '/surveys', icon: FileQuestion, label: t('surveys') },
        { to: '/history', icon: History, label: t('history') },
      ],
    },
    {
      group: t('navConfig'), items: [
        { to: '/models', icon: Cpu, label: t('models') },
        { to: '/settings', icon: Settings, label: t('settings') },
      ],
    },
  ];
  const more = [
    { to: '/dashboard', icon: LayoutDashboard, label: t('dashboard') },
    { to: '/tasks/new', icon: PlusCircle, label: t('newTask') },
    { to: '/monitor', icon: Activity, label: t('monitor') },
    { to: '/data', icon: Database, label: t('data') },
    { to: '/analysis', icon: BarChart3, label: t('analysis') },
  ];
  const inMore = more.some(m => loc.pathname.startsWith(m.to));
  const [moreOpen, setMoreOpen] = useState(inMore);
  const mobileItems = core.flatMap(g => g.items);

  const item = ({ to, icon: Icon, label }: { to: string; icon: any; label: string }) => (
    <NavLink key={to} to={to} title={collapsed ? label : undefined}
      className={({ isActive }) => `nav-item ${isActive ? 'active' : ''} ${collapsed ? 'justify-center' : ''}`}>
      <Icon size={18} className="shrink-0" />{!collapsed && <span className="truncate">{label}</span>}
    </NavLink>
  );

  return (
    <div className="min-h-screen flex">
      <aside className="shrink-0 border-r hidden md:flex flex-col sticky top-0 h-screen overflow-y-auto"
        style={{ width: collapsed ? 68 : 228, background: 'var(--color-surface)', borderColor: 'var(--color-border)' }}>
        <div className="p-4 flex items-center gap-2.5">
          <span className="flex items-center justify-center w-9 h-9 rounded-xl shrink-0"
            style={{ background: 'var(--color-primary-soft)', color: 'var(--color-primary)' }}><FlaskConical size={19} /></span>
          {!collapsed && <div className="min-w-0"><div className="font-bold leading-tight">SurveyFlow AI</div>
            <div className="text-xs truncate" style={{ color: 'var(--color-secondary)' }}>{t('appTagline')}</div></div>}
        </div>
        <nav className="flex-1 px-2.5 pb-2" aria-label={t('mainNav')}>
          {core.map(g => (
            <div key={g.group}>
              {!collapsed && <div className="nav-group">{g.group}</div>}
              <div className="space-y-0.5">{g.items.map(item)}</div>
            </div>
          ))}
          <div className="mt-3" />
          <button className={`nav-item w-full ${collapsed ? 'justify-center' : ''}`} aria-expanded={moreOpen || inMore}
            onClick={() => setMoreOpen(o => !o)} title={collapsed ? t('navMoreTools') : t('navMoreHint')}>
            <ChevronDown size={18} className="shrink-0 transition-transform" style={{ transform: (moreOpen || inMore) ? 'none' : 'rotate(-90deg)' }} />
            {!collapsed && <span className="truncate">{t('navMoreTools')}</span>}
          </button>
          {(moreOpen || inMore) && <div className="space-y-0.5 mt-0.5">{more.map(item)}</div>}
        </nav>
        <div className="p-2.5 border-t" style={{ borderColor: 'var(--color-border)' }}>
          <Button variant="ghost" className="w-full" onClick={toggleCollapsed} aria-label={t('collapseNav')}>
            <PanelLeft size={18} />{!collapsed && t('collapse')}</Button>
        </div>
      </aside>

      <div className="flex-1 min-w-0 flex flex-col">
        <header className="min-h-14 border-b flex items-center justify-between px-3 md:px-5 py-2 gap-2 sticky top-0 z-30"
          style={{ background: 'var(--color-surface)', borderColor: 'var(--color-border)' }}>
          <div className="flex items-center gap-2 text-sm min-w-0">
            <span className="md:hidden flex items-center gap-1.5 font-bold shrink-0">
              <FlaskConical size={18} style={{ color: 'var(--color-primary)' }} />SurveyFlow</span>
            <Badge tone={demoMode ? 'var(--color-warning)' : health.isSuccess ? 'var(--color-success)' : 'var(--color-error)'}>
              {demoMode ? t('demoModeShort') : health.isSuccess ? t('realMode') : health.isLoading ? t('backendChecking') : t('backendDisconnected')}
            </Badge>
            {demoMode && !PAGES_DEMO && <Button variant="outline" onClick={() => setDemoMode(false)}>{t('exitDemo')}</Button>}
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            <Button variant="ghost" onClick={() => setLang(lang === 'zh' ? 'en' : 'zh')} aria-label={t('switchLanguage')}>{lang === 'zh' ? 'EN' : t('langNameZh')}</Button>
            <Button variant="ghost" onClick={() => setTheme(theme === 'light' ? 'dark' : 'light')} aria-label={t('switchTheme')}>
              {theme === 'light' ? <Moon size={18} /> : <Sun size={18} />}</Button>
            <Button className="!hidden sm:!inline-flex" onClick={() => nav('/pipeline')}><Workflow size={16} />{t('startPipeline')}</Button>
          </div>
        </header>

        <main className="p-4 md:p-6 pb-24 md:pb-6 max-w-[1180px] w-full mx-auto flex-1"><Outlet /></main>
        <footer className="text-center text-xs px-4 pb-24 md:pb-5" style={{ color: 'var(--color-secondary)' }}>{t('footerNote')}</footer>
      </div>

      {/* Mobile bottom navigation: the same five core entries */}
      <nav className="md:hidden fixed bottom-0 inset-x-0 z-40 border-t flex"
        style={{ background: 'var(--color-surface)', borderColor: 'var(--color-border)' }} aria-label={t('mainNav')}>
        {mobileItems.map(({ to, icon: Icon, label }) => (
          <NavLink key={to} to={to}
            className={({ isActive }) => `flex-1 flex flex-col items-center gap-0.5 py-2 text-[11px] ${isActive ? 'font-bold' : ''}`}
            style={({ isActive }) => ({ color: isActive ? 'var(--color-primary)' : 'var(--color-secondary)' })}>
            <Icon size={20} /><span className="truncate max-w-full px-0.5">{label}</span>
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
