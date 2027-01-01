import { Alert, Table } from "antd";
import { useEffect, useState } from "react";
import { api } from "../api/client";

interface Props {
  title: string;
  path: string;
  columns: { title: string; dataIndex: string }[];
  rowKey: string;
  pick?: (body: unknown) => Record<string, unknown>[];
}

const show = (value: unknown) => (typeof value === "object" && value !== null ? JSON.stringify(value) : String(value ?? ""));

export function ListPage({ title, path, columns, rowKey, pick }: Props) {
  const [rows, setRows] = useState<Record<string, unknown>[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<unknown>(path)
      .then((body) => setRows(pick ? pick(body) : (body as Record<string, unknown>[])))
      .catch((e: Error) => setError(e.message));
  }, [path, pick]);

  return (
    <>
      <h2>{title}</h2>
      {error && <Alert type="error" message={error} />}
      <Table
        size="small"
        rowKey={rowKey}
        dataSource={rows}
        columns={columns.map((c) => ({ ...c, render: show }))}
      />
    </>
  );
}
