---
stories:
  - us-fc-pilot-zhengxin
---
# Proposal: component-library-pilot-zhengxin —— 政心 web 首个非 paas 组件库试点

## Stories

- us-fc-pilot-zhengxin（蓝图 product-blueprints/facet-components.yaml，跨仓 links.repos=[fd-zhengxin]）

## Why

`@finddatatechnology/facet-components@1.1.1` 与 `@finddatatechnology/facet-tokens@1.0.1` 已通过 npm 发布链路进入公开仓，
但 `docs/component-library-adoption.json` 里 3 个 pilot（fd-wanxing、fd-lex、fd-zhengxin）仍都停在「本地 @ds/atoms 转发层」，
没有一个非 paas 系统验证「npm 安装 + token 桥 + 哨兵页 + 旧原语冻结核查」这套接入路径。

政心 web 是三者中体量最小、最干净的候选：21 个 tsx/jsx、13 个 `components/ui` 转发文件、0 处硬编码颜色，
已有 vitest 测试与 `index.css` 的 DS tokens 导入（2026-12-25 在 `ds/atoms-observe` 实测）。
用它做首个 pilot，可以把接入成本压到可审查的范围，并把可复制的步骤留给后两个 pilot。

## What Changes

- `web/package.json` 与 `web/package-lock.json` 增加 `@finddatatechnology/facet-components@^1.1.1`、`@finddatatechnology/facet-tokens@^1.0.1`。
- `web/src/main.tsx` 引入 `@finddatatechnology/facet-components/styles.css`；`web/src/index.css` 在本地 `@theme` 之前引入
  `@finddatatechnology/facet-tokens/tokens.css`，并保留现有 pine / paper / night 品牌值作为语义覆写。
- 新增 `/sentinel/facet-components` 哨兵页面与 `web/src/pages/sentinel-facet-components.test.tsx`；哨兵不进入主导航，
  仅在开发或显式访问路径可达。
- `web/src/pages/Workbench.tsx` 的 loading / error / noClaims 三态改用 `@finddatatechnology/facet-components/ui-states`
  的 `LoadingState` / `ErrorState` / `EmptyState`，作为首个真实页面迁移。
- 在 `openspec/changes/component-library-pilot-zhengxin/notes/` 记录旧原语去向、设计 lint 冻结核查命令与回滚方式。
- Non-goals：不迁移保留原语（button/input/select/checkbox/file-input 等 `keep` 项）；不删除 `@ds/atoms` 依赖；
  不改 Workbench 与 Landin/Mine/Admin 的业务逻辑；不在本 change 里把 `docs/component-library-adoption.json` 的 `pilot` 改成 `adopted`
  （升级留给验收后的收口轮）。
