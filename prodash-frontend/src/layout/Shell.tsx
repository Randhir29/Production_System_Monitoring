import { Button, Layout, Menu } from "antd";
import { Outlet, useLocation, useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { MenuItem, useAuth } from "../stores/auth";

function build(items: MenuItem[], parent: string | null): { key: string; label: string; disabled: boolean; children?: unknown[] }[] {
  return items
    .filter((m) => m.parent_code === parent)
    .map((m) => {
      const children = build(items, m.menu_code);
      return { key: m.route ?? m.menu_code, label: m.label, disabled: !m.enabled, ...(children.length ? { children } : {}) };
    });
}

export function Shell() {
  const { me, clear } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  if (!me) return null;

  async function logout() {
    await api("/auth/logout", { method: "POST" }).catch(() => undefined);
    clear();
  }

  return (
    <Layout style={{ minHeight: "100vh" }}>
      <Layout.Sider width={240} theme="light">
        <div style={{ padding: 16, fontWeight: 600 }}>ProDash</div>
        <Menu
          mode="inline"
          selectedKeys={[location.pathname]}
          items={build(me.menus, null) as never}
          onClick={({ key }) => navigate(key)}
        />
      </Layout.Sider>
      <Layout>
        <Layout.Header style={{ background: "#fff", display: "flex", justifyContent: "flex-end", gap: 12, alignItems: "center" }}>
          <span data-testid="who">{me.ads_id}</span>
          <Button onClick={logout}>Sign out</Button>
        </Layout.Header>
        <Layout.Content style={{ padding: 24 }}><Outlet /></Layout.Content>
      </Layout>
    </Layout>
  );
}
