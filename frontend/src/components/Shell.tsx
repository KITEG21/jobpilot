import { useEffect, useRef, useState, type ComponentType, type CSSProperties, type ReactNode, type SVGProps } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { AskAI } from "./AskAI";
import {
  IconBot,
  IconBriefcase,
  IconChat,
  IconCompass,
  IconDashboard,
  IconGlobe,
  IconKanban,
  IconMenu,
  IconMic,
  IconMonitor,
  IconMoon,
  IconSearch,
  IconSend,
  IconSidebar,
  IconSparkles,
  IconSun,
  IconTarget,
  IconUser,
  IconX,
} from "./icons";

type NavItem = { to: string; label: string; icon: ComponentType<SVGProps<SVGSVGElement>> };

/** Navigation grouped by stage of the search, so the list reads as a workflow instead of a flat wall. */
export const NAV_GROUPS: { title: string; items: NavItem[] }[] = [
  {
    title: "Overview",
    items: [
      { to: "/", label: "Dashboard", icon: IconDashboard },
      { to: "/assistant", label: "Assistant", icon: IconChat },
      { to: "/tutor", label: "Tutor", icon: IconTarget },
    ],
  },
  {
    title: "Find",
    items: [
      { to: "/jobs", label: "Jobs", icon: IconBriefcase },
      { to: "/search-profiles", label: "Search profiles", icon: IconSearch },
      { to: "/portals", label: "Portals", icon: IconGlobe },
    ],
  },
  {
    title: "Apply",
    items: [
      { to: "/pipeline", label: "Pipeline", icon: IconKanban },
      { to: "/apply", label: "Apply", icon: IconSend },
      { to: "/interview", label: "Interview", icon: IconMic },
    ],
  },
  {
    title: "Setup",
    items: [
      { to: "/profile", label: "My profile", icon: IconUser },
      { to: "/agents", label: "Agents", icon: IconBot },
      { to: "/settings", label: "AI settings", icon: IconSparkles },
    ],
  },
];

const ALL_ITEMS = NAV_GROUPS.flatMap((g) => g.items);

function readStorage(key: string) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeStorage(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* storage unavailable */
  }
}

function useMediaQuery(query: string) {
  const [matches, setMatches] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const media = window.matchMedia(query);
    const update = () => setMatches(media.matches);
    update();
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, [query]);
  return matches;
}

type Theme = "light" | "dark" | "system";

function useTheme() {
  const [theme, setTheme] = useState<Theme>(() => (readStorage("jobpilot-theme") as Theme) || "system");
  useEffect(() => {
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const apply = () => document.documentElement.classList.toggle("dark", theme === "dark" || (theme === "system" && media.matches));
    apply();
    writeStorage("jobpilot-theme", theme);
    media.addEventListener("change", apply);
    return () => media.removeEventListener("change", apply);
  }, [theme]);
  return [theme, setTheme] as const;
}

function ThemeToggle({ vertical = false }: { vertical?: boolean }) {
  const [theme, setTheme] = useTheme();
  const options = [
    { value: "light", label: "Light theme", icon: IconSun },
    { value: "system", label: "System theme", icon: IconMonitor },
    { value: "dark", label: "Dark theme", icon: IconMoon },
  ] as const;
  return (
    <div role="radiogroup" aria-label="Theme" className={`flex rounded-xl bg-slate-100 p-1 dark:bg-slate-800/70 ${vertical ? "flex-col" : "w-full"}`}>
      {options.map((o) => (
        <button
          key={o.value}
          role="radio"
          aria-checked={theme === o.value}
          aria-label={o.label}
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

function Logo() {
  return (
    <div className="grid size-9 shrink-0 place-items-center rounded-xl bg-linear-to-br from-indigo-500 to-violet-600 text-white shadow-glow">
      <IconCompass className="text-lg" />
    </div>
  );
}

function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <div className="flex min-w-0 items-center gap-2.5">
      <Logo />
      {!compact && (
        <div className="min-w-0 leading-tight">
          <div className="text-[0.95rem] font-semibold tracking-tight">JobPilot</div>
          <div className="truncate text-[0.7rem] text-slate-500 dark:text-slate-400">Your job-search copilot</div>
        </div>
      )}
    </div>
  );
}

function IconButton({ label, onClick, children, ...rest }: { label: string; onClick: () => void; children: ReactNode } & Record<`aria-${string}`, string | boolean | undefined>) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      onClick={onClick}
      className="grid size-9 shrink-0 place-items-center rounded-xl text-lg text-slate-500 transition hover:bg-slate-100 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-slate-800 dark:hover:text-slate-100"
      {...rest}
    >
      {children}
    </button>
  );
}

function NavItemLink({ item, collapsed }: { item: NavItem; collapsed: boolean }) {
  // The rail scrolls, which would clip an absolutely-positioned tooltip, so it is placed with fixed coordinates.
  const [tip, setTip] = useState<{ top: number; left: number } | null>(null);
  const showTip = (e: { currentTarget: HTMLElement }) => {
    if (!collapsed) return;
    const r = e.currentTarget.getBoundingClientRect();
    setTip({ top: r.top + r.height / 2, left: r.right + 12 });
  };
  const hideTip = () => setTip(null);
  return (
    <NavLink
      to={item.to}
      end={item.to === "/"}
      onMouseEnter={showTip}
      onMouseLeave={hideTip}
      onFocus={showTip}
      onBlur={hideTip}
      className={({ isActive }) =>
        `group relative flex items-center gap-3 rounded-xl py-2.5 text-sm transition-colors duration-200 ${collapsed ? "justify-center px-0" : "px-3"} ${
          isActive
            ? "bg-indigo-50 font-medium text-indigo-700 dark:bg-indigo-500/15 dark:text-indigo-200"
            : "text-slate-600 hover:bg-slate-100 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-slate-800/70 dark:hover:text-slate-100"
        }`
      }
    >
      {({ isActive }) => (
        <>
          <span
            aria-hidden="true"
            className={`absolute top-1/2 left-0 h-5 w-1 -translate-y-1/2 rounded-r-full bg-indigo-500 transition-opacity duration-200 ${isActive ? "opacity-100" : "opacity-0"}`}
          />
          <item.icon
            className={`shrink-0 text-[1.15rem] transition-transform duration-200 group-hover:scale-110 ${
              isActive ? "text-indigo-600 dark:text-indigo-300" : "text-slate-400 group-hover:text-slate-600 dark:text-slate-500 dark:group-hover:text-slate-300"
            }`}
          />
          <span className={collapsed ? "sr-only" : "truncate"}>{item.label}</span>
          {collapsed && tip && (
            <span
              aria-hidden="true"
              style={{ top: tip.top, left: tip.left }}
              className="pointer-events-none fixed z-50 -translate-y-1/2 animate-backdrop rounded-lg bg-slate-900 px-2.5 py-1.5 text-xs font-medium whitespace-nowrap text-white shadow-lift dark:bg-slate-700"
            >
              {item.label}
            </span>
          )}
        </>
      )}
    </NavLink>
  );
}

function SidebarNav({ collapsed }: { collapsed: boolean }) {
  return (
    <nav aria-label="Main" className="flex-1 overflow-y-auto px-3 pb-4">
      {NAV_GROUPS.map((g, i) => (
        <div key={g.title} className={i ? "mt-4" : ""}>
          {collapsed ? (
            i > 0 && <div aria-hidden="true" className="mx-2 mb-4 border-t border-slate-200/80 dark:border-slate-800" />
          ) : (
            <div className="mb-1.5 px-3 text-[0.68rem] font-semibold tracking-wider text-slate-400 uppercase dark:text-slate-500">{g.title}</div>
          )}
          <ul className="space-y-0.5" aria-label={collapsed ? g.title : undefined}>
            {g.items.map((item) => (
              <li key={item.to}>
                <NavItemLink item={item} collapsed={collapsed} />
              </li>
            ))}
          </ul>
        </div>
      ))}
    </nav>
  );
}

function usePageTitle() {
  const { pathname } = useLocation();
  const match = ALL_ITEMS.find((n) => (n.to === "/" ? pathname === "/" : pathname.startsWith(n.to)));
  return match?.label ?? "JobPilot";
}

/** App frame: collapsible sidebar on desktop, slide-in drawer on small screens. */
export default function Shell({ children }: { children: ReactNode }) {
  const location = useLocation();
  const pageTitle = usePageTitle();
  const isDesktop = useMediaQuery("(min-width: 768px)");
  const [collapsed, setCollapsed] = useState(() => readStorage("jobpilot-sidebar") === "collapsed");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const menuButton = useRef<HTMLButtonElement>(null);
  const drawer = useRef<HTMLElement>(null);

  const railCollapsed = isDesktop && collapsed;
  const drawerHidden = !isDesktop && !drawerOpen;

  useEffect(() => writeStorage("jobpilot-sidebar", collapsed ? "collapsed" : "expanded"), [collapsed]);

  // New page: back to the top, close the drawer, update the tab title.
  useEffect(() => {
    window.scrollTo({ top: 0 });
    setDrawerOpen(false);
  }, [location.pathname]);
  useEffect(() => {
    document.title = pageTitle === "JobPilot" ? "JobPilot" : `${pageTitle} · JobPilot`;
  }, [pageTitle]);

  useEffect(() => {
    if (isDesktop) setDrawerOpen(false);
  }, [isDesktop]);

  // Ctrl/Cmd+B toggles the sidebar (collapse on desktop, drawer on mobile).
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "b") {
        e.preventDefault();
        if (isDesktop) setCollapsed((c) => !c);
        else setDrawerOpen((o) => !o);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [isDesktop]);

  // Open drawer: lock page scroll, Escape closes, focus moves in and back out.
  useEffect(() => {
    if (!drawerOpen) return;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    drawer.current?.querySelector<HTMLElement>("a, button")?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setDrawerOpen(false);
    window.addEventListener("keydown", onKey);
    const trigger = menuButton.current;
    return () => {
      document.body.style.overflow = overflow;
      window.removeEventListener("keydown", onKey);
      trigger?.focus();
    };
  }, [drawerOpen]);

  return (
    <div className="min-h-screen md:flex" style={{ "--sidebar-w": collapsed ? "4.5rem" : "16rem" } as CSSProperties}>
      <a
        href="#main"
        className="sr-only z-[60] rounded-xl bg-indigo-600 px-4 py-2 text-sm font-medium text-white focus:not-sr-only focus:fixed focus:top-3 focus:left-3"
      >
        Skip to content
      </a>

      {/* Mobile top bar */}
      <header className="sticky top-0 z-30 flex h-14 items-center gap-2 border-b border-slate-200/70 bg-white/80 px-3 backdrop-blur-xl md:hidden dark:border-slate-800/80 dark:bg-slate-900/70">
        <IconButton label="Open menu" onClick={() => setDrawerOpen(true)} aria-expanded={drawerOpen} aria-controls="app-sidebar">
          <IconMenu />
        </IconButton>
        <Logo />
        <span className="truncate text-[0.95rem] font-semibold tracking-tight">{pageTitle}</span>
      </header>

      {/* Drawer backdrop (mobile only) */}
      {drawerOpen && <div aria-hidden="true" className="fixed inset-0 z-40 animate-backdrop bg-slate-950/40 backdrop-blur-sm md:hidden" onClick={() => setDrawerOpen(false)} />}

      <aside
        id="app-sidebar"
        ref={drawer}
        aria-label="Sidebar"
        inert={drawerHidden}
        className={`fixed inset-y-0 left-0 z-50 flex w-72 max-w-[85vw] flex-col border-r border-slate-200/70 bg-white/95 backdrop-blur-xl transition-[transform,width] duration-300 ease-out-soft md:sticky md:top-0 md:z-30 md:h-screen md:max-w-none md:w-(--sidebar-w) md:translate-x-0 md:shrink-0 md:bg-white/75 dark:border-slate-800/80 dark:bg-slate-900/95 md:dark:bg-slate-900/60 ${
          drawerOpen ? "translate-x-0 shadow-lift" : "-translate-x-full"
        }`}
      >
        <div className={`flex items-center gap-2 pt-5 pb-5 ${railCollapsed ? "flex-col px-3" : "justify-between px-4"}`}>
          <Brand compact={railCollapsed} />
          {isDesktop ? (
            <IconButton
              label={collapsed ? "Expand sidebar (Ctrl+B)" : "Collapse sidebar (Ctrl+B)"}
              onClick={() => setCollapsed(!collapsed)}
              aria-expanded={!collapsed}
              aria-controls="app-sidebar"
            >
              <IconSidebar />
            </IconButton>
          ) : (
            <IconButton label="Close menu" onClick={() => setDrawerOpen(false)}>
              <IconX />
            </IconButton>
          )}
        </div>

        <SidebarNav collapsed={railCollapsed} />

        <div className={`border-t border-slate-200/70 dark:border-slate-800/80 ${railCollapsed ? "flex justify-center p-3" : "p-4"}`}>
          {!railCollapsed && <div className="mb-2 text-[0.68rem] font-semibold tracking-wider text-slate-400 uppercase dark:text-slate-500">Theme</div>}
          <ThemeToggle vertical={railCollapsed} />
        </div>
      </aside>

      <main id="main" tabIndex={-1} className="min-w-0 flex-1 px-4 py-6 outline-none sm:px-6 md:px-10 md:py-10">
        <div key={location.pathname} className="mx-auto w-full max-w-7xl animate-page-in">
          {children}
        </div>
      </main>
      <AskAI />
    </div>
  );
}
