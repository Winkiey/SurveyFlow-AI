import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { SyntheticBanner, Progress } from './ui';
describe('synthetic labeling',()=>{
  it('always shows synthetic data notice',()=>{render(<SyntheticBanner/>);expect(screen.getByText(/合成数据/)).toBeTruthy();});
  it('progress exposes aria value',()=>{render(<Progress value={0.63}/>);expect(screen.getByRole('progressbar').getAttribute('aria-valuenow')).toBe('63');});
});
