import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import Wizard from './Wizard';
import { useAppStore } from '../stores/appStore';
import { demoSurveyFor } from '../utils/mock';

function renderWizard() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter><Wizard /></MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => { localStorage.clear(); useAppStore.setState({ lang: 'zh', demoMode: true }); });
afterEach(() => { useAppStore.setState({ lang: 'zh', demoMode: false }); vi.restoreAllMocks(); });

describe('wizard select existing survey', () => {
  it('shows existing surveys first and picking one enters structure confirmation', async () => {
    renderWizard();
    // Default tab is existing surveys; demo mode lists the demo survey.
    const demo = demoSurveyFor('zh');
    expect(await screen.findByText(demo.title)).toBeTruthy();
    expect(screen.getByRole('tab', { name: '选择已有问卷' }).getAttribute('aria-selected')).toBe('true');
    fireEvent.click(screen.getByRole('button', { name: '使用这份问卷' }));
    // Step 2 (structure confirmation) shows the survey title and questions.
    await waitFor(() => expect(screen.getByDisplayValue(demo.questions[0].title)).toBeTruthy());
  });

  it('empty list prompts to import first', async () => {
    useAppStore.setState({ demoMode: false });
    vi.stubGlobal('fetch', vi.fn(async (url: string) => ({
      ok: true,
      text: async () => JSON.stringify(
        String(url).includes('/surveys')
          ? { data: { items: [], total: 0 }, error: null }
          : { data: [], error: null },
      ),
    })));
    renderWizard();
    expect(await screen.findByText(/还没有已导入的问卷/)).toBeTruthy();
  });
});
