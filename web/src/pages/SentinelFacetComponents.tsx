/**
 * facet-components 接入哨兵页（/sentinel/facet-components）。
 *
 * 试点目的：用最小页面验证 `@finddatatechnology/facet-components/ui-states`
 * 在政心 web 里能安装、能构建、能渲染。三类核心状态原语各渲染一份：
 * LoadingState（table 骨架）、EmptyState（标题 + 说明）、ErrorState（消息 + 不可重试）。
 *
 * 本页只作开发/显式访问可达，**不进入主导航**（见 App.tsx 的 Routes 注册）。
 */
import { EmptyState, ErrorState, LoadingState } from "@finddatatechnology/facet-components/ui-states";

export default function SentinelFacetComponents() {
  return (
    <main className="mx-auto max-w-3xl px-6 py-10">
      <h1 className="font-display text-2xl">facet-components 哨兵</h1>
      <p className="mt-1 text-sm text-neutral-500">
        验证 LoadingState / EmptyState / ErrorState 三类状态原语在政心 web 中渲染。
      </p>

      <section className="mt-8" aria-label="loading-state">
        <h2 className="text-sm font-medium text-neutral-500">LoadingState</h2>
        <div className="mt-2">
          <LoadingState type="table" rows={3} label="加载中…" testId="sentinel-loading" />
        </div>
      </section>

      <section className="mt-8" aria-label="empty-state">
        <h2 className="text-sm font-medium text-neutral-500">EmptyState</h2>
        <div className="mt-2">
          <EmptyState
            size="sm"
            title="哨兵空态"
            description="没有数据时由 EmptyState 呈现。"
            testId="sentinel-empty"
          />
        </div>
      </section>

      <section className="mt-8" aria-label="error-state">
        <h2 className="text-sm font-medium text-neutral-500">ErrorState</h2>
        <div className="mt-2">
          <ErrorState
            message="哨兵错误态：请求失败。"
            retryable={false}
            testId="sentinel-error"
          />
        </div>
      </section>
    </main>
  );
}