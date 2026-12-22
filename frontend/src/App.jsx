import React, { useState } from "react";
import { Layout } from "./components/Layout";
import { ImportModal } from "./components/ImportModal";
import { DashboardPage } from "./pages/DashboardPage";
import { VideosPage } from "./pages/VideosPage";
import { VideoReportPage } from "./pages/VideoReportPage";
import { BatchesPage } from "./pages/BatchesPage";
import { EvaluationPage } from "./pages/EvaluationPage";
import { FeedbackLearningPage } from "./pages/FeedbackLearningPage";
import { SettingsPage } from "./pages/SettingsPage";

export default function App() {
  const [page, setPage] = useState("dashboard");
  const [selectedVideoId, setSelectedVideoId] = useState(null);
  const [importOpen, setImportOpen] = useState(false);
  const [refreshTick, setRefreshTick] = useState(0);

  const handleViewReport = (videoId) => {
    setSelectedVideoId(videoId);
    setPage("report");
  };

  return (
    <Layout
      activePage={page}
      onNavigate={(p) => setPage(p)}
      onOpenImport={() => setImportOpen(true)}
    >
      {page === "dashboard" && (
        <DashboardPage
          key={`dash-${refreshTick}`}
          onNavigate={setPage}
          onOpenImport={() => setImportOpen(true)}
        />
      )}
      {page === "videos" && (
        <VideosPage
          key={`videos-${refreshTick}`}
          onViewReport={handleViewReport}
          onOpenImport={() => setImportOpen(true)}
          onNavigateSettings={() => setPage("settings")}
        />
      )}
      {page === "report" && selectedVideoId && (
        <VideoReportPage
          videoId={selectedVideoId}
          onBack={() => setPage("videos")}
          onNavigateSettings={() => setPage("settings")}
        />
      )}
      {page === "batches" && <BatchesPage key={`batches-${refreshTick}`} />}
      {page === "evaluation" && <EvaluationPage />}
      {page === "feedback" && <FeedbackLearningPage />}
      {page === "settings" && <SettingsPage />}

      <ImportModal
        open={importOpen}
        onClose={() => setImportOpen(false)}
        onImported={() => setRefreshTick((t) => t + 1)}
      />
    </Layout>
  );
}
