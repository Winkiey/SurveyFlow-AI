# LLM 接入（LLM）

Provider：openai / deepseek / anthropic / gemini / qwen / ollama / openrouter / openai_compatible / mock。全部 BYOK；无 Key 用 Mock（确定性伪随机+模板主观题，种子可复现）。

base_url 检索值（UNVERIFIED，接入时查官方文档实测）：OpenAI https://api.openai.com/v1；DeepSeek https://api.deepseek.com；Qwen https://dashscope.aliyuncs.com/compatible-mode/v1；Gemini 兼容层 https://generativelanguage.googleapis.com/v1beta/openai/；OpenRouter https://openrouter.ai/api/v1；Ollama http://localhost:11434/v1（占位 key）；Anthropic 走原生 Messages API。

结构化输出分级：strict json_schema → json_object + 强校验 → 文本解析修复；统一 Schema 用最小公分母子集（根 object、全 required、nullable 可选、additionalProperties:false、enum/anyOf）。每级过 Pydantic 校验，有限重试，记录失败原因。客观/主观可分模型；逐样本独立上下文；用量与耗时逐样本记录；Key 不入日志。

能力矩阵（strict/json_mode/tool_call/reasoning 回传）在实测前全部标 UNVERIFIED，见 RESEARCH §5–6。
