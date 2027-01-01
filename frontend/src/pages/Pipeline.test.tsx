import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
vi.mock('../components/Chart', () => ({ default: ({ title }: any) => <div>{title}</div> }));
import Pipeline from './Pipeline';
import ReportView from '../components/ReportView';
import { useAppStore } from '../stores/appStore';
import { demoReportFor } from '../utils/mock';

function renderPipeline(path = '/pipeline') {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/pipeline" element={<Pipeline />} />
          <Route path="/pipeline/:taskId" element={<Pipeline />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => { localStorage.clear(); useAppStore.setState({ lang: 'zh', demoMode: true }); });
afterEach(() => { useAppStore.setState({ lang: 'zh', demoMode: false }); });

describe('one-stop pipeline page', () => {
  it('shows four steps and existing-task report entry', async () => {
    renderPipeline();
    expect(screen.getByText('一站式流水线')).toBeTruthy();
    expect(screen.getAllByText(/1\. 选问卷/).length).toBeGreaterThan(0);
    expect(screen.getByText(/已有任务直接出报告/)).toBeTruthy();
    await screen.findByRole('button', { name: /一键生成报告/ });
  });

  it('existing task one-click report renders same page', async () => {
    renderPipeline();
    const btn = await screen.findByRole('button', { name: /一键生成报告/ });
    fireEvent.click(btn);
    await waitFor(() => expect(screen.getByText('自动结论')).toBeTruthy());
    expect(screen.getByText("Cronbach's α")).toBeTruthy();
    expect(screen.getByText('0.823')).toBeTruthy();
    expect(screen.getByRole('button', { name: /报告 PDF/ })).toBeTruthy();
    expect(screen.getByRole('button', { name: /问卷星 Excel 导入答卷/ })).toBeTruthy();
    expect(screen.getByText(/免费版≤20列/)).toBeTruthy();
  });

  it('route taskId auto-loads report', async () => {
    renderPipeline('/pipeline/demo-task-2');
    await waitFor(() => expect(screen.getByText('自动结论')).toBeTruthy());
  });
});

describe('ReportView wjx warnings', () => {
  it('shows free-plan column limit warning for 25-question survey', () => {
    const report: any = demoReportFor('zh');
    report.wjx_limits = {
      columns: 26, rows: 100, free_max_cols: 20, max_rows_per_file: 10000,
      cols_over_free_limit: true, rows_over_limit: false, split_files: 1,
      warnings: ['共 26 列，超过问卷星免费版 20 列上限，免费版导不进去；按列拆分会破坏答卷完整性，不建议——请升级问卷星版本。'],
    };
    report.sample_count = 100;
    render(
      <QueryClientProvider client={new QueryClient()}>
        <ReportView report={report} />
      </QueryClientProvider>,
    );
    expect(screen.getByText(/当前 26 列 \/ 100 行/)).toBeTruthy();
    expect(screen.getByText(/免费版导不进去/)).toBeTruthy();
    expect(screen.getByText(/破坏答卷完整性/)).toBeTruthy();
  });
});
