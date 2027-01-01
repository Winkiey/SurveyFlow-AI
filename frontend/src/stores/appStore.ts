import { create } from 'zustand';
import { persist } from 'zustand/middleware';
// NOTE: Only non-sensitive UI preferences are persisted. API keys are NEVER stored here or in localStorage.
interface AppState { lang: 'zh'|'en'; theme: 'light'|'dark'; collapsed: boolean; demoMode: boolean; setLang:(v:'zh'|'en')=>void; setTheme:(v:'light'|'dark')=>void; toggleCollapsed:()=>void; setDemoMode:(v:boolean)=>void }
// GitHub Pages static demo build: no backend exists, so demo mode is forced on
// and cannot be exited (avoids failed /api calls on a static host).
export const PAGES_DEMO = (import.meta as any).env?.VITE_PAGES_DEMO === '1';
export const useAppStore = create<AppState>()(persist((set)=>({
  lang:'zh', theme:'light', collapsed:false, demoMode:PAGES_DEMO,
  setLang:(lang)=>set({lang}), setTheme:(theme)=>set({theme}), toggleCollapsed:()=>set(s=>({collapsed:!s.collapsed})), setDemoMode:(demoMode)=>set({demoMode:PAGES_DEMO?true:demoMode}),
}),{ name:'surveyflow-prefs', partialize:(s)=>({lang:s.lang,theme:s.theme,collapsed:s.collapsed}) }));
