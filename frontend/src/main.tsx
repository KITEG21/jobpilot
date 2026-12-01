import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, NavLink, Route, Routes, useLocation } from "react-router-dom";
import {
  IconBot,
  IconBriefcase,
  IconCompass,
  IconDashboard,
  IconGlobe,
  IconKanban,
  IconMonitor,
  IconMoon,
  IconSearch,
  IconSend,
  IconSparkles,
  IconSun,
  IconUser,
} from "./components/icons";
import "./index.css";
import AgentsPage from "./pages/Agents";
import ApplyPage from "./pages/Apply";
import DashboardPage from "./pages/Dashboard";
import JobsPage from "./pages/Jobs";
import PipelinePage from "./pages/Pipeline";
import PortalsPage from "./pages/Portals";
import ProfilePage from "./pages/Profile";
import ProfilesPage from "./pages/Profiles";
import SettingsPage from "./pages/Settings";

const queryClient = new QueryClient({
  defaultOptions: { queries: { refetchOnWindowFocus: true, retry: 1, staleTime: 5_000 } },
});

const NAV = [
  { to: "/", label: "Panel", icon: IconDashboard },
  { to: "/ofertas", label: "Ofertas", icon: IconBriefcase },
  { to: "/perfiles", label: "Perfiles de búsqueda", icon: IconSearch },
  { to: "/mi-perfil", label: "Mi perfil", icon: IconUser },
  { to: "/pipeline", label: "Pipeline", icon: IconKanban },
  { to: "/aplicar", label: "Aplicar", icon: IconSend },
  { to: "/portales", label: "Portales", icon: IconGlobe },
  { to: "/agentes", label: "Agentes", icon: IconBot },
  { to: "/ajustes", label: "Ajustes de IA", icon: IconSparkles },
];

type Theme = "light" | "dark" | "system";

function useTheme() {
  const [theme, setTheme] = useState<Theme>(() => {
    try {
      return (localStorage.getItem("jobpilot-theme") as Theme) || "system";
    } catch {
      return "system";
    }
  });
  useEffect(() => {
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const apply = () => document.documentElement.classList.toggle("dark", theme === "dark" || (theme === "system" && media.matches));
    apply();
    try {
      localStorage.setItem("jobpilot-theme", theme);
    } catch {
      /* storage unavailable */
    }
    media.addEventListener("change", apply);
    return () => media.removeEventListener("change", apply);
  }, [theme]);
  return [theme, setTheme] as const;
}

function ThemeToggle({ className = "" }: { className?: string }) {
  const [theme, setTheme] = useTheme();
  const options = [
    { value: "light", label: "Claro", icon: IconSun },
    { value: "system", label: "Sistema", icon: IconMonitor },
    { value: "dark", label: "Oscuro", icon: IconMoon },
  ] as const;
  return (
    <div role="radiogroup" aria-label="Tema" className={`inline-flex rounded-xl bg-slate-100 p-1 dark:bg-slate-800/70 ${className}`}>
      {options.map((o) => (
        <button
          key={o.value}
          role="radio"
          aria-checked={theme === o.value}
          title={o.label}
          onClick={() => setTheme(o.value)}
          className={`flex flex-1 items-center justify-center rounded-lg px-2.5 py-1.5 text-sm transition-all duration-200 ${
            theme === o.value
              ? "bg-white text-indigo-600 shadow-sm dark:bg-slate-700 dark:text-indigo-300"
              : "text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-slate-200"
          }`}
        >
          <o.icon />
        </button>
      ))}
    </div>
  );
}

function Brand() {
  return (
    <div className="flex items-center gap-2.5">
      <div className="grid size-9 place-items-center rounded-xl bg-linear-to-br from-indigo-500 to-violet-600 text-white shadow-glow">
        <IconCompass className="text-lg" />
      </div>
      <div className="leading-tight">
        <div className="text-[0.95rem] font-semibold tracking-tight">JobPilot</div>
        <div className="text-[0.7rem] text-slate-500 dark:text-slate-400">Tu copiloto de búsqueda</div>
      </div>
    </div>
  );
}

function Layout() {
  const location = useLocation();
  useEffect(() => {
    window.scrollTo({ top: 0 });
  }, [location.pathname]);

  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      <aside className="sticky top-0 z-40 border-b border-slate-200/70 bg-white/75 backdrop-blur-xl md:h-screen md:w-64 md:shrink-0 md:border-r md:border-b-0 dark:border-slate-800/80 dark:bg-slate-900/60">
        <div className="flex h-full flex-col">
          <div className="flex items-center justify-between px-4 pt-3 pb-2 md:px-5 md:pt-6 md:pb-6">
            <Brand />
            <ThemeToggle className="md:hidden" />
          </div>
          <nav className="flex gap-1 overflow-x-auto px-3 pb-3 [scrollbar-width:none] md:flex-1 md:flex-col md:overflow-y-auto md:pb-0">
            {NAV.map((n) => (
              <NavLink
                key={n.to}
                to={n.to}
                end={n.to === "/"}
                className={({ isActive }) =>
                  `group relative flex shrink-0 items-center gap-3 rounded-xl px-3 py-2 text-sm transition-all duration-200 md:py-2.5 ${
                    isActive
                      ? "bg-indigo-50 font-medium text-indigo-700 dark:bg-indigo-500/15 dark:text-indigo-200"
                      : "text-slate-600 hover:bg-slate-100 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-slate-800/70 dark:hover:text-slate-100"
                  }`
                }
              >
                {({ isActive }) => (
                  <>
                    <span
                      className={`absolute top-1/2 left-0 hidden h-5 w-1 -translate-y-1/2 rounded-r-full bg-indigo-500 transition-opacity duration-200 md:block ${
                        isActive ? "opacity-100" : "opacity-0"
                      }`}
                    />
                    <n.icon
                      className={`text-[1.1rem] transition-transform duration-200 group-hover:scale-110 ${
                        isActive ? "text-indigo-600 dark:text-indigo-300" : "text-slate-400 group-hover:text-slate-600 dark:text-slate-500 dark:group-hover:text-slate-300"
                      }`}
                    />
                    {n.label}
                  </>
                )}
              </NavLink>
            ))}
          </nav>
          <div className="hidden border-t border-slate-200/70 p-4 md:block dark:border-slate-800/80">
            <div className="mb-2 text-[0.7rem] font-medium tracking-wide text-slate-500 uppercase dark:text-slate-400">Tema</div>
            <ThemeToggle className="w-full" />
          </div>
        </div>
      </aside>
      <main className="min-w-0 flex-1 px-4 py-6 md:px-10 md:py-10">
        <div key={location.pathname} className="mx-auto w-full max-w-7xl animate-page-in">
          <Routes>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/ofertas" element={<JobsPage />} />
            <Route path="/perfiles" element={<ProfilesPage />} />
            <Route path="/mi-perfil" element={<ProfilePage />} />
            <Route path="/pipeline" element={<PipelinePage />} />
            <Route path="/aplicar" element={<ApplyPage />} />
            <Route path="/portales" element={<PortalsPage />} />
            <Route path="/agentes" element={<AgentsPage />} />
            <Route path="/ajustes" element={<SettingsPage />} />
          </Routes>
        </div>
      </main>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Layout />
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
