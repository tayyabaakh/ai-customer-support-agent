import { lazy, Suspense } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { Toaster } from 'sonner';

import { TooltipProvider } from '@/components/ui/tooltip';
import { AppLayout } from '@/components/layout/app-layout';
import { RequireAuth } from '@/components/layout/require-auth';
import { LoadingState } from '@/components/shared/feedback';

const ApprovalsPage = lazy(() =>
  import('@/pages/approvals-page').then(({ ApprovalsPage }) => ({
    default: ApprovalsPage,
  })),
);
const AnalyticsPage = lazy(() =>
  import('@/pages/analytics-page').then(({ AnalyticsPage }) => ({
    default: AnalyticsPage,
  })),
);
const ClassificationPage = lazy(() =>
  import('@/pages/classification-page').then(({ ClassificationPage }) => ({
    default: ClassificationPage,
  })),
);
const DashboardPage = lazy(() =>
  import('@/pages/dashboard-page').then(({ DashboardPage }) => ({
    default: DashboardPage,
  })),
);
const KnowledgePage = lazy(() =>
  import('@/pages/knowledge-page').then(({ KnowledgePage }) => ({
    default: KnowledgePage,
  })),
);
const LoginPage = lazy(() =>
  import('@/pages/login-page').then(({ LoginPage }) => ({
    default: LoginPage,
  })),
);
const PublicSupportPage = lazy(() =>
  import('@/pages/public-support-page').then(({ PublicSupportPage }) => ({
    default: PublicSupportPage,
  })),
);
const NotFoundPage = lazy(() =>
  import('@/pages/not-found-page').then(({ NotFoundPage }) => ({
    default: NotFoundPage,
  })),
);
const TicketDetailPage = lazy(() =>
  import('@/pages/ticket-detail-page').then(({ TicketDetailPage }) => ({
    default: TicketDetailPage,
  })),
);
const TicketsPage = lazy(() =>
  import('@/pages/tickets-page').then(({ TicketsPage }) => ({
    default: TicketsPage,
  })),
);

export default function App() {
  return (
    <BrowserRouter>
      <TooltipProvider>
        <Toaster closeButton position="top-right" richColors />
        <Suspense fallback={<LoadingState label="Loading workspace" />}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/support" element={<PublicSupportPage />} />
            <Route element={<RequireAuth />}>
              <Route element={<AppLayout />}>
                <Route index element={<DashboardPage />} />
                <Route path="tickets" element={<TicketsPage />} />
                <Route path="tickets/:ticketId" element={<TicketDetailPage />} />
                <Route path="classification" element={<ClassificationPage />} />
                <Route path="approvals" element={<ApprovalsPage />} />
                <Route path="knowledge" element={<KnowledgePage />} />
                <Route path="analytics" element={<AnalyticsPage />} />
                <Route path="*" element={<NotFoundPage />} />
              </Route>
            </Route>
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </Suspense>
      </TooltipProvider>
    </BrowserRouter>
  );
}
