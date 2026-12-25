# 试点审计：Workbench 三态迁移（task 1.3）

日期：2026-12-25 · change：`component-library-pilot-zhengxin` · 基线：`025889a58be0616f7715b53352179296fe36c2f8`

## 1. 旧原语去向

`web/src/pages/Workbench.tsx` 里三处手写 `<p>` 状态原语改为 `@finddatatechnology/facet-components/ui-states` 的契约组件；
文案 key、API 调用与业务分支未动。

| 旧原语（基线行号） | 去向（现 `Workbench.tsx` 行号） | 说明 |
| --- | --- | --- |
| loading：`<p className="mt-8 text-sm text-neutral-400">{t("workbench.loading")}</p>`（L96–98） | `<LoadingState type="table" rows={3} label={t("workbench.loading")} className="mt-8" />`（L98） | 骨架屏走 `role="status" aria-live="polite"`，文案仍来自 `workbench.loading` |
| unavailable / error：`<p className="mt-8 rounded border ...">{result.message}</p>`（L99–103） | `<ErrorState message={result.message} retryable={false} className="mt-8" />`（L101） | 沿用 `mapApiError` 产出的 `result.message`；无重试回调，故 `retryable={false}` |
| noClaims：`<p className="text-xs text-neutral-400">{t("workbench.noClaims")}</p>`（L142–144） | `<EmptyState size="sm" title={t("workbench.noClaims")} />`（L142） | 标题仍来自 `workbench.noClaims` |

保留不动的原语与边界（non-goals 对拍）：

- **保留（keep）**：Workbench 内联的原生 Button（模式切换 / 「理解」按钮）、Input（`ref` 输入）、FileInput（`<input type="file">` 包 label）原样保留；
  `api.impact` / `api.impactFile` / `mapApiError` / `Loadable` 类型与 i18n key 不变；Landing / Mine / Admin 未改。
- **未删**：`@ds/atoms` 依赖与 `.ds-tooling` 样式导入保留，仍服务未迁移的 Form 控件。
- **未改**：`web/src/index.css` 的 `@theme` 政心品牌色保持原值；facet 语义覆写由 1.1 负责。

## 2. design-lint 冻结核查方式

`design-lint` 归 paas 仓 `scripts/design-lint.mjs`（颜色纪律棘轮闸：hex-color / raw-rgba / tw-arbitrary-color /
named-color / side-tab-border / native-confirm / tiny-control，对照 `scripts/design-lint-baseline.json`）。
**fd-zhengxin 本仓尚无 design-lint CI**（后续项：把该脚本 + baseline 接入本仓 CI，本次不动 paas 仓）。

在接入之前，对本仓做人工 + grep 冻结核查：

```bash
# ① 颜色字面量冻结：web/src 的 tsx/ts 中 hex / rgb / hsl 字面量必须为 0（基线 0，保持 0）
grep -rnE '#[0-9a-fA-F]{3,8}\b|rgb\(|hsl\(' web/src --include='*.tsx' --include='*.ts'
# 期望：无输出，退出码 1（0 命中）

# ② 主题桥顺序：facet-tokens 必须在 @theme 之前（后出现的 @theme 值胜出）
grep -n 'facet-tokens/tokens.css\|@theme' web/src/index.css
# 期望：tokens.css 行号 < @theme 行号（当前 2 < 8）

# ③ 三态契约落地：Workbench.tsx 从 ui-states 导入并渲染三类状态
grep -nE 'facet-components/ui-states|LoadingState|ErrorState|EmptyState' web/src/pages/Workbench.tsx
```

核查结果（2026-12-25 本机实跑）：

- ① 0 命中（grep rc=1）——新增的 `LoadingState` / `ErrorState` / `EmptyState` 颜色全部来自 `--fc-*` token，
  Workbench 未新增任何颜色字面量；`neutral-*` 等既有 Tailwind 类未新增（被替换的三处旧 `<p>` 是 `text-neutral-400/500`）。
- ② `index.css:2` 为 `@import "@finddatatechnology/facet-tokens/tokens.css";`，`index.css:8` 为 `@theme {`，顺序正确。
- ③ `Workbench.tsx:3` 导入，`L98` / `L101` / `L142` 分别渲染 `LoadingState` / `ErrorState` / `EmptyState`。

## 3. 回滚方式

单 commit 回滚（D5）：删除哨兵文件与 `/sentinel/facet-components` 路由、撤回 `Workbench.tsx` 三态替换
（恢复三处 `<p>`）、移除 `web/package.json` / `package-lock.json` 两个 `@finddatatechnology` 依赖与
`main.tsx` / `index.css` 的两行 CSS import。不涉及数据库、后端或 `@ds/atoms` 共享工具链，回滚无迁移成本。

## 4. 验证记录（本卡验收命令）

```bash
npm --prefix web run build
# tsc -b && vite build → ✓ 362 modules transformed；✓ built in 154ms；exit 0

npm --prefix web test
# Test Files  4 passed (4)
# Tests       37 passed (37)；exit 0
```

说明：本轮 1.3 的改动面仅 `web/src/pages/Workbench.tsx` 与本草稿；`tasks.md` 不在本卡白名单内未改，
勾选留给收口/派发侧。