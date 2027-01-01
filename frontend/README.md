# SurveyFlow AI Frontend

React + TypeScript + Vite + Tailwind CSS。中文默认 / English 可切换，深浅色，左侧可收起导航 + 顶部工具栏，直接进入工作台（无营销首页）。

## 运行
```bash
npm install   # 规范包管理器为 pnpm（packageManager 已声明），当前环境 pnpm 不在 PATH，本地用 npm 验证
npm run dev   # http://localhost:3000 ，/api 代理到 http://127.0.0.1:8000
npm run build && npm run preview
npm run test  # Vitest
```
环境变量见 `.env.example`（`VITE_API_BASE` 默认 `/api/v1`）。

## 硬边界实现
- 合成数据标识常驻：顶部横幅、数据表来源徽标、页脚声明。
- API Key 只在表单内存 state 中、提交后端即弃；列表仅显示后端返回的脱敏值；localStorage 只存语言/主题/导航偏好，绝不存 Key。
- 后端未启动时明确报错并提供「演示数据模式」入口；演示数据为本地 Mock 并显著标注，不假装联调成功。
- 图标全部 lucide-react，无 Emoji 功能图标。

## 组件说明
shadcn/ui 风格的 Button/Card/Input/Select/Dialog/Table/Tabs/Badge/Progress 在 `src/components/ui.tsx` 本地实现（未引入完整 shadcn 脚手架与 Radix，以保持依赖轻量；API 风格与 shadcn 一致，后续可平滑替换）。

## 结构
`src/{api,components,features,layouts,pages,hooks,stores,schemas,routes,styles,types,utils}`（features/hooks/routes 按需预留，路由集中在 `src/App.tsx`）。
API 客户端 `src/api/client.ts` 兼容 `{data:...}` 与直接对象、列表 `[]/items/results`、字段别名容错。
