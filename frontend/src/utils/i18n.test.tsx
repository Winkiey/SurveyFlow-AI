import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { dict, translate, statusLabel, type I18nKey } from './i18n';
import { useAppStore } from '../stores/appStore';
import { demoSurveyFor, demoTasksFor, demoModelsFor, demoSamplesFor, demoLogsFor, demoAnalysisFor } from './mock';
import { QUESTION_TYPE_LABELS } from '../types';
import AppLayout from '../layouts/AppLayout';

const CJK = /[\u4e00-\u9fff]/;
// Language names are shown in their native script by convention.
const NATIVE_NAME_KEYS = new Set<I18nKey>(['langNameZh']);
const placeholders = (s: string) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();

beforeEach(() => { localStorage.clear(); useAppStore.setState({ lang: 'zh', demoMode: false }); });
afterEach(() => { useAppStore.setState({ lang: 'zh', demoMode: false }); });

describe('i18n dictionary completeness', () => {
  it('every key has non-empty zh and en text (no missing translations)', () => {
    const keys = Object.keys(dict) as I18nKey[];
    expect(keys.length).toBeGreaterThan(200);
    for (const k of keys) {
      expect(dict[k].zh.trim(), `zh missing for ${k}`).not.toBe('');
      expect(dict[k].en.trim(), `en missing for ${k}`).not.toBe('');
    }
  });
  it('en text contains no hardcoded Chinese (except native language name)', () => {
    for (const k of Object.keys(dict) as I18nKey[]) {
      if (NATIVE_NAME_KEYS.has(k)) continue;
      expect(CJK.test(dict[k].en), `en text for ${k} contains Chinese: ${dict[k].en}`).toBe(false);
    }
  });
  it('zh and en use the same template placeholders per key', () => {
    for (const k of Object.keys(dict) as I18nKey[]) {
      expect(placeholders(dict[k].en), `placeholder mismatch for ${k}`).toEqual(placeholders(dict[k].zh));
    }
  });
  it('question type labels are fully bilingual', () => {
    for (const [type, label] of Object.entries(QUESTION_TYPE_LABELS)) {
      expect(label.zh.trim(), type).not.toBe('');
      expect(CJK.test(label.en), type).toBe(false);
    }
  });
});

describe('translate', () => {
  it('interpolates template params in both languages', () => {
    expect(translate('zh', 'pageInfo', { page: 2, total: 35 })).toContain('2');
    expect(translate('en', 'pageInfo', { page: 2, total: 35 })).toBe('Page 2 · 35 items');
    expect(translate('en', 'questionCount', { count: 5 })).toBe('5 question(s)');
  });
  it('key copy exists in both languages', () => {
    expect(translate('zh', 'synthetic')).toContain('合成数据');
    expect(translate('en', 'synthetic')).toContain('Synthetic data');
    expect(translate('en', 'dashboard')).toBe('Dashboard');
    expect(translate('en', 'stepImport')).toBe('Import survey');
    expect(translate('en', 'backendRequestFailed')).toContain('Backend request failed');
  });
  it('status labels localize and unknown statuses pass through', () => {
    expect(statusLabel('zh', 'RUNNING')).toBe('运行中');
    expect(statusLabel('en', 'RUNNING')).toBe('Running');
    expect(statusLabel('en', 'WHATEVER')).toBe('WHATEVER');
  });
});

describe('demo data language', () => {
  it('EN demo content has no Chinese; ZH demo content does', () => {
    const en = JSON.stringify([demoSurveyFor('en'), demoTasksFor('en'), demoModelsFor('en'), demoSamplesFor('en'), demoLogsFor('en'), demoAnalysisFor('en')]);
    expect(CJK.test(en)).toBe(false);
    const zh = JSON.stringify([demoSurveyFor('zh'), demoTasksFor('zh'), demoLogsFor('zh')]);
    expect(CJK.test(zh)).toBe(true);
  });
});

describe('language switching + persistence', () => {
  it('EN switch button in the layout switches UI language and persists only prefs', () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <AppLayout />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    // zh-CN is the default; core nav is the slimmed 5 entries, legacy pages folded
    expect(screen.getAllByText('一站式流水线').length).toBeGreaterThan(0);
    expect(screen.getAllByText('我的问卷').length).toBeGreaterThan(0);
    expect(screen.queryByText('工作台')).toBeNull();
    fireEvent.click(screen.getByLabelText('切换语言'));
    expect(useAppStore.getState().lang).toBe('en');
    expect(screen.getAllByText('One-stop Pipeline').length).toBeGreaterThan(0);
    expect(screen.getAllByText('My surveys').length).toBeGreaterThan(0);
    expect(screen.queryByText('一站式流水线')).toBeNull();
    // persisted to localStorage: language preference only, never any API key
    const raw = localStorage.getItem('surveyflow-prefs') ?? '';
    const saved = JSON.parse(raw);
    expect(saved.state.lang).toBe('en');
    expect(raw.toLowerCase()).not.toContain('api_key');
    expect(raw.toLowerCase()).not.toContain('apikey');
    expect(Object.keys(saved.state).sort()).toEqual(['collapsed', 'lang', 'theme']);
    // switch back
    fireEvent.click(screen.getByLabelText('Switch language'));
    expect(useAppStore.getState().lang).toBe('zh');
    expect(screen.getAllByText('一站式流水线').length).toBeGreaterThan(0);
  });
});
