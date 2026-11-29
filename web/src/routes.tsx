import type { RouteObject } from "react-router";

import { Layout } from "./components/Layout";
import { NotFoundPage } from "./pages/NotFoundPage";
import { SessionsPage } from "./pages/SessionsPage";

export const routes: RouteObject[] = [
  {
    path: "/",
    element: <Layout />,
    children: [
      { index: true, element: <SessionsPage /> },
      { path: "*", element: <NotFoundPage /> },
    ],
  },
];
