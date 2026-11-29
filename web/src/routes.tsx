import type { RouteObject } from "react-router";

import { Layout } from "./components/Layout";
import { NotFoundPage } from "./pages/NotFoundPage";
import { SessionPage } from "./pages/SessionPage";
import { SessionsPage } from "./pages/SessionsPage";

export const routes: RouteObject[] = [
  {
    path: "/",
    element: <Layout />,
    children: [
      { index: true, element: <SessionsPage /> },
      { path: "sessions/:sessionId", element: <SessionPage /> },
      { path: "*", element: <NotFoundPage /> },
    ],
  },
];
