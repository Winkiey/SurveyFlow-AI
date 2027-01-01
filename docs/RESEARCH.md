# SurveyFlow AI 调研报告（RESEARCH）

> 调研日期：2027-01-01（北京时间）。方法：`browser.search` 共 8 个主题真实检索，下文 URL 均逐字取自检索结果的 Full URLs 列表；未打开页面全文核对的条目标 `UNVERIFIED`，不编造能力。无真实 API Key 的供应商能力一律标 `UNVERIFIED`，待实测后更新。
> 本地环境实测：Python 3.12.3、Node v24.22.1、npm 10.9.4；`uv` / `pnpm` / `docker` 不在 PATH（`which` 无输出），故文件按 uv/pnpm/Docker 规范写、标注未验证，本地以 pip venv + npm 替代。

## 1. GitHub 开源问卷解析 / 自动化项目

| 项目 | 检索到的事实 | 借鉴 | 许可证 |
|---|---|---|---|
| SurveyController（hungryM0） | 图形化问卷自动化，面向问卷星（WJX）与腾讯问卷；三包边界：GUI Shell / Shared Core / Networking（Playwright），平台 Provider 分离 DOM 解析；支持选项权重、多线程、AI 生成主观题。来源为 DeepWiki 二手页，未核对原仓库，`UNVERIFIED` | 平台 Adapter 与核心分离、权重配置、主观题 AI 生成 | 未核对 `UNVERIFIED`，不复制代码 |
| persona-panel-builder（Sleepy2608） | Agent Skill：先扫描 Google Form 全部页面/分节/矩阵行再生成；persona 面板、CSV/JSON/多 sheet Excel 导出；可选逐个填 Google Form，遇验证码/登录停止 | 「先全量扫描解析、后生成」、遇验证码即停、导出多 sheet | MIT（检索结果标注） |
| form-autopilot / formpilot（Astitva183） | 解析 Google Form 内嵌 `FB_PUBLIC_LOAD_DATA_` 结构（页/题/选项/规则/分支）；随机/数据文件/AI/OpenAI-compatible（OpenAI/Gemini/Groq/OpenRouter/DeepSeek/Ollama）四种答案来源；提交前校验、dry-run、预填链接；需登录时才用 Playwright | 结构化内嵌数据优先于 DOM 猜测、dry-run 预览、提交前校验 | MIT（检索结果标注） |
| FormPilot（shivamgoyal03） | Markdown 驱动 + Playwright MCP + Azure OpenAI 填表，模糊匹配下拉项，snapshot 错误恢复 | 字段模糊匹配仅作兜底、快照恢复 | 未核对 `UNVERIFIED` |

来源：
- https://deepwiki.com/hungryM0/SurveyController
- https://github.com/Sleepy2608/persona-panel-builder
- https://github.com/Astitva183/form-autopilot
- https://shivamgoyal03.github.io/projects/innovation/formpilot/

结论：SurveyFlow 采用「解析为统一 Survey Schema → 用户确认 → 生成 → 校验 → 统计/导出」，Adapter 只负责把外部格式转成 Schema；授权测试提交必须是显式、可 dry-run、遇验证码停止的可选能力，默认不提交。

## 2. LLM 合成调查工具（synthetic respondents）

- **althing**：CLI-first / local-first / BYOK，persona 与 instrument 用 YAML，支持 MCP（`pip install althing[mcp]`，12 个工具），报告强制带 synthetic banner（「AI personas 生成、不得引用为真实用户研究」），MIT。直接借鉴：合成标识强制水印、YAML 配置、CLI+MCP 共用核心。来源：https://althing.dev/
- **synthcheck**（R 包，GPL-3）：用 LLM 生成合成受访者并与真实数据做 authenticity benchmark；自带 mock provider 无 Key 可试；明确「不证明合成数据可替代实地测试」「LLM 回答比真人更整齐（tidier）」。借鉴：Mock Provider、信效度只报告不粉饰。来源：https://okanbulut-synthcheck.share.connect.posit.cloud/
- **Anamnesis / Anthology**（arXiv 论文）：backstory 条件化模拟、人口学可控重采样、两级解析（先 structured output，失败再用 parser LLM 抽取）；商业竞品 Synthetic Users / Expected Parrot / Artificial Societies 方法不透明。借鉴：persona 叙事条件化（可选高级模式）、结构化输出失败的降级解析。来源：https://arxiv.org/pdf/2607.10628v2.pdf 、https://sapiensq.com/research/posts/anamnesis-2026
- **synthetic-consumer-research**（Agent Skill）：每 persona 独立 LLM 调用避免互相抄答案；SSR（Semantic Similarity Rating）把开放回答转 1–5 概率分布。借鉴：逐样本独立调用/上下文隔离。来源：https://www.vibeindex.ai/marketplaces/AryamanSi17/synthetic-consumer-research

共识边界（与本项目硬边界一致）：合成数据必须标识、不能冒充真实受访者、不能替代真实调研；本项目进一步禁止为信效度篡改/筛选数据。

## 3. 问卷星官方开放接口

检索到问卷星官方帮助中心页面，结论如下（均为官方页摘要，未登录实测，接口细节 `UNVERIFIED`）：

- 官方 API 总览页称：接口**仅对旗舰版提供**，包括自定义链接参数 API、数据推送 API、答卷提交后跳转获取数据、SSO 子账户、SSO 用户体系、代理商 API。来源：https://www.wjx.cn/help/help.aspx?helpid=333
- 数据推送 API（旗舰版）：答卷提交后以 JSON POST 到用户指定 URL，签名 `sign=sha1(activity+index+推送密钥)`，推送密钥需联系旗舰版客服获取；题目选项文本对应关系见开放平台文档。来源：https://www.wjx.cn/help/help.aspx?helpid=407&h=1
- 本地部署方案页称开放接口还包括问卷接口（内容/列表/设置获取、创建、修改）与答卷接口（提交、查询、下载等），文档在 openapi.wjx.cn。来源：https://us.wjx.cn/help/help.aspx?helpid=949
- SSO 用户体系接口仅限旗舰版，签名 sha1/sm3。来源：https://www.wjx.cn/help/help.aspx?helpid=472

**未验证项（明说）**：开放平台（openapi.wjx.cn）文档需登录/权限，本次未打开核对；免费版是否有可用的问卷结构读取 API、预览页结构是否稳定、接口配额与鉴权细节，全部 `UNVERIFIED`。因此 SurveyFlow 的问卷星路径设计为：优先「用户授权的预览/填写页 HTML 导入 + Playwright 只读解析」，官方 API 作为可选 Adapter（用户自备旗舰版凭证），不承诺免费版 API 能力，不绕过登录/验证码/反滥用。第三方博客对套餐与能力的描述不作为依据：https://blog.csdn.net/2601_96259506/article/details/165746790

## 4. Playwright 动态表单

官方 Locators 文档要点：Locator 是 auto-waiting 与 retry 的核心；推荐优先级 getByRole > getByLabel（表单控件）> getByPlaceholder / getByText / getByAltText / getByTitle / getByTestId；每次操作重新定位当前 DOM，天然抗重渲染。来源：https://playwright.dev/dotnet/docs/next/locators （.NET 版页面，概念与 Python 版一致；Python API 细节 `UNVERIFIED`，实现时以 Python 文档为准）。

设计落点：解析时优先读结构化内嵌数据与语义 DOM（label/role/aria），CSS/XPath 仅兜底；等待用 web-first 断言与 `wait_for_load_state`，不用固定 sleep；分页/跳题通过点击下一页后重新扫描；遇验证码/登录墙立即停止并报告，不尝试绕过。

## 5. LLM Structured Output 兼容性

多篇 2026 年末对比（第三方汇总，非官方，细节 `UNVERIFIED`，实现时逐家查官方文档并实测）：

- 三档保证：JSON mode（只保证合法 JSON，如 DeepSeek `json_object`，非 JSON 内容会被替换为空白、content 可能为空）；Schema 约束输出（OpenAI `response_format json_schema strict`、Anthropic `output_config.format`、Gemini `responseJsonSchema`）；strict 工具调用（DeepSeek 在 `/beta` base URL）。
- 共同约束：OpenAI/DeepSeek strict 要求所有字段进 `required` + `additionalProperties: false`（可选字段用 nullable）；Anthropic 要求每个 object `additionalProperties: false`、不支持递归 schema；Gemini 忽略部分关键字（如 minLength/maxLength）；`oneOf/allOf/not` 多数不支持，`anyOf` 支持但 OpenAI 不在根节点。
- 即使 strict 也必须处理 refusal、截断、空 content，并在代码里做业务校验。

来源：
- https://futurecraft.pro/blog/function-calling-structured-output/
- https://plainreference.com/articles/structured-outputs-across-llm-providers/
- https://nhimg.org/llm-tool-use-and-structured-output-compared
- https://www.requesty.ai/blog/structured-outputs-across-llm-providers-the-compatibility-mess

设计落点：统一内部 JSON Schema 采用「最小公分母子集」（object 根、全部 required、nullable 表可选、additionalProperties:false、只用 enum/anyOf）；Provider 层按能力分级降级：strict schema → JSON mode + 强校验重试 → 纯文本 + 解析修复；每级都过 Pydantic 校验，不合格重试有上限并记录。

## 6. 供应商 API 差异（OpenAI-compatible）

检索到的 base_url 与怪癖（第三方汇总，`UNVERIFIED`，接入时以各家官方文档+实测为准）：

| Provider | base_url（检索值） | 备注 |
|---|---|---|
| OpenAI | https://api.openai.com/v1 | 基准 |
| DeepSeek | https://api.deepseek.com （或 /v1） | reasoning_content 需在工具循环回传；strict 工具在 /beta |
| Qwen（DashScope） | https://dashscope.aliyuncs.com/compatible-mode/v1 ；国际 https://dashscope-intl.aliyuncs.com/compatible-mode/v1 | thinking 经 extra_body `enable_thinking`；多区域 base |
| Gemini | https://generativelanguage.googleapis.com/v1beta/openai/ | OpenAI 兼容层路径特殊；原生 API 另有 responseJsonSchema |
| OpenRouter | https://openrouter.ai/api/v1 | 建议带 HTTP-Referer / X-Title；不支持的参数会被静默丢弃 |
| Ollama | http://localhost:11434/v1 | 无 Key，但 OpenAI SDK 需非空占位 key |
| Anthropic | 原生 Messages API（非 OpenAI 兼容为主路径） | tool 用 `input_schema`，结构化输出 `output_config.format` |

来源：
- https://pypi.org/project/axor-openrouter/
- https://www.deuz-sdk.tech/docs/providers/compat
- https://www.iadecider.com/articles/protocol-compatibility-matrix-2026
- https://docs.getdeepstate.app/configuration/ai-providers/

设计落点：Provider 抽象含 base_url、auth header、extra_body、extra_headers、能力标记（strict_schema / json_mode / tool_call / reasoning 回传）；模型名不写死，由用户填写/从 `/models` 拉取（拉取能力 `UNVERIFIED`）；全部 BYOK（用户自带 Key）。

## 7. Python 心理测量 / 统计库

- **pingouin**：`pg.cronbach_alpha(data=...)` 返回 alpha 与 95% CI；**无 McDonald Omega**，需自算。来源：https://skillmd.com/skills/leonardodalinky/social-science-economics 、https://mdskill.dev/AlterLab-IEU/AlterLab-Academic-Skills/alterlab-sem-psychometrics
- **factor_analyzer**：`calculate_kmo`、`calculate_bartlett_sphericity`、`FactorAnalyzer(n_factors, rotation=...)`、`loadings_`、`get_factor_variance()`；含 ConfirmatoryFactorAnalyzer。版本要求示例 factor_analyzer>=0.5、pingouin>=0.5、semopy>=2.3（技能页标注）。
- **Omega**：由标准化载荷计算 ω=(Σλ)²/[(Σλ)²+Σ(1−λ²)]，一因子模型取 λ；semopy 也不直接返回 Omega/SRMR。
- 常规判读（仅报告、不据此改数据）：alpha ≥0.70 可接受、≥0.80 良好、≥0.95 可能题项冗余；KMO >0.60、Bartlett p<0.05 才适合 EFA；载荷 ≥0.30/0.50 解读；反向题必须先反向计分再算 alpha/EFA。来源：https://dataruk.com/en/research/thesis-stats
- 学术用例证实 pandas/numpy/scipy/factor_analyzer/pingouin 组合可完成 KMO/Bartlett/EFA（MINRES+varimax）/alpha/omega 全流程。来源：https://mdpi-res.com/d_attachment/computers/computers-15-00205/article_deploy/computers-15-00205.pdf?version=1774515667

设计落点：统计层只依赖 pandas/numpy/scipy + pingouin（alpha）+ factor_analyzer（KMO/Bartlett/EFA），Omega/CITC/描述/相关自实现并用已知数据集单测对拍；样本量不足、矩阵奇异、零方差题项时明确报错/警告，不静默产出假数。

## 8. 类似前端产品与许可证复用条件

| 产品 | 定位 | 许可证 | 对本项目 |
|---|---|---|---|
| LimeSurvey | 学术/企业自托管问卷，逻辑与配额强 | GPL v2 or later | 不复制代码（会传染 GPL）；仅借鉴功能清单 |
| Formbricks | 产品内反馈/体验调查，Docker 自托管 | AGPLv3 core，ee 文件夹单独许可，SDK MIT | 不复制 core 代码；UI 模式可参考 |
| SurveyJS Form Library | 嵌入式表单渲染库（React 等） | MIT（Creator/Dashboard/PDF 商业许可） | 唯一可考虑复用的 MIT 库，但本项目自研渲染以控题型与跳题；如引入须保留版权声明 |
| OpnForm / HeyForm / KoboToolbox | 表单构建/田野采集 | AGPL-3.0 | 不复制代码 |

来源：
- https://Formbricks.com/blog/best-open-source-survey-software
- https://siftspace.com/space/open-source-survey-software
- https://freeinsteadof.com/blog/open-source-survey-software
- https://quillforms.com/best-formbricks-alternatives/

许可证原则：本项目 MIT；只引入 MIT/Apache-2.0/BSD 等宽松许可依赖并保留声明；GPL/AGPL 代码不复制、不链接进分发物；依赖许可证在发布前逐项核对（当前 `UNVERIFIED`，见 KNOWN_ISSUES）。

## 9. MCP（CLI + MCP 共用核心）

官方 Python SDK：`mcp` 包，Python 3.11+，`uv add "mcp[cli]"`；以类型提示函数定义 tool/resource/prompt，自动生成 schema；传输 stdio / Streamable HTTP / SSE；可挂到 FastAPI/Starlette；pytest 可内存调用。协议版本演进快（2025-03-26、2025-06-18、2025-11-25、2026-07-28 等，检索结果口径），实现时锁定 SDK 版本并实测宿主兼容性，`UNVERIFIED`。stdio 模式日志必须走 stderr。来源：https://github.com/modelcontextprotocol/python-sdk 、https://py.sdk.modelcontextprotocol.io/

## 10. 主要依赖最新稳定版（检索口径，2026-12 前后）

> 下表为检索结果中的版本号，非官方逐一核对；锁定依赖前须在 PyPI/npm 实查。标 `UNVERIFIED`。

| 依赖 | 检索到的版本 | 来源 |
|---|---|---|
| Python | 3.15.3（2026-12-08）；本项目目标 3.12+，本地 3.12.3 | https://www.16idc.com/en-us/provider-category/languages-frameworks/ |
| FastAPI | 0.168.x–0.170.9（2026-12 多次发布，口径不一）`UNVERIFIED` | https://seungahhong.github.io/en/posts/2026-12-20-package-release-weekly/ 、https://risingtests.com/updates/ |
| React | 19.3（2026-09） | https://www.hackuniversity.dev/cheatsheets/startups/frontend |
| Vite | 8.4.x | 同上 |
| Tailwind CSS | 4.3.x（v4 CSS 配置，无 tailwind.config.js） | 同上 |
| TypeScript | 7.1.2 | https://seungahhong.github.io/en/posts/2026-12-20-package-release-weekly/ |
| Vitest | 5.1.2（2026-11-25） | https://www.16idc.com/en-us/provider-category/languages-frameworks/ |
| pnpm | 12.31.0（2026-12-27）`UNVERIFIED` | https://risingtests.com/updates/ |
| MCP Python SDK | v2.x（v2.3.0 口径）`UNVERIFIED` | https://www.sajithjeewantha.com/blog/model-context-protocol-mcp/ |

策略：pyproject/package.json 用兼容范围（`>=` 下限 + `<` 下一主版本）而非写死检索版本；CI 中安装后以 lockfile 为准；Tailwind v4 与 Vite 8 的配置方式与旧版差异大，前端脚手架时按官方文档实测。

## 11. 调研结论对设计的约束

1. 解析优先结构化数据、语义 DOM 兜底；解析结果必须经用户确认才进入生成。
2. 结构化输出按 Provider 能力分级降级 + Pydantic 强校验 + 有限重试；无 Key 时 Mock Provider 全流程可跑。
3. 合成标识贯穿 UI、导出、报告；统计只报告不修饰；授权提交默认关闭、dry-run 先行、遇验证码停止。
4. 问卷星官方 API 仅旗舰版且细节未验证，不作为默认路径承诺。
5. 不复用 GPL/AGPL 代码；MIT 依赖保留声明。
6. CLI/MCP/REST 共用同一核心服务层，避免三套逻辑。

## 12. 未验证清单（UNVERIFIED）

- 问卷星开放平台文档细节、免费版 API 能力、预览页 DOM 稳定性。
- 各 LLM 供应商真实 Key 下的 strict schema / JSON mode / 限流 / 计费行为。
- 上表依赖版本号与 Playwright Python API 细节、MCP 协议宿主兼容性。
- SurveyController 等项目的原仓库许可证与代码质量（未打开核对）。
- Docker / uv / pnpm 在本机不可用，相关命令与镜像未实测。
