import React, { useEffect, useState } from "react";
import { Alert, Button, Skeleton, Tag } from "antd";
import { api, errorText } from "./api";
export function useLoad(url) {
  const [data, set] = useState(null),
    [error, fail] = useState(""),
    [seq, bump] = useState(0);
  useEffect(() => {
    let active = true;
    fail("");
    set(null);
    api
      .get(url)
      .then((r) => active && set(r.data))
      .catch((e) => active && fail(errorText(e)));
    return () => {
      active = false;
    };
  }, [url, seq]);
  return { data, error, reload: () => bump((v) => v + 1) };
}
export function Wait({ load }) {
  return load.error ? (
    <Alert
      type="error"
      message={load.error}
      action={<Button onClick={load.reload}>Retry</Button>}
    />
  ) : (
    <Skeleton active />
  );
}
export function Status({ value }) {
  return (
    <Tag
      color={
        {
          Completed: "green",
          Submitted: "green",
          Terminated: "red",
          Active: "blue",
          Ready: "cyan",
          Shortlisted: "green",
          Rejected: "red",
        }[value]
      }
    >
      {value || "Pending"}
    </Tag>
  );
}
export function Heading({ group, title, children }) {
  return (
    <div className="heading">
      <div>
        <small className="eyebrow">{group}</small>
        <h1>{title}</h1>
      </div>
      {children}
    </div>
  );
}
