import { describe, it, expect } from 'vitest';
import { unwrap, asList, maskKey, fmtPct } from './format';
describe('api response tolerance',()=>{
  it('unwraps {data} and passes through plain objects',()=>{expect(unwrap({data:{a:1}})).toEqual({a:1});expect(unwrap({a:1})).toEqual({a:1});});
  it('asList handles array/items/results',()=>{expect(asList([1,2])).toEqual([1,2]);expect(asList({data:{items:[3]}})).toEqual([3]);expect(asList({results:[4]})).toEqual([4]);expect(asList(null)).toEqual([]);});
});
describe('masking & percent',()=>{
  it('masks keys',()=>{expect(maskKey('sk-1234567890abcd')).not.toContain('1234567890');expect(maskKey(undefined)).toBe('未配置');});
  it('formats progress both 0-1 and 0-100',()=>{expect(fmtPct(0.5)).toBe('50.0%');expect(fmtPct(50)).toBe('50.0%');});
});
