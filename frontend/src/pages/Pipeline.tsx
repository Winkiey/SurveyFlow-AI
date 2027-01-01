import { useEffect, useRef, useState } from 'react';
import { useParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { FileBarChart, FolderOpen, Link2, Play, Sparkles } from 'lucide-react';
import { api } from '../api/client';
import { Badge, Button, Card, Input, Label, Loading, PageTitle, Progress, Select, SyntheticBanner, Tabs, Textarea } from '../components/ui';
import ReportView from '../components/ReportView';
import type { Survey } from '../types';
import { demoSurveyFor } from '../utils/mock';
import { useAppStore } from '../stores/appStore';
import { fmtDate, fmtNum } from '../utils/format';
import { statusLabel, useLang, useT } from '../utils/i18n';
import { tokenLabel } from '../utils/usage';

/**
 * 一站式流水线：选已有问卷/导入 → 选模型+样本量+要求 → 同页运行
 * （进度+token 实时）→ 完成自动统计 → 同页报告+下载。不跳页、
 * 不需要导出再导入。已有任务也可一键生成报告（/pipeline/:taskId）。
 */
export default function Pipeline() {
  const { taskId: routeTaskId } = useParams();
  const demo = useAppStore((s) => s.demoMode);
  const t = useT(); const lang = useLang(); const qc = useQueryClient();
  const [tab, setTab] = useState('existing');
  const [survey, setSurvey] = useState<Survey | null>(null);
  const [url, setUrl] = useState(''); const [content, setContent] = useState('');
  const [modelId, setModelId] = useState('');
  const [sampleCount, setSampleCount] = useState(100);
  const [requirement, setRequirement] = useState('');
  const [taskId, setTaskId] = useState(routeTaskId || '');
  const [report, setReport] = useState<any>(null);
  const [phase, setPhase] = useState<'idle' | 'running' | 'analyzing' | 'done' | 'failed'>('idle');
  const [msg, setMsg] = useState(''); const [busy, setBusy] = useState(false);
  const reportForRef = useRef('');

  const surveys = useQuery({ queryKey: ['surveys', demo, lang], queryFn: api.listSurveys, retry: false });
  const models = useQuery({ queryKey: ['models', demo, lang], queryFn: api.listModels, retry: false });
  const tasks = useQuery({ queryKey: ['tasks', demo, lang], queryFn: api.listTasks, retry: false });
  const completedTasks = (tasks.data ?? []).filter((x) => x.status === 'COMPLETED' || x.completed_count > 0);
  const [existingTaskId, setExistingTaskId] = useState('');

  const task = useQuery({
    queryKey: ['pipeline-task', taskId, demo, lang],
    queryFn: () => api.getTask(taskId),
    enabled: !!taskId && phase === 'running',
    retry: false, refetchInterval: 2000,
  });

  async function loadReport(id: string) {
    if (reportForRef.current === id && report) return;
    reportForRef.current = id;
    setPhase('analyzing'); setMsg('');
    try {
      const r = await api.getTaskReport(id);
      setReport(r); setPhase('done');
      qc.invalidateQueries({ queryKey: ['tasks'] });
    } catch (e: any) {
      reportForRef.current = '';
      setPhase('failed'); setMsg(t('pipeFailed', { message: e.message }));
    }
  }

  // 路由带任务 id（历史/监控页「生成报告」）→ 直接出报告
  useEffect(() => {
    if (routeTaskId) { setTaskId(routeTaskId); loadReport(routeTaskId); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [routeTaskId]);

  // 运行完成 → 同页自动统计出报告
  useEffect(() => {
    const s = task.data?.status;
    if (phase === 'running' && s === 'COMPLETED') loadReport(taskId);
    if (phase === 'running' && (s === 'FAILED' || s === 'CANCELLED')) {
      setPhase('failed'); setMsg(t('pipeFailed', { message: statusLabel(lang, s) }));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [task.data?.status, phase, taskId]);

  async function pickExisting(id: string) {
    setBusy(true); setMsg('');
    try { setSurvey(await api.getSurvey(id)); }
    catch (e: any) { setMsg(t('existingSurveyLoadFailed', { message: e.message })); }
    finally { setBusy(false); }
  }

  async function doParse(kind: string) {
    setBusy(true); setMsg('');
    try {
      if (kind === 'demo') setSurvey(demoSurveyFor(lang));
      else if (kind === 'url') setSurvey(await api.parseSurvey({ source_type: 'url', url }));
      else setSurvey(await api.parseSurvey({ source_type: 'text', content }));
    } catch (e: any) { setMsg(t('parseFailed', { message: e.message })); }
    finally { setBusy(false); }
  }

  async function startPipeline() {
    if (!survey) { setMsg(t('importSurveyFirst')); return; }
    setBusy(true); setMsg(''); setReport(null); reportForRef.current = '';
    try {
      let sid = survey.id;
      if (!demo && (sid.startsWith('demo-') || !sid)) {
        const created = await api.createSurvey({ ...survey, id: undefined });
        sid = created.id;
      }
      const config = {
        name: survey.title + t('simulationTaskSuffix'),
        sample_count: sampleCount, batch_size: 10, concurrency: 4,
        random_seed: 42, language: lang === 'en' ? 'en' : 'zh-CN',
        subjective_max_length: 200, natural_language: requirement,
        model_profile_id: modelId || undefined,
        statistics: { descriptive: true, cronbach_alpha: true, omega: true, citc: true, kmo: true, bartlett: true, efa: true, correlation: true },
        budget: { enabled: true, max_cost_usd: 5 },
        output_formats: ['xlsx', 'csv', 'json'],
      };
      const created = await api.createTask({ name: config.name, survey_id: sid, config });
      setTaskId(created.id);
      await api.taskAction(created.id, 'start');
      setPhase('running');
    } catch (e: any) {
      setPhase('failed'); setMsg(t('pipeFailed', { message: e.message }));
    } finally { setBusy(false); }
  }

  const step = report ? 4 : phase === 'running' || phase === 'analyzing' ? 3 : survey ? 2 : 1;
  const taskData = task.data;

  return (
    <div>
      <SyntheticBanner />
      <PageTitle title={t('pipeline')} desc={t('pipelineDesc')} />
      <div className="flex flex-wrap gap-2 mb-4">
        {[t('pipeStep1'), t('pipeStep2'), t('pipeStep3'), t('pipeStep4')].map((label, i) => (
          <span key={label} className="btn" style={step === i + 1
            ? { background: 'var(--color-primary)', color: '#fff' }
            : step > i + 1
              ? { background: 'color-mix(in srgb, var(--color-success) 15%, transparent)' }
              : { background: 'var(--color-surface)', border: '1px solid var(--color-border)' }}>{label}</span>
        ))}
      </div>
      {msg && <Card className="mb-4 text-sm whitespace-pre-wrap break-words">{msg}</Card>}

      <Card className="mb-4">
        <h3 className="font-bold mb-3">{t('pipeExistingTask')}</h3>
        {completedTasks.length === 0
          ? <p className="text-sm" style={{ color: 'var(--color-secondary)' }}>{t('pipeNoTask')}</p>
          : (
            <div className="flex flex-wrap gap-2 items-end">
              <div className="flex-1 min-w-[240px]">
                <Label>{t('pipeSelectTask')}</Label>
                <Select value={existingTaskId || completedTasks[0]?.id || ''} onChange={(e) => setExistingTaskId(e.target.value)}>
                  {completedTasks.map((x) => (
                    <option key={x.id} value={x.id}>{x.name} · {x.completed_count}/{x.sample_count} · {statusLabel(lang, x.status)}</option>
                  ))}
                </Select>
              </div>
              <Button disabled={phase === 'analyzing'} onClick={() => {
                const id = existingTaskId || completedTasks[0]?.id;
                if (id) { setTaskId(id); reportForRef.current = ''; loadReport(id); }
              }}><FileBarChart size={16} />{t('pipeGenerateReport')}</Button>
            </div>
          )}
      </Card>

      <Card className="mb-4">
        <h3 className="font-bold mb-3">{t('pipeStep1')}</h3>
        {survey ? (
          <div className="flex flex-wrap items-center gap-3">
            <p className="text-sm font-medium">{t('pipeSelectedSurvey', { title: survey.title, count: survey.questions.length })}</p>
            <Button variant="outline" onClick={() => setSurvey(null)}>{t('pipeChangeSurvey')}</Button>
          </div>
        ) : (
          <>
            <Tabs active={tab} onChange={setTab} tabs={[
              { id: 'existing', label: t('tabExisting') },
              { id: 'url', label: t('tabUrlImport') },
              { id: 'text', label: t('tabPasteText') },
              { id: 'demo', label: t('tabExample') },
            ]} />
            {tab === 'existing' && (
              surveys.isLoading ? <Loading />
                : surveys.isError ? <p className="text-sm" style={{ color: 'var(--color-error)' }}>{t('existingSurveyLoadFailed', { message: (surveys.error as Error).message })} <Button variant="outline" onClick={() => surveys.refetch()}>{t('retry')}</Button></p>
                : (surveys.data ?? []).length === 0 ? <p className="text-sm" style={{ color: 'var(--color-secondary)' }}>{t('existingSurveyEmpty')}</p>
                : <div className="space-y-2">{(surveys.data ?? []).map((sv) => (
                  <div key={sv.id} className="flex flex-wrap items-center gap-3 border rounded-lg p-3" style={{ borderColor: 'var(--color-border)' }}>
                    <FolderOpen size={18} />
                    <div className="flex-1 min-w-[200px]">
                      <div className="font-medium">{sv.title}</div>
                      <div className="flex gap-2 flex-wrap mt-1">
                        <Badge>{t('questionCount', { count: sv.question_count ?? sv.questions.length })}</Badge>
                        {sv.source_type && <Badge>{sv.source_type}</Badge>}
                        <span className="text-xs" style={{ color: 'var(--color-secondary)' }}>{fmtDate(sv.created_at)}</span>
                      </div>
                    </div>
                    <Button disabled={busy} onClick={() => pickExisting(sv.id)}>{t('selectThisSurvey')}</Button>
                  </div>
                ))}</div>
            )}
            {tab === 'url' && (
              <div className="space-y-3">
                <div><Label>{t('surveyLinkLabel')}</Label><Input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://..." /></div>
                <Button disabled={!url || busy} onClick={() => doParse('url')}><Link2 size={16} />{t('parseLink')}</Button>
              </div>
            )}
            {tab === 'text' && (
              <div className="space-y-3">
                <Textarea rows={8} value={content} onChange={(e) => setContent(e.target.value)} placeholder={t('pasteTextPlaceholder')} />
                <Button disabled={!content || busy} onClick={() => doParse('text')}>{t('parseAsText')}</Button>
              </div>
            )}
            {tab === 'demo' && <Button onClick={() => doParse('demo')}><Sparkles size={16} />{t('useExampleSurvey')}</Button>}
          </>
        )}
      </Card>

      <Card className="mb-4">
        <h3 className="font-bold mb-3">{t('pipeStep2')}</h3>
        <div className="grid md:grid-cols-2 gap-3">
          <div>
            <Label>{t('pipeModel')}</Label>
            <Select value={modelId} onChange={(e) => setModelId(e.target.value)}>
              <option value="">{t('useDefaultModel')}</option>
              {(models.data ?? []).map((m) => <option key={m.id} value={m.id}>{m.name} ({m.provider}/{m.model})</option>)}
            </Select>
          </div>
          <div>
            <Label>{t('pipeSampleCount')}</Label>
            <Input type="number" min={1} value={sampleCount} onChange={(e) => setSampleCount(Number(e.target.value))} />
          </div>
        </div>
        <div className="mt-3">
          <Label>{t('pipeRequirement')}</Label>
          <Textarea rows={2} value={requirement} placeholder={t('pipeRequirementPlaceholder')} onChange={(e) => setRequirement(e.target.value)} />
        </div>
        <Button className="mt-4" disabled={busy || !survey || phase === 'running' || phase === 'analyzing'} onClick={startPipeline}>
          <Play size={16} />{t('pipeStart')}
        </Button>
      </Card>

      {(phase === 'running' || phase === 'analyzing') && (
        <Card className="mb-4">
          <h3 className="font-bold mb-3">{t('pipeStep3')}</h3>
          {phase === 'analyzing' ? <Loading /> : (
            <>
              <Progress value={taskData?.progress ?? 0} />
              <p className="text-sm mt-2">{t('pipeRunning')}</p>
              {taskData && (
                <p className="text-sm mt-1">
                  {t('pipeProgress', {
                    done: taskData.completed_count, total: taskData.sample_count,
                    failed: taskData.failed_count, tokens: tokenLabel(lang, taskData),
                  })}
                  {' · '}{statusLabel(lang, taskData.status)}
                  {taskData.provider ? ` · ${taskData.provider}/${taskData.model ?? ''}` : ''}
                  {' · '}{fmtNum(taskData.call_count)} calls
                </p>
              )}
            </>
          )}
          {phase === 'analyzing' && <p className="text-sm text-center">{t('pipeAnalyzing')}</p>}
        </Card>
      )}

      {report && (
        <>
          <h2 className="text-xl font-bold mb-3">{t('pipeStep4')} · {t('pipeReportTitle')}</h2>
          <ReportView report={report} />
        </>
      )}
    </div>
  );
}
