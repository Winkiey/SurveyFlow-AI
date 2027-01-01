import type { Task } from '../types';
import { translate, type Lang } from './i18n';
import { fmtNum } from './format';

/** Token 用量文案：无记录显示「未记录」不编造 0；Mock 显示 0 并标离线不计费。 */
export function tokenLabel(lang: Lang, task: Pick<Task, 'total_tokens' | 'usage'>): string {
  if (task.usage && !task.usage.recorded) return translate(lang, 'usageNotRecorded');
  if (task.usage?.offline) return translate(lang, 'usageOfflineMock');
  if (task.total_tokens == null) return translate(lang, 'usageNotRecorded');
  return fmtNum(task.total_tokens);
}
