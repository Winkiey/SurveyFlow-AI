import { create } from 'zustand';
import { persist } from 'zustand/middleware';
// NOTE: Only non-sensitive UI preferences are persisted. API keys are NEVER stored here or in localStorage.
interface AppState { lang: 'zh'|'en'; theme: 'light'|'dark'; collapsed: boolean; demoMode: boolean; setLang:(v:'zh'|'en')=>void; setTheme:(v:'light'|'dark')=>void; toggleCollapsed:()=>void; setDemoMode:(v:boolean)=>void }
export const useAppStore = create<AppState>()(persist((set)=>({
  lang:'zh', theme:'light', collapsed:false, demoMode:false,
  setLang:(lang)=>set({lang}), setTheme:(theme)=>set({theme}), toggleCollapsed:()=>set(s=>({collapsed:!s.collapsed})), setDemoMode:(demoMode)=>set({demoMode}),
}),{ name:'surveyflow-prefs', partialize:(s)=>({lang:s.lang,theme:s.theme,collapsed:s.collapsed}) }));
