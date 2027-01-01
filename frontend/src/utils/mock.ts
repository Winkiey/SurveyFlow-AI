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
  return {
    reliability: { dimensions: [{ name: p('学习投入', 'Engagement'), alpha: 0.842, items: 3 }, { name: p('满意度', 'Satisfaction'), alpha: 0.781, items: 2 }], overall_alpha: 0.823 },
    descriptive: {
      items: [{ name: 'q1', mean: 3.86, sd: 0.74 }, { name: 'q2', mean: 2.91, sd: 0.88 }, { name: 'q4', mean: 7.42, sd: 1.36 }],
      distribution: [1, 2, 3, 4, 5].map((v, i) => ({ name: p(`${v}分`, `${v} pt`), value: [12, 28, 64, 71, 25][i] })),
    },
    correlation: { labels: ['q1', 'q2', 'q3', 'q4'], matrix: [[1, -0.52, 0.41, 0.58], [-0.52, 1, -0.33, -0.47], [0.41, -0.33, 1, 0.36], [0.58, -0.47, 0.36, 1]] },
    factor: { kmo: 0.812, bartlett_chi2: 486.2, bartlett_p: 0.0001, eigenvalues: [3.42, 1.18, 0.72, 0.41, 0.27], citc: [{ name: 'q1', value: 0.61 }, { name: 'q2', value: 0.55 }, { name: 'q3', value: 0.48 }, { name: 'q4', value: 0.66 }] },
  };
}
