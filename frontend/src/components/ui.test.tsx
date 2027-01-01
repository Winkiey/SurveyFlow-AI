import { describe, it, expect, afterEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import { Alert, Steps, SyntheticBanner, Progress } from './ui';
import { useAppStore } from '../stores/appStore';
describe('synthetic labeling',()=>{
  afterEach(()=>useAppStore.setState({demoMode:false,lang:'zh'}));
  it('always shows synthetic data notice',()=>{render(<SyntheticBanner/>);expect(screen.getByText(/合成数据/)).toBeTruthy();});
  it('demo mode is loudly distinguished with exit',()=>{
    useAppStore.setState({demoMode:true});
    render(<SyntheticBanner/>);
    expect(screen.getByText(/演示模式：看到的是本地假数据/)).toBeTruthy();
    expect(screen.getByRole('button',{name:'退出演示'})).toBeTruthy();
  });
  it('progress exposes aria value',()=>{render(<Progress value={0.63}/>);expect(screen.getByRole('progressbar').getAttribute('aria-valuenow')).toBe('63');});
  it('steps mark current and strip number prefix',()=>{
    render(<Steps labels={['1. 选问卷','2. 配置','3. 生成','4. 报告']} current={2}/>);
    expect(screen.getByText('配置').closest('li')?.getAttribute('aria-current')).toBe('step');
    expect(screen.getByText('选问卷')).toBeTruthy();
  });
  it('alert renders unified warning',()=>{
    render(<Alert tone="warn">列数超限</Alert>);
    expect(screen.getByRole('alert').textContent).toContain('列数超限');
  });
});
