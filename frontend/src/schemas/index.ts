import { z } from 'zod';
export const modelSchema=z.object({name:z.string().min(1),provider:z.string().min(1),model:z.string().min(1),base_url:z.string().url().optional().or(z.literal('')),temperature:z.number().min(0).max(2).optional()});
export const taskConfigSchema=z.object({sample_count:z.number().int().min(1).max(100000),concurrency:z.number().int().min(1).max(64),seed:z.number().int().optional(),max_cost_usd:z.number().positive().optional()});
