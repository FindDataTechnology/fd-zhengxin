/**
 * facet-components 哨兵测试（spec `component-adoption`「政心 web 提供 facet-components 哨兵」）。
 *
 * 用 `react-dom/server` 的 `renderToString`（与 entries.test.tsx 同法，不引入 jsdom），
 * 断言哨兵页面确实从 `@finddatatechnology/facet-components/ui-states` 渲出
 * LoadingState / EmptyState / ErrorState 三类状态原语。
 */
import { readFileSync } from "node:fs";
import { renderToString } from "react-dom/server";
import { describe, expect, it } from "vitest";
import SentinelFacetComponents from "./SentinelFacetComponents";

const SENTINEL_PATH = "/sentinel/facet-components";

describe("facet-components 哨兵", () => {
  const html = renderToString(<SentinelFacetComponents />);

  it("渲染 LoadingState（含 loading 原语标记与可读文案）", () => {
    expect(html).toContain('data-fc="loading-state"');
    expect(html).toContain('data-testid="sentinel-loading"');
    expect(html).toContain("加载中…");
  });

  it("渲染 EmptyState（含标题与说明）", () => {
    expect(html).toContain('data-fc="empty-state"');
    expect(html).toContain('data-testid="sentinel-empty"');
    expect(html).toContain("哨兵空态");
    expect(html).toContain("没有数据时由 EmptyState 呈现。");
  });

  it("渲染 ErrorState（含错误消息与 alert 角色）", () => {
    expect(html).toContain('data-fc="error-state"');
    expect(html).toContain('role="alert"');
    expect(html).toContain("哨兵错误态：请求失败。");
  });

  it("App.tsx 注册了哨兵路由且不把它放进主导航", () => {
    const src = readFileSync(new URL("../App.tsx", import.meta.url), "utf8");
    expect(src).toContain(SENTINEL_PATH);
    // 哨兵只应出现在 <Routes> 的 Route path 与 import，不应出现在顶部 <nav> 的 <Link> 里
    const navMatch = src.match(/<nav[\s\S]*?<\/nav>/);
    expect(navMatch, "App.tsx 应有 <nav> 主导航").not.toBeNull();
    expect(navMatch![0]).not.toContain(SENTINEL_PATH);
  });
});