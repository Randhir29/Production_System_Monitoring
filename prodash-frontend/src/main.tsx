import { ConfigProvider } from "antd";
import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Login } from "./features/Login";
import { ListPage } from "./features/ListPage";
import { Shell } from "./layout/Shell";
import { useAuth } from "./stores/auth";

const users = { items: (b: unknown) => (b as { items: Record<string, unknown>[] }).items };
const pickItems = users.items;

function App() {
  const me = useAuth((s) => s.me);
  if (!me) return <Login />;
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route path="/" element={<Navigate to={me.menus.find((m) => m.enabled && m.route)?.route ?? "/"} replace />} />
        <Route
          path="/my-plant/users"
          element={<ListPage title="My Plant: Users" path="/admin/users" rowKey="user_id" pick={pickItems}
            columns={[{ title: "ADS ID", dataIndex: "ads_id" }, { title: "Name", dataIndex: "full_name" }, { title: "Roles", dataIndex: "roles" }]} />}
        />
        <Route
          path="/admin/users"
          element={<ListPage title="Users" path="/admin/users" rowKey="user_id" pick={pickItems}
            columns={[{ title: "ADS ID", dataIndex: "ads_id" }, { title: "Name", dataIndex: "full_name" }, { title: "Roles", dataIndex: "roles" }, { title: "Scopes", dataIndex: "scopes" }, { title: "Active", dataIndex: "is_active" }]} />}
        />
        <Route
          path="/admin/roles"
          element={<ListPage title="Roles and Menus" path="/admin/roles" rowKey="role_code"
            columns={[{ title: "Role", dataIndex: "role_code" }, { title: "Permissions", dataIndex: "permissions" }, { title: "Menus", dataIndex: "menus" }]} />}
        />
        <Route
          path="/admin/settings"
          element={<ListPage title="Settings" path="/admin/settings" rowKey="setting_key"
            columns={[{ title: "Key", dataIndex: "setting_key" }, { title: "Value", dataIndex: "value" }, { title: "Default", dataIndex: "default_value" }]} />}
        />
        <Route
          path="/admin/audit-log"
          element={<ListPage title="Audit Log (last 30 days)"
            path={`/admin/audit-log?from_date=${new Date(Date.now() - 29 * 864e5).toISOString().slice(0, 10)}&to_date=${new Date().toISOString().slice(0, 10)}`}
            rowKey="audit_id" pick={pickItems}
            columns={[{ title: "When", dataIndex: "occurred_at" }, { title: "Action", dataIndex: "action" }, { title: "Entity", dataIndex: "entity_type" }, { title: "Actor", dataIndex: "actor_user_id" }]} />}
        />
        <Route path="*" element={<h2>Coming in a later phase</h2>} />
      </Route>
    </Routes>
  );
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <ConfigProvider>
      <BrowserRouter><App /></BrowserRouter>
    </ConfigProvider>
  </React.StrictMode>,
);
