import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import Shell from "./components/Shell";
import "./index.css";
import AgentsPage from "./pages/Agents";
import ApplyPage from "./pages/Apply";
import AssistantPage from "./pages/Assistant";
import DashboardPage from "./pages/Dashboard";
import InterviewPage from "./pages/Interview";
import JobsPage from "./pages/Jobs";
import PipelinePage from "./pages/Pipeline";
import PortalsPage from "./pages/Portals";
import ProfilePage from "./pages/Profile";
import ProfilesPage from "./pages/Profiles";
import SettingsPage from "./pages/Settings";
import TutorPage from "./pages/Tutor";

const queryClient = new QueryClient({
  defaultOptions: { queries: { refetchOnWindowFocus: true, retry: 1, staleTime: 5_000 } },
});

function Layout() {
  return (
    <Shell>
      <Routes>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/assistant" element={<AssistantPage />} />
        <Route path="/tutor" element={<TutorPage />} />
        <Route path="/jobs" element={<JobsPage />} />
        <Route path="/search-profiles" element={<ProfilesPage />} />
        <Route path="/profile" element={<ProfilePage />} />
        <Route path="/pipeline" element={<PipelinePage />} />
        <Route path="/apply" element={<ApplyPage />} />
        <Route path="/interview" element={<InterviewPage />} />
        <Route path="/portals" element={<PortalsPage />} />
        <Route path="/agents" element={<AgentsPage />} />
        <Route path="/settings" element={<SettingsPage />} />
      </Routes>
    </Shell>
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
