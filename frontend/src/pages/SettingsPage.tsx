import { useEffect, useState } from 'react'; import { useQuery } from '@tanstack/react-query';
import { Save, Trash2, Download, Upload } from 'lucide-react';
import { api } from '../api/client'; import { Button, Card, PageTitle, SyntheticBanner, Input, Label, Select } from '../components/ui';
import { useAppStore, PAGES_DEMO } from '../stores/appStore'; import { downloadJson } from '../utils/format';
import { useT } from '../utils/i18n';
export default function SettingsPage(){
  const {lang,setLang,theme,setTheme,demoMode,setDemoMode}=useAppStore(); const t=useT();
  const remote=useQuery({queryKey:['settings',demoMode,lang],queryFn:api.getSettings,retry:false});
  const models=useQuery({queryKey:['models',demoMode,lang],queryFn:api.listModels,retry:false});
  const [form,setForm]=useState<any>({default_model_id:'',concurrency:4,timeout_seconds:60,max_retries:2,privacy_mode:true});
  const [msg,setMsg]=useState('');
  useEffect(()=>{if(remote.data)setForm((p:any)=>({...p,...remote.data}));},[remote.data]);
  async function save(){try{const r=await api.patchSettings(form);setMsg(t('settingsSaved',{result:JSON.stringify(r)}));}catch(e:any){setMsg(t('settingsSaveFailed',{message:e.message}));}}
  function backup(){downloadJson('surveyflow-settings-backup.json',{lang,theme,...form,note:t('backupNote')});}
  function restore(e:React.ChangeEvent<HTMLInputElement>){const f=e.target.files?.[0];if(!f)return;f.text().then(txt=>{try{const j=JSON.parse(txt);if(j.lang)setLang(j.lang);if(j.theme)setTheme(j.theme);setForm({...form,...j});setMsg(t('backupLoaded'));}catch{setMsg(t('backupParseFailed'));}});}
  return(<div><SyntheticBanner/><PageTitle title={t('settings')} desc={t('settingsDesc')}/>
  {msg&&<Card className="mb-4 text-sm break-words">{msg}</Card>}
  {remote.isError&&<Card className="mb-4 text-sm" >{t('settingsLoadFailed',{message:(remote.error as Error).message})}</Card>}
  <div className="grid md:grid-cols-2 gap-4">
    <Card><h3 className="font-bold mb-3">{t('uiPrefs')}</h3><div className="space-y-3">
      <div><Label>{t('language')}</Label><Select value={lang} onChange={e=>setLang(e.target.value as any)}><option value="zh">{t('langNameZh')}</option><option value="en">English</option></Select></div>
      <div><Label>{t('theme')}</Label><Select value={theme} onChange={e=>setTheme(e.target.value as any)}><option value="light">{t('themeLight')}</option><option value="dark">{t('themeDark')}</option></Select></div>
      <label className="flex gap-2 text-sm"><input type="checkbox" checked={demoMode} disabled={PAGES_DEMO} onChange={e=>setDemoMode(e.target.checked)}/>{t('demoModeToggle')}</label></div></Card>
    <Card><h3 className="font-bold mb-3">{t('runSettings')}</h3><div className="space-y-3">
      <div><Label>{t('defaultModel')}</Label><Select value={form.default_model_id||''} onChange={e=>setForm({...form,default_model_id:e.target.value})}><option value="">{t('unspecified')}</option>{(models.data??[]).map(m=><option key={m.id} value={m.id}>{m.name}</option>)}</Select></div>
      <div className="grid grid-cols-3 gap-3">
        <div><Label>{t('concurrency')}</Label><Input type="number" value={form.concurrency} onChange={e=>setForm({...form,concurrency:Number(e.target.value)})}/></div>
        <div><Label>{t('timeoutSeconds')}</Label><Input type="number" value={form.timeout_seconds} onChange={e=>setForm({...form,timeout_seconds:Number(e.target.value)})}/></div>
        <div><Label>{t('maxRetries')}</Label><Input type="number" value={form.max_retries} onChange={e=>setForm({...form,max_retries:Number(e.target.value)})}/></div></div>
      <label className="flex gap-2 text-sm"><input type="checkbox" checked={!!form.privacy_mode} onChange={e=>setForm({...form,privacy_mode:e.target.checked})}/>{t('privacyMode')}</label>
      <Button onClick={save}><Save size={16}/>{t('saveSettings')}</Button></div></Card>
    <Card><h3 className="font-bold mb-3">{t('dataCleanup')}</h3><p className="text-sm mb-3" style={{color:'var(--color-secondary)'}}>{t('dataCleanupHint')}</p>
      <Button variant="danger" onClick={()=>{localStorage.removeItem('surveyflow-prefs');setMsg(t('localPrefsCleared'));}}><Trash2 size={16}/>{t('clearLocalPrefs')}</Button></Card>
    <Card><h3 className="font-bold mb-3">{t('backupRestore')}</h3><div className="flex flex-wrap gap-2">
      <Button variant="outline" onClick={backup}><Download size={16}/>{t('exportSettingsBackup')}</Button>
      <label className="btn btn-outline cursor-pointer"><Upload size={16}/>{t('importBackup')}<input type="file" accept=".json" className="hidden" onChange={restore}/></label></div>
      <p className="text-xs mt-2" style={{color:'var(--color-secondary)'}}>{t('backupExcludes')}</p></Card>
  </div></div>);
}
