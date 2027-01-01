import type { Survey, Task, ModelConfig } from '../types';
import type { Lang } from './i18n';
// Explicit DEMO data only. Used solely when user enters demo mode. Always labeled synthetic/demo in UI.
// Demo content follows the UI language so EN mode shows no leftover Chinese.
const pick = (lang: Lang, zh: string, en: string) => (lang === 'en' ? en : zh);

export function demoSurveyFor(lang: Lang): Survey {
  const p = (zh: string, en: string) => pick(lang, zh, en);
  return {
    id: 'demo-survey-1',
    title: p('大学生学习投入度调查（示例）', 'College Student Engagement Survey (example)'),
    description: p('演示问卷：用于体验流程，全部为合成示例。', 'Demo survey for trying the flow; entirely synthetic example content.'),
    version: 1,
    dimensions: [
      { id: 'd1', name: p('学习投入', 'Engagement'), question_ids: ['q1', 'q2', 'q3'] },
      { id: 'd2', name: p('满意度', 'Satisfaction'), question_ids: ['q4', 'q5'] },
    ],
    questions: [
      { id: 'q1', type: 'likert', title: p('我能专注完成课堂学习任务', 'I can stay focused on in-class learning tasks'), required: true, scale_min: 1, scale_max: 5, dimension_ids: ['d1'], options: [1, 2, 3, 4, 5].map((v) => ({ id: 'o' + v, text: String(v), value: v })) },
      { id: 'q2', type: 'likert', title: p('我经常拖延学习任务（反向题）', 'I often put off study tasks (reverse item)'), required: true, scale_min: 1, scale_max: 5, dimension_ids: ['d1'], reverse_scored: true, options: [1, 2, 3, 4, 5].map((v) => ({ id: 'o' + v, text: String(v), value: v })) },
      { id: 'q3', type: 'single_choice', title: p('你每周自习时长？', 'How many hours do you self-study per week?'), required: true, dimension_ids: ['d1'], options: [{ id: 'a', text: p('<5小时', '<5 hours'), value: 1 }, { id: 'b', text: p('5-10小时', '5-10 hours'), value: 2 }, { id: 'c', text: p('>10小时', '>10 hours'), value: 3 }] },
      { id: 'q4', type: 'rating', title: p('对课程整体满意度评分', 'Overall satisfaction with the course'), required: true, scale_min: 1, scale_max: 10, dimension_ids: ['d2'] },
      { id: 'q5', type: 'text_short', title: p('一句话说明改进建议', 'One sentence: what should improve?'), required: false, dimension_ids: ['d2'] },
    ],
  };
}

export function demoTasksFor(lang: Lang): Task[] {
  const p = (zh: string, en: string) => pick(lang, zh, en);
  return [
    { id: 'demo-task-1', name: p('学习投入度模拟（演示）', 'Engagement simulation (demo)'), status: 'RUNNING', sample_count: 200, completed_count: 126, failed_count: 3, progress: 0.63, cost_usd: 0.8421, total_tokens: 184320, created_at: new Date(Date.now() - 3600e3).toISOString(), survey_id: 'demo-survey-1', call_count: 129, eta_seconds: 420 },
    { id: 'demo-task-2', name: p('满意度小样本预览（演示）', 'Satisfaction small-sample preview (demo)'), status: 'COMPLETED', sample_count: 30, completed_count: 30, failed_count: 0, progress: 1, cost_usd: 0.0912, total_tokens: 21450, created_at: new Date(Date.now() - 86400e3).toISOString(), survey_id: 'demo-survey-1', call_count: 30 },
    { id: 'demo-task-3', name: p('草稿：校园服务调查（演示）', 'Draft: campus services survey (demo)'), status: 'DRAFT', sample_count: 100, completed_count: 0, failed_count: 0, progress: 0, cost_usd: 0, total_tokens: 0, created_at: new Date(Date.now() - 2 * 86400e3).toISOString(), survey_id: 'demo-survey-1' },
  ];
}

export function demoModelsFor(lang: Lang): ModelConfig[] {
  return [
    { id: 'demo-model-1', name: pick(lang, '演示模型（Mock）', 'Demo model (Mock)'), provider: 'mock', base_url: 'https://api.example.com/v1', model: 'mock-chat', api_key_masked: 'sk-••••demo', is_default: true, temperature: 0.7, capabilities: ['chat', 'json_mode'], status: 'demo' },
  ];
}

export function demoSamplesFor(lang: Lang) {
  const p = (zh: string, en: string) => pick(lang, zh, en);
  const hours = [p('<5小时', '<5 hours'), p('5-10小时', '5-10 hours'), p('>10小时', '>10 hours')];
  return Array.from({ length: 24 }, (_, i) => ({
    id: `demo-sample-${i + 1}`, index: i + 1, source: 'synthetic_demo', synthetic: true, status: 'completed',
    created_at: new Date().toISOString(),
    answers: { q1: 3 + (i % 3), q2: 2 + (i % 4), q3: hours[i % 3], q4: 6 + (i % 5), q5: p('希望增加案例教学（合成示例）', 'More case-based teaching, please (synthetic example)') },
  }));
}

export function demoLogsFor(lang: Lang): string[] {
  const p = (zh: string, en: string) => pick(lang, zh, en);
  return [
    p('[演示] 任务已启动，批次 1/4', '[demo] Task started, batch 1/4'),
    p('[演示] 已完成 50/200，失败 1', '[demo] Completed 50/200, failed 1'),
    p('[演示] Token 累计 72,400，费用 $0.31', '[demo] Tokens so far 72,400, cost $0.31'),
    p('[演示] 正在生成第 127 条合成样本', '[demo] Generating synthetic sample #127'),
  ];
}

export function demoAnalysisFor(lang: Lang) {
  const p = (zh: string, en: string) => pick(lang, zh, en);
  // 与后端真实返回同形状，演示模式走同一套卡片/表格渲染。
  return {
    reliability: { applicable: true, alpha: 0.823, standardized_alpha: 0.831, mcdonalds_omega: 0.84, n: 200, k: 5, question_ids: ['q1', 'q2', 'q3', 'q4', 'q5'], interpretation: p('内部一致性良好（0.80–0.90）。', 'Good internal consistency (0.80–0.90).'), warnings: [], citc: { q1: 0.61, q2: 0.55, q3: 0.48, q4: 0.66, q5: 0.52 }, alpha_if_deleted: { q1: 0.79, q2: 0.8, q3: 0.82, q4: 0.77, q5: 0.81 }, per_dimension: { [p('学习投入', 'Engagement')]: { applicable: true, alpha: 0.842, k: 3, n: 200 }, [p('满意度', 'Satisfaction')]: { applicable: true, alpha: 0.781, k: 2, n: 200 } } },
    descriptive: { descriptive: { q1: { valid: 200, mean: 3.86, std: 0.74, min: 1, max: 5, mode: 4 }, q2: { valid: 200, mean: 2.91, std: 0.88, min: 1, max: 5, mode: 3 }, q4: { valid: 198, mean: 3.42, std: 1.06, min: 1, max: 5, mode: 4 } } },
    correlation: { correlation: { question_ids: ['q1', 'q2', 'q3', 'q4'], matrix: [[1, -0.52, 0.41, 0.58], [-0.52, 1, -0.33, -0.47], [0.41, -0.33, 1, 0.36], [0.58, -0.47, 0.36, 1]] } },
    factor: { kmo: { applicable: true, overall: 0.812, n: 200, question_ids: ['q1', 'q2', 'q3', 'q4'], interpretation: p('KMO 0.80–0.90，非常适合因子分析。', 'KMO 0.80–0.90, excellent for factor analysis.') }, bartlett: { applicable: true, chi2: 486.2, df: 6, p_value: 0.0001, interpretation: p('p<0.05，适合因子分析。', 'p<0.05, suitable for factor analysis.') }, efa: { applicable: true, n: 200, question_ids: ['q1', 'q2', 'q3', 'q4'], eigenvalues: [3.42, 1.18, 0.72, 0.41], factor_names: ['F1', 'F2'], loadings: { q1: [0.82, 0.1], q2: [0.74, -0.2], q3: [0.68, 0.3], q4: [0.79, 0.05] } } },
  };
}

export function demoReportFor(lang: Lang) {
  const p = (zh: string, en: string) => pick(lang, zh, en);
  const a: any = demoAnalysisFor(lang);
  // 与后端 /tasks/{id}/report 同形状，演示模式走同一套报告渲染。
  const analysis = {
    descriptive: a.descriptive.descriptive,
    reliability: a.reliability,
    correlation: { ...a.correlation.correlation, method: 'pearson' },
    kmo: a.factor.kmo, bartlett: a.factor.bartlett, efa: a.factor.efa,
    data_quality: { n: 30, duplicate_answer_rows: 1, straightline_count: 0,
      missing_rate_overall: 0.01, source_counts: { synthetic_demo: 30 } },
    n: 30,
  };
  const conclusions = [
    { code: 'alpha_good', level: 'ok', params: { alpha: 0.823 },
      text: p("Cronbach's α=0.823（≥0.80），量表内部一致性良好。", "Cronbach's α=0.823 (≥0.80), good internal consistency.") },
    { code: 'synthetic_notice', level: 'info', params: {},
      text: p('本报告全部样本为 LLM 合成模拟数据，不得冒充真实受访者。', 'All samples are LLM-simulated synthetic data; never present them as real respondents.') },
  ];
  return { demo: true,
    task: { id: 'demo-task-2', name: p('满意度小样本预览（演示）', 'Satisfaction preview (demo)'),
      usage: { recorded: true, provider: 'mock', model: 'mock-chat', prompt_tokens: 0,
        completion_tokens: 0, total_tokens: 0, requests: 30, offline: true } },
    survey: demoSurveyFor(lang), sample_count: 30,
    analysis: { ...analysis, conclusions }, conclusions,
    wjx_limits: { columns: 6, rows: 30, free_max_cols: 20, max_rows_per_file: 10000,
      cols_over_free_limit: false, rows_over_limit: false, split_files: 1, warnings: [] },
    source: 'synthetic' };
}
