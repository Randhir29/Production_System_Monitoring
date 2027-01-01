import { Alert, Button, Card, Form, Input } from "antd";
import { useState } from "react";
import { api } from "../api/client";
import { Me, useAuth } from "../stores/auth";

export function Login() {
  const [error, setError] = useState<string | null>(null);
  const { setToken, setMe } = useAuth();

  async function submit(values: { ads_id: string; password: string }) {
    setError(null);
    try {
      const tokens = await api<{ access_token: string }>("/auth/login", { method: "POST", body: JSON.stringify(values) });
      setToken(tokens.access_token);
      setMe(await api<Me>("/auth/me"));
    } catch (e) {
      setError((e as Error).message);
    }
  }

  return (
    <Card title="ProDash" style={{ maxWidth: 360, margin: "15vh auto" }}>
      <Form layout="vertical" onFinish={submit}>
        <Form.Item name="ads_id" label="ADS ID" rules={[{ required: true }]}><Input autoFocus /></Form.Item>
        <Form.Item name="password" label="Password" rules={[{ required: true }]}><Input.Password /></Form.Item>
        {error && <Alert type="error" message={error} style={{ marginBottom: 12 }} />}
        <Button type="primary" htmlType="submit" block>Sign in</Button>
      </Form>
    </Card>
  );
}
