# Tasks: component-library-pilot-zhengxin

## 1. 接入与页面迁移

- [ ] 1.1 依赖与样式入口：`web/package.json` / `web/package-lock.json` 增加 `@finddatatechnology/facet-components@^1.1.1` 与
      `@finddatatechnology/facet-tokens@^1.0.1`；`web/src/main.tsx` 先 import `@finddatatechnology/facet-components/styles.css` 再 import `./index.css`；
      `web/src/index.css` 在 `@theme` 前 `@import "@finddatatechnology/facet-tokens/tokens.css"`，并补语义覆写映射到现有 paper/ink/pine 配色。
      验证：`npm --prefix web run build` 绿。
- [ ] 1.2 哨兵：新增 `web/src/pages/SentinelFacetComponents.tsx` 与 `web/src/pages/sentinel-facet-components.test.tsx`，
      `App.tsx` 注册 `/sentinel/facet-components`（不进主导航）；测试用 `renderToString` 断言 `LoadingState` / `EmptyState` / `ErrorState` 均渲染。
      验证：`npm --prefix web test -- src/pages/sentinel-facet-components.test.tsx` 绿、`npm --prefix web run build` 绿。
- [ ] 1.3 真实页面：`web/src/pages/Workbench.tsx` 的 loading/error/noClaims 三态改用 `LoadingState` / `ErrorState` / `EmptyState`；
      保留 Button/Input/FileInput 与 API；同步 `notes/pilot-audit.md` 记录旧原语去向与 design-lint 冻结核查方式。
      验证：`npm --prefix web run build` 与 `npm --prefix web test` 全绿。

## 2. 审核

- [ ] 2.1 review：逐条核对本 change 的 spec 场景、依赖/锁文件改动、主题桥顺序、哨兵未进主导航、Workbench 未改动业务语义。
## 3. 验证

- [ ] 3.1 verify：独立复跑 `npm --prefix web run build`、`npm --prefix web test`、`openspec validate component-library-pilot-zhengxin --strict`，留真实输出。
