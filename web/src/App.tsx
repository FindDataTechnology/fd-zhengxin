import { useState } from "react";
import { Link, Route, Routes } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { getToken, setToken } from "./api/client";
import Landing from "./pages/Landing";
import Workbench from "./pages/Workbench";
import Mine from "./pages/Mine";
import Admin from "./pages/Admin";
import SentinelFacetComponents from "./pages/SentinelFacetComponents";
import { SiteCopilotMount } from "./components/SiteCopilotMount";
import { SiteFooter } from "./components/SiteFooter";

export default function App() {
  const { t, i18n } = useTranslation();
  const [token, setTokenState] = useState(() => getToken());
  const [lang, setLang] = useState(i18n.language ?? "zh");

  const changeLang = (l: string) => {
    setLang(l);
    void i18n.changeLanguage(l);
  };

  return (
    <div className="min-h-screen bg-neutral-50 text-neutral-900">
      <nav className="flex items-center gap-6 border-b border-neutral-200 px-6 py-3 text-sm">
        <Link to="/">{t("nav.home")}</Link>
        <Link to="/workbench">{t("nav.workbench")}</Link>
        <Link to="/admin">{t("nav.admin")}</Link>
        <Link to="/workbench/mine">{t("nav.mine")}</Link>

        <div className="ml-auto flex items-center gap-3">
          {/* 开发态兜底：手动填访问令牌（存 localStorage["zhengxin_token"]） */}
          <input
            aria-label={t("nav.token")}
            title={t("nav.token")}
            value={token}
            placeholder={t("nav.token")}
            autoComplete="off"
            onChange={(e) => {
              setTokenState(e.target.value);
              setToken(e.target.value);
            }}
            className="w-40 rounded border border-neutral-300 bg-white px-2 py-1 text-xs text-neutral-700 focus:border-neutral-900 focus:outline-none"
          />
          <div className="flex overflow-hidden rounded border border-neutral-300 text-xs">
            {["zh", "en"].map((l) => (
              <button
                key={l}
                type="button"
                onClick={() => changeLang(l)}
                className={`px-2 py-1 ${
                  lang === l ? "bg-neutral-900 text-white" : "bg-white text-neutral-500 hover:bg-neutral-100"
                }`}
              >
                {l}
              </button>
            ))}
          </div>
        </div>
      </nav>
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/workbench" element={<Workbench />} />
        <Route path="/workbench/mine" element={<Mine />} />
        <Route path="/admin" element={<Admin />} />
        {/* 组件库接入哨兵：仅显式访问可达，不进主导航 */}
        <Route path="/sentinel/facet-components" element={<SentinelFacetComponents />} />
      </Routes>
      <a href="https://facet.finddatatech.cloud/#/domains/gov-politics" target="_blank" rel="noopener noreferrer" className="text-sm text-neutral-500 hover:text-neutral-900">{lang === "zh" ? "查看领域方案" : "View solution"} ↗</a>
      <SiteFooter brand="政心 Zhengxin" tagline="寻数·识律家族 —— 政情数据底座与读面" links={[{ href: "https://www.finddatatech.cloud/", label: "寻数官网" }]} />
          <SiteCopilotMount line="zhengxin" lineName="政心" navTargets={["/workbench", "/docs"] as const} />
</div>
  );
}
