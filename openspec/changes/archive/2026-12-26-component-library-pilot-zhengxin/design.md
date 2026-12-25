# Design: component-library-pilot-zhengxin

## 背景与选型

- `fd-wanxing/wanxing-web`：43 tsx，13 个 ui，5 处 chat-kit import，2 处硬编码颜色，且工作区有未提交改动（2026-12-25 实测）。
- `fd-lex/web`：55 tsx，13 个 ui，5 处硬编码颜色。
- `fd-zhengxin/web`：21 tsx，13 个 ui，1 处 chat-kit import，0 处硬编码颜色，已有 vitest（API client / entries / JudgmentCard），
  且 `src/index.css` 已导入 `../../../.ds-tooling/ds/atoms/tokens.css`。

结论：选 `fd-zhengxin/web` 做首个 pilot，变更面小且可回滚。

## D1 依赖与样式入口

按 `packages/facet-components/docs/consumption/react-vite-tailwind-4.md`：

1. 安装 `@finddatatechnology/facet-components@^1.1.1` 与 `@finddatatechnology/facet-tokens@^1.0.1`（npm 公开包）。
2. `web/src/main.tsx` 在 `./index.css` 之前 `import "@finddatatechnology/facet-components/styles.css"`。
3. `web/src/index.css` 在 `@import "tailwindcss"` 之后、`@theme` 之前 `@import "@finddatatechnology/facet-tokens/tokens.css"`。
   现有 `@theme` 的 `--color-paper/mist/night/ink/pine...` 保持不动；另加一组语义覆写，把
   `--background` / `--foreground` / `--card` / `--border` / `--primary` / `--primary-foreground` 映射到政心现有色值
   （`--color-paper`、`--color-ink`、`--color-line`、`--color-pine` 等），确保新库组件在书斋世界配色下不露默认蓝。
4. 不删除 `.ds-tooling` 导入与 `@ds/atoms` 根依赖；`@ds/atoms` 仍服务未迁移的 Form 控件。

## D2 主题桥的验证

- `web/src/index.css` 里 `facet-tokens` 必须在 `@theme` 之前导入（后出现的 `@theme` 值覆盖默认 token）。
- 构建产物不手写颜色字面量：本仓 `0` 处硬编码已有基线，保持为 `0`；设计 lint 归 paas 仓 `scripts/design-lint.mjs`，
  对政心只做人工 + grep 冻结核查（本仓尚无设计 lint CI，列入 notes 的后续项）。

## D3 哨兵页

- 路由：`/sentinel/facet-components`，在 `App.tsx` 的 `<Routes>` 里注册；不添加到顶部导航。
- 内容：`LoadingState`（列表/表格形态）、`EmptyState`（带标题与说明）、`ErrorState`（带重试占位），
  覆盖新库 `ui-states` 三类核心导出；同时渲染一个 DataTable 或简单列表结构不强制（本轮以状态原语为主）。
- 测试：用 `react-dom/server` 的 `renderToString`（与现有 `entries.test.tsx` 同法，不引入 jsdom），
  断言哨兵输出包含 `LoadingState` 的 `data-testid` 或可读文案、`EmptyState` 标题、`ErrorState` 消息；退出 0。
- 禁止把哨兵链接放进主导航或对外页面。

## D4 真实页面迁移（Workbench 三态）

- 现状：`Workbench.tsx` 用 `<p>` 手写 loading、error/unavailable、noClaims 三态。
- 迁移：
  - `result?.status === "loading"` → `<LoadingState type="table" rows={3} label={t("workbench.loading")} />`
  - `result?.status === "unavailable" || result?.status === "error"` → `<ErrorState message={result.message} retryable={false} />`
  - `data.claims.length === 0` → `<EmptyState size="sm" title={t("workbench.noClaims")} />`
- 保留原 `Button` / `Input` / `FileInput`（`keep` 原语）不动；不改后端 API 与 i18n key。
- 验收：`npm --prefix web run build`、`npm --prefix web test` 全绿；测试 `entries.test.tsx` 仍能渲染 Workbench。

## D5 回滚

- 单 commit 回滚即可：删除哨兵文件与路由、撤回 `Workbench.tsx` 三态替换、移除两个依赖与 CSS 两行 import。
- 不涉及数据库、后端或 `@ds/atoms` 共享工具链，回滚无迁移成本。
