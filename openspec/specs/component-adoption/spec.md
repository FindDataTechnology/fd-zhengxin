# component-adoption Specification

## Purpose
TBD - created by archiving change component-library-pilot-zhengxin. Update Purpose after archive.

## Requirements

### Requirement: 政心 web 试点安装并桥接 facet-components 与 facet-tokens

`fd-zhengxin/web` MUST 依赖公开 npm 包 `@finddatatechnology/facet-components@^1.1.1` 与 `@finddatatechnology/facet-tokens@^1.0.1`；
`web/src/index.css` MUST 在本地 `@theme` 之前导入 `@finddatatechnology/facet-tokens/tokens.css`，并保留现有政心品牌色作为语义覆写。

#### Scenario: 依赖与构建通过

- **WHEN** 在 `fd-zhengxin` 仓根执行 `npm --prefix web run build`
- **THEN** 退出 0；`web/package.json` 同时包含两个 `@finddatatechnology` 依赖；`web/src/index.css` 含 `facet-tokens/tokens.css` 导入

### Requirement: 政心 web 提供 facet-components 哨兵

`fd-zhengxin/web` MUST 提供 `/sentinel/facet-components` 路由与对应 vitest 测试，哨兵 MUST 从 `@finddatatechnology/facet-components/ui-states` 渲染
`LoadingState`、`EmptyState`、`ErrorState`，且不进入主导航。

#### Scenario: 哨兵测试通过

- **WHEN** 执行 `npm --prefix web test -- src/pages/sentinel-facet-components.test.tsx`
- **THEN** 退出 0，测试断言三类状态原语均能在哨兵页面渲染

### Requirement: 政心 Workbench 三态迁移到 facet-components

`fd-zhengxin/web/src/pages/Workbench.tsx` 的 loading / error / noClaims 三态 MUST 使用 `LoadingState` / `ErrorState` / `EmptyState`，
保留现有 `Button` / `Input` / `FileInput` 本地原语与业务 API 不变。

#### Scenario: 工作台构建与测试通过

- **WHEN** 执行 `npm --prefix web run build` 与 `npm --prefix web test`
- **THEN** 全部退出 0；`Workbench.tsx` 从 `@finddatatechnology/facet-components/ui-states` 导入并渲染三类状态组件
