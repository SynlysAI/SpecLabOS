import React, { Suspense, lazy } from "react";
import { createBrowserRouter, Navigate, useLocation, useParams } from "react-router-dom";

import { useAuth } from "./auth/AuthContext";
import AppShell from "./layout/AppShell";

const DeviceMonitorPage = lazy(() => import("./pages/DeviceMonitorPage"));
const WorkflowTemplatesPage = lazy(() => import("./pages/WorkflowTemplatesPage"));
const TaskCenterPage = lazy(() => import("./pages/TaskCenterPage"));
const WorkflowRunDetailPage = lazy(() => import("./pages/WorkflowRunDetailPage"));
const SmartDataHubOverviewPage = lazy(() => import("./pages/SmartDataHubOverviewPage"));
const SystemLogsPage = lazy(() => import("./pages/SystemLogsPage"));
const ToolsPage = lazy(() => import("./pages/ToolsPage"));
const InstructionParserTab = lazy(() => import("./pages/InstructionParserTab"));
const ScienceDataAssistant = lazy(() => import("./pages/ScienceDataAssistant"));
const LoginPage = lazy(() => import("./pages/LoginPage"));
const RegisterPage = lazy(() => import("./pages/RegisterPage"));
const DevicePermissionsPage = lazy(() => import("./pages/admin/DevicePermissionsPage"));
const SmartAccessCanvasPage = lazy(() => import("./pages/SmartAccessCanvasPage"));
const DeviceCanvasPage = lazy(() => import("./pages/DeviceCanvasPage"));
const MultiStationTemplatesPage = lazy(() => import("./pages/MultiStationTemplatesPage"));
const MultiStationCanvasPage = lazy(() => import("./pages/MultiStationCanvasPage"));

/**
 * 页面懒加载包装组件。
 *
 * Args:
 *     children: 需要在路由中渲染的页面组件。
 *
 * Returns:
 *     带有最小加载占位的页面内容。
 */
function withSuspense(children) {
  return (
    <Suspense
      fallback={
        <section className="page-section">
          <p className="page-subheading">页面加载中...</p>
        </section>
      }
    >
      {children}
    </Suspense>
  );
}

/**
 * 登录校验守卫：只校验登录状态，不套应用外壳。
 *
 * Args:
 *     children: 通过校验后渲染的页面。
 *
 * Returns:
 *     已登录时返回子页面，否则跳转登录页。
 */
function RequireAuth({ children }) {
  const location = useLocation();
  const { initialized, isAuthenticated } = useAuth();

  if (!initialized) {
    return (
      <section className="auth-loading">
        <p>正在校验登录状态...</p>
      </section>
    );
  }
  if (!isAuthenticated) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }
  return children;
}

/**
 * 业务页面鉴权守卫。
 *
 * Returns:
 *     已登录时返回主布局，否则跳转登录页。
 */
function ProtectedShell() {
  return (
    <RequireAuth>
      <AppShell />
    </RequireAuth>
  );
}

/**
 * 访客页面守卫。
 *
 * Args:
 *     children: 登录或注册页面。
 *
 * Returns:
 *     未登录时返回子页面，已登录时回到首页。
 */
function GuestOnly({ children }) {
  const { initialized, isAuthenticated } = useAuth();

  if (!initialized) {
    return (
      <section className="auth-loading">
        <p>正在校验登录状态...</p>
      </section>
    );
  }
  if (isAuthenticated) {
    return <Navigate to="/" replace />;
  }
  return children;
}

/**
 * 管理员页面守卫。
 *
 * Args:
 *     children: 仅管理员可访问的页面。
 *
 * Returns:
 *     已登录且为管理员时返回子页面,否则回到首页。
 */
function RequireAdmin({ children }) {
  const { initialized, isAuthenticated, user } = useAuth();

  if (!initialized) {
    return (
      <section className="auth-loading">
        <p>正在校验登录状态...</p>
      </section>
    );
  }
  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }
  if (user?.role !== "admin") {
    return <Navigate to="/" replace />;
  }
  return children;
}

/**
 * 把旧的 SmartAccess 运行详情地址转到统一的运行详情页。
 *
 * Returns:
 *     重定向到 /runs/:runId。
 */
function RedirectRunDetail() {
  const { runId } = useParams();
  return <Navigate to={`/runs/${runId}`} replace />;
}

export const router = createBrowserRouter([
  {
    path: "/login",
    element: withSuspense(
      <GuestOnly>
        <LoginPage />
      </GuestOnly>
    )
  },
  {
    path: "/register",
    element: withSuspense(
      <GuestOnly>
        <RegisterPage />
      </GuestOnly>
    )
  },
  {
    path: "/",
    element: <ProtectedShell />,
    children: [
      { index: true, element: withSuspense(<DeviceMonitorPage />) },
      { path: "workflows", element: <Navigate to="/workflows/templates" replace /> },
      { path: "workflows/new", element: <Navigate to="/workflows/templates" replace /> },
      { path: "workflows/local-builder", element: <Navigate to="/workflows/templates" replace /> },
      { path: "workflows/smartaccess-templates", element: <Navigate to="/workflows/templates" replace /> },
      { path: "workflows/templates", element: withSuspense(<WorkflowTemplatesPage />) },
      // 旧路由表有 workflows/:tabKey 兜底，任何 /workflows/… 都落在工作流中心；这里保持同样行为
      { path: "workflows/*", element: <Navigate to="/workflows/templates" replace /> },
      { path: "multi-station", element: withSuspense(<MultiStationTemplatesPage />) },
      { path: "multi-station/*", element: <Navigate to="/multi-station" replace /> },
      { path: "tasks", element: <Navigate to="/tasks/runs" replace /> },
      { path: "tasks/device-runs", element: <Navigate to="/tasks/runs" replace /> },
      { path: "tasks/orchestration-runs", element: <Navigate to="/tasks/runs" replace /> },
      { path: "tasks/smartaccess-runs", element: <Navigate to="/tasks/runs" replace /> },
      {
        path: "tasks/:tabKey",
        element: withSuspense(<TaskCenterPage />)
      },
      {
        path: "smartaccess/runs/:runId",
        element: <RedirectRunDetail />
      },
      { path: "smartaccess/templates", element: <Navigate to="/workflows/templates" replace /> },
      { path: "smartaccess/runs", element: <Navigate to="/tasks/runs" replace /> },
      { path: "runs", element: <Navigate to="/tasks/runs" replace /> },
      {
        path: "runs/:runId",
        element: withSuspense(<WorkflowRunDetailPage />)
      },
      { path: "data", element: <Navigate to="/data/smartdatahub" replace /> },
      { path: "data/smartdatahub", element: withSuspense(<SmartDataHubOverviewPage />) },
      { path: "logs", element: withSuspense(<SystemLogsPage />) },
      {
        path: "tools",
        element: withSuspense(<ToolsPage />),
        children: [
          {
            path: "instruction-parser",
            element: withSuspense(<InstructionParserTab />)
          },
          {
            path: "science-data-assistant",
            element: withSuspense(<ScienceDataAssistant />)
          }
        ]
      },
      {
        path: "admin/device-permissions",
        element: (
          <RequireAdmin>
            {withSuspense(<DevicePermissionsPage />)}
          </RequireAdmin>
        )
      }
    ]
  },
  {
    path: "/smartaccess-canvas/:templateId/:version?/:mode?",
    element: (
      <RequireAuth>{withSuspense(<SmartAccessCanvasPage />)}</RequireAuth>
    ),
  },
  {
    path: "/device-canvas/:templateId/:version?/:mode?",
    element: (
      <RequireAuth>{withSuspense(<DeviceCanvasPage />)}</RequireAuth>
    ),
  },
  {
    path: "/multi-station-canvas/:templateId/:version?/:mode?",
    element: (
      <RequireAuth>{withSuspense(<MultiStationCanvasPage />)}</RequireAuth>
    ),
  },
]);
