import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import Analysis from './Analysis';
import { useAppStore } from '../stores/appStore';
import { tokenLabel } from '../utils/usage';

function renderAnalysis() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter><Analysis /></MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => { localStorage.clear(); useAppStore.setState({ lang: 'zh', demoMode: true }); });
afterEach(() => { useAppStore.setState({ lang: 'zh', demoMode: false }); });

describe('analysis page', () => {
  it('dimensions/reverse default empty and reliability shows metric cards', async () => {
    renderAnalysis();
    const dims = await screen.findByPlaceholderText(/留空 = 自动识别/);
    expect((dims as HTMLInputElement).value).toBe('');
    const reverse = screen.getByPlaceholderText(/留空 = 无反向题/);
    expect((reverse as HTMLInputElement).value).toBe('');
    // 默认数据源为已完成任务
    expect(screen.getByRole('button', { name: /已完成任务/ })).toBeTruthy();
    await screen.findAllByText(/条样本/);
    fireEvent.click(screen.getAllByRole('button', { name: '信度' })[0]);
    await waitFor(() => expect(screen.getByText("Cronbach's α")).toBeTruthy());
    expect(screen.getByText('0.823')).toBeTruthy();
    expect(screen.getByText(/q1, q2, q3, q4, q5/)).toBeTruthy();
  });
});

describe('tokenLabel', () => {
  it('unrecorded / mock offline / real usage', () => {
    expect(tokenLabel('zh', { total_tokens: null, usage: { recorded: false } })).toBe('未记录');
    expect(tokenLabel('zh', { total_tokens: 0, usage: { recorded: true, offline: true } })).toContain('Mock 离线');
    expect(tokenLabel('zh', { total_tokens: 123456, usage: { recorded: true, offline: false } })).toBe('123,456');
  });
});
