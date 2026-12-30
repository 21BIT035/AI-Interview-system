import React, { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  Alert,
  Button,
  Card,
  Checkbox,
  Collapse,
  Descriptions,
  Empty,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Space,
  Switch,
  Table,
  Tag,
  message,
} from "antd";
import { ArrowDownToLine, ArrowUpRight, UsersRound } from "lucide-react";
import { api, date, download, errorText } from "./api";
import { Heading, Status, Wait, useLoad } from "./shared";
function Bars({ title, values }) {
  const max = Math.max(1, ...Object.values(values));
  return (
    <Card title={title}>
      {Object.keys(values).length ? (
        Object.entries(values).map(([k, v], i) => (
          <div className="bar" key={k}>
            <div>
              {k}
              <b>{v}</b>
            </div>
            <span>
              <i
                style={{
                  width: (100 * v) / max + "%",
                  background: ["#555ac7", "#6d84d4", "#3d9c96", "#af8bc4"][
                    i % 4
                  ],
                }}
              />
            </span>
          </div>
        ))
      ) : (
        <Empty description="No interviews yet" />
      )}
    </Card>
  );
}
export function Overview() {
  const load = useLoad("/admin/dashboard");
  if (!load.data) return <Wait load={load} />;
  const { metrics, status, scores, roles } = load.data;
  return (
    <>
      <Heading group="HR WORKSPACE" title="Recruitment overview">
        <Link to="/hr/candidates">
          <Button type="primary">
            View candidates <ArrowUpRight size={15} />
          </Button>
        </Link>
      </Heading>
      <div className="metrics hrmetrics">
        {Object.entries(metrics).map(([k, v]) => (
          <div key={k}>
            <small>{k === "Average" ? "Average score" : k}</small>
            <strong>
              {v ?? "—"}
              {k === "Average" && v != null ? "%" : ""}
            </strong>
          </div>
        ))}
      </div>
      <div className="charts">
        <Bars title="Interview status" values={status} />
        <Bars title="Score distribution (%)" values={scores} />
        <Bars title="Candidates by role" values={roles} />
      </div>
    </>
  );
}
const states = [
  "Registered",
  "Generating",
  "Generation failed",
  "Ready",
  "Active",
  "Awaiting submission",
  "Completed",
  "Submitted",
  "Terminated",
];
export function Candidates({ ranks = false }) {
  const [filter, setFilter] = useState({}),
    [page, setPage] = useState(1),
    [selected, setSelected] = useState([]),
    [decision, setDecision] = useState(null),
    [busy, setBusy] = useState(false);
  const query = new URLSearchParams({ ...filter, page, size: 15 }).toString(),
    load = useLoad(
      "/admin/" + (ranks ? "rank-list" : "candidates") + "?" + query,
    );
  const rows = load.data?.items || [];
  function pick(k, v) {
    setFilter((f) => ({ ...f, [k]: v ?? "" }));
    setPage(1);
    setSelected([]);
  }
  useEffect(() => {
    setSelected([]);
    setFilter({});
    setPage(1);
  }, [ranks]);
  async function decide() {
    setBusy(true);
    const results = await Promise.allSettled(
      selected.map((id) =>
        api.post("/admin/candidates/" + id + "/" + decision),
      ),
    );
    const failed = results.filter((r) => r.status === "rejected");
    if (failed.length)
      message.error(failed.length + " failed: " + errorText(failed[0].reason));
    if (results.length > failed.length)
      message.success(
        results.length -
          failed.length +
          " decisions recorded. Check email status for delivery.",
      );
    setBusy(false);
    setDecision(null);
    setSelected([]);
    load.reload();
  }
  const cols = [
    { title: "#", render: (_, r, i) => (page - 1) * 15 + i + 1 },
    { title: "Rank", dataIndex: "rank", render: (x) => x ?? "—" },
    {
      title: "Candidate",
      dataIndex: "name",
      render: (v, r) =>
        r.id ? <Link to={"/hr/candidates/" + r.id}>{v}</Link> : v,
    },
    { title: "Roll number", dataIndex: "roll" },
    { title: "Role", dataIndex: "position" },
    { title: "Marks", dataIndex: "total", render: (v) => v ?? "—" },
    { title: "Score %", dataIndex: "percentage" },
    { title: "Status", render: (_, r) => <Status value={r.status} /> },
  ];
  if (!ranks)
    cols.push(
      { title: "Email", dataIndex: "email" },
      {
        title: "Resume",
        render: (_, r) =>
          r.id && (
            <Button
              type="link"
              onClick={() =>
                download(
                  "/admin/candidates/" + r.id + "/resume",
                  r.resume,
                ).catch((e) => message.error(errorText(e)))
              }
            >
              Download
            </Button>
          ),
      },
      { title: "Interview date", render: (_, r) => date(r.date) },
      { title: "Communication / 10", dataIndex: "communication" },
      {
        title: "Camera required",
        render: (_, r) => (r.id ? (r.camera ? "Yes" : "No") : "—"),
      },
      { title: "Tab violations", dataIndex: "tabs" },
      { title: "Selection", dataIndex: "selection" },
      { title: "Email status", dataIndex: "emailState" },
      {
        title: "Action",
        render: (_, r) =>
          r.id ? <Link to={"/hr/candidates/" + r.id}>Review</Link> : "—",
      },
    );
  return (
    <>
      <Heading
        group="CANDIDATE MANAGEMENT"
        title={ranks ? "Rank list" : "Candidates"}
      />
      <Card>
        <div className="filters">
          <Input.Search
            allowClear
            placeholder="Name, roll number or email"
            onSearch={(v) => pick("search", v)}
          />
          <Input
            placeholder="Exact role (all if empty)"
            value={filter.role || ""}
            onChange={(e) => pick("role", e.target.value)}
          />
          <Select
            allowClear
            placeholder="All statuses"
            options={states.map((value) => ({ value }))}
            onChange={(v) => pick("status", v)}
          />
          <InputNumber
            placeholder="Min marks"
            min={0}
            onChange={(v) => pick("min", v)}
          />
          <InputNumber
            placeholder="Max marks"
            min={0}
            onChange={(v) => pick("max", v)}
          />
          <Select
            value={filter.order || "desc"}
            options={[
              { value: "desc", label: "Highest marks first" },
              { value: "asc", label: "Lowest marks first" },
            ]}
            onChange={(v) => pick("order", v)}
          />
        </div>
        {!ranks && (
          <div className="actions">
            <Button
              disabled={!selected.length}
              onClick={() => setDecision("shortlist")}
            >
              Shortlist selected
            </Button>
            <Button
              disabled={!selected.length}
              onClick={() => setDecision("reject")}
            >
              Reject selected
            </Button>
            {["csv", "xlsx"].map((ext) => (
              <Button
                key={ext}
                onClick={() =>
                  download("/admin/candidates/export", "candidates." + ext, {
                    ...filter,
                    format: ext,
                  }).catch((e) => message.error(errorText(e)))
                }
              >
                <ArrowDownToLine size={14} />
                {ext.toUpperCase()}
              </Button>
            ))}
          </div>
        )}
        {load.error && <Wait load={load} />}
        <Table
          size="middle"
          rowKey={(r) => r.id || r.email}
          loading={!load.data && !load.error}
          dataSource={rows}
          columns={cols}
          scroll={{ x: "max-content" }}
          rowSelection={
            ranks
              ? undefined
              : {
                  selectedRowKeys: selected,
                  onChange: setSelected,
                  getCheckboxProps: (r) => ({
                    disabled: ![
                      "Completed",
                      "Submitted",
                      "Terminated",
                    ].includes(r.status),
                  }),
                }
          }
          pagination={{
            current: page,
            pageSize: 15,
            total: load.data?.total || 0,
            onChange: (p) => {
              setPage(p);
              setSelected([]);
            },
            showSizeChanger: false,
          }}
        />
      </Card>
      <Modal
        open={!!decision}
        title={"Confirm " + (decision || "decision")}
        onCancel={() => setDecision(null)}
        onOk={decide}
        confirmLoading={busy}
        okText="Confirm and queue emails"
      >
        <p>
          Update {selected.length} selected candidate(s) and send the
          corresponding HR email to their registered addresses?
        </p>
      </Modal>
    </>
  );
}
function Facts({ pairs }) {
  return (
    <Descriptions
      column={{ xs: 1, md: 2 }}
      items={pairs.map(([label, v]) => ({
        key: label,
        label,
        children: v ?? "—",
      }))}
    />
  );
}
export function Detail() {
  const { id } = useParams(),
    load = useLoad("/admin/candidates/" + id),
    [editing, setEditing] = useState(null),
    [decision, setDecision] = useState(null),
    [busy, setBusy] = useState(false);
  useEffect(() => {
    if (
      !["Queued", "Retrying"].includes(load.data?.evaluation) ||
      decision ||
      editing
    )
      return;
    const timer = setTimeout(load.reload, 2500);
    return () => clearTimeout(timer);
  }, [load.data, decision, editing]);
  if (!load.data) return <Wait load={load} />;
  const r = load.data,
    report = r.report,
    base = "/admin/candidates/" + id;
  async function run(fn) {
    setBusy(true);
    try {
      await fn();
      message.success("Saved");
      setEditing(null);
      setDecision(null);
      load.reload();
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <Heading group="CANDIDATE REPORT" title={r.name}>
        <Button
          onClick={() =>
            download(base + "/resume", r.resume).catch((e) =>
              message.error(errorText(e)),
            )
          }
        >
          Download resume
        </Button>
      </Heading>
      <div className="actions">
        <Status value={r.status} />
        <Tag>{r.position}</Tag>
        <Tag>{r.selection || "Decision pending"}</Tag>
        <Button onClick={load.reload}>Refresh report</Button>
      </div>
      <Card title="Interview details">
        <Facts
          pairs={[
            ["Email", r.email],
            ["Roll number", r.roll],
            ["Registered", date(r.registered)],
            ["Interview started", date(r.start)],
            ["Interview ended", date(r.end)],
            [
              "Duration",
              r.end && r.start ? Math.round(r.end - r.start) + " seconds" : "—",
            ],
            [
              "Camera",
              r.cameraVerified
                ? "Verified at start"
                : r.camera
                  ? "Required"
                  : "Testing mode",
            ],
            ["Evaluation", r.evaluation],
            ["Email status", r.emailState],
          ]}
        />
        <div className="actions">
          {r.history.map((h) => (
            <Link key={h.id} to={"/hr/candidates/" + h.id}>
              Attempt {h.attempt}
            </Link>
          ))}
        </div>
      </Card>
      <Card title="Overall evaluation">
        {report ? (
          <>
            <Facts
              pairs={[
                ["Marks", report.total + " / " + report.maximum],
                ["Percentage", report.percentage + "%"],
                ["Rank", r.rank],
                ["Performance", report.performance],
                ["Answered", report.answered],
                ["Unanswered", report.unanswered],
                ["Communication", report.communication + " / 10"],
                ["Technical knowledge", report.technical + " / 10"],
              ]}
            />
            <p>{report.feedback}</p>
            <small>
              AI scores are screening recommendations. HR reviews the evidence
              and makes the selection decision.
            </small>
          </>
        ) : (
          <Empty
            description={r.evaluation || "Interview has not been evaluated"}
          />
        )}
      </Card>
      <Card title="Questions and answers">
        <Collapse
          items={r.questions.map((q, i) => ({
            key: q.id,
            label: i + 1 + ". " + q.text,
            extra: (
              <Tag>
                {q.grade ? q.grade.marks + " / " + r.policy.marks : q.status}
              </Tag>
            ),
            children: (
              <>
                <strong>Candidate answer</strong>
                <p className="preserve">{q.answer || "Unanswered"}</p>
                <p>
                  <b>Evaluation criteria</b> · {q.criteria}
                </p>
                <p>
                  {q.duration} seconds · {q.status}
                </p>
                {q.grade && (
                  <>
                    <Facts
                      pairs={[
                        "relevance",
                        "technical",
                        "communication",
                        "completeness",
                      ].map((k) => [k, q.grade[k] + " / 10"])}
                    />
                    <p>{q.grade.feedback}</p>
                    <small>Original AI marks · {q.grade.aiMarks}</small>
                  </>
                )}
                {report && (
                  <div>
                    <Button onClick={() => setEditing(q)}>
                      Override marks
                    </Button>
                  </div>
                )}
              </>
            ),
          }))}
        />
      </Card>
      <Card title="Monitoring and audit history">
        {[...r.violations.map((v) => ({ ...v, event: v.kind })), ...r.audit]
          .sort((a, b) => b.time - a.time)
          .map((v, i) => (
            <p key={i}>
              {date(v.time)} · {v.event} {v.actor && " · " + v.actor}{" "}
              {v.question && " · " + v.question}{" "}
              {v.reason && " · " + v.old + " → " + v.new + " · " + v.reason}
            </p>
          ))}
        {!r.audit.length && !r.violations.length && (
          <Empty description="No recorded events" />
        )}
      </Card>
      {["Completed", "Submitted", "Terminated"].includes(r.status) && (
        <div className="actions">
          {["shortlist", "reject", "retake"].map((x) => (
            <Button
              key={x}
              disabled={x === "retake" && r.retakeGranted}
              onClick={() => setDecision(x)}
            >
              {x === "retake"
                ? "Authorize retake"
                : x === "reject"
                  ? "Reject"
                  : "Shortlist"}
            </Button>
          ))}
          {["Failed", "Unconfirmed"].includes(r.emailState) && (
            <Button onClick={() => setDecision("retry")}>Retry email</Button>
          )}
        </div>
      )}
      <Modal
        open={!!decision}
        title="Confirm action"
        okText="Confirm"
        confirmLoading={busy}
        onCancel={() => setDecision(null)}
        onOk={() =>
          run(() =>
            decision === "retry"
              ? api.post("/admin/email/retry", { id })
              : api.post(base + "/" + decision),
          )
        }
      >
        <p>
          {decision === "retake"
            ? "Authorize another attempt under the current retake policy?"
            : decision === "retry"
              ? "Check the SMTP log first if delivery is unconfirmed. Queue this email again?"
              : "Record this decision and queue the " +
                decision +
                " email for " +
                r.email +
                "?"}
        </p>
      </Modal>
      <Modal
        open={!!editing}
        footer={null}
        destroyOnClose
        onCancel={() => setEditing(null)}
        title="Override question marks"
      >
        <Form
          layout="vertical"
          initialValues={{ marks: editing?.grade.marks }}
          onFinish={(v) =>
            run(() =>
              api.put(base + "/marks", {
                ...v,
                version: r.version,
                questionId: editing.id,
              }),
            )
          }
        >
          <Form.Item
            label="Reviewed marks"
            name="marks"
            rules={[{ required: true }]}
          >
            <InputNumber min={0} max={r.policy.marks} precision={2} />
          </Form.Item>
          <Form.Item
            name="reason"
            label="Reason for change"
            rules={[{ required: true }]}
          >
            <Input.TextArea maxLength={500} />
          </Form.Item>
          <Button loading={busy} type="primary" htmlType="submit">
            Save reviewed marks
          </Button>
        </Form>
      </Modal>
    </>
  );
}
const labels = {
  count: "Total questions",
  seconds: "Seconds per question",
  minutes: "Total duration (minutes)",
  camera: "Require camera",
  fullscreen: "Require fullscreen",
  tab: "Enforce tab switching",
  focus: "Enforce window focus",
  retakes: "Enable HR-authorized retakes",
  maxRetakes: "Maximum retakes",
  autoSubmit: "Submit automatically at deadline",
  marks: "Maximum marks per question",
  visible: "Show results to students",
  model: "Groq text model",
  violationAction: "Monitoring action",
  speech: "Transcription service",
  language: "Voice language",
  rate: "Reading speed",
};
export function Settings() {
  const load = useLoad("/admin/settings"),
    [busy, setBusy] = useState(false);
  if (!load.data) return <Wait load={load} />;
  const { policy, smtp } = load.data;
  async function save(v) {
    setBusy(true);
    try {
      await api.put("/admin/settings", v);
      message.success("Configuration saved");
      load.reload();
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <Heading group="ADMINISTRATION" title="Platform settings" />
      <Card title="Interview, voice and evaluation">
        <p>
          Changes apply to new attempts. Result visibility applies immediately.
        </p>
        <Form layout="vertical" initialValues={policy} onFinish={save}>
          <div className="settingsgrid">
            {Object.entries(labels).map(([k, label]) => (
              <Form.Item
                key={k}
                name={k}
                label={label}
                valuePropName={
                  typeof policy[k] === "boolean" ? "checked" : "value"
                }
                rules={
                  typeof policy[k] === "boolean" ? [] : [{ required: true }]
                }
              >
                {typeof policy[k] === "boolean" ? (
                  <Switch />
                ) : typeof policy[k] === "number" ? (
                  <InputNumber step={k === "rate" ? 0.1 : 1} />
                ) : ["speech", "violationAction"].includes(k) ? (
                  <Select
                    options={(k === "speech"
                      ? ["browser", "groq"]
                      : ["Terminated", "Submitted"]
                    ).map((value) => ({ value }))}
                  />
                ) : (
                  <Input />
                )}
              </Form.Item>
            ))}
          </div>
          <Form.Item noStyle shouldUpdate>
            {({ getFieldValue }) => (
              <p>
                Total maximum marks ·{" "}
                {getFieldValue("count") * getFieldValue("marks")}
              </p>
            )}
          </Form.Item>
          <Button type="primary" htmlType="submit" loading={busy}>
            Save interview settings
          </Button>
        </Form>
      </Card>
      <Card title="Email delivery">
        <Form
          initialValues={{ ...smtp, port: Number(smtp.port) }}
          layout="vertical"
          onFinish={(val) => save({ smtp: val })}
        >
          <div className="settingsgrid">
            {["host", "port", "username", "password", "sender", "security"].map(
              (k) => (
                <Form.Item key={k} name={k} label={"SMTP " + k}>
                  {k === "password" ? (
                    <Input.Password
                      autoComplete="new-password"
                      placeholder={
                        smtp.passwordConfigured
                          ? "Configured · leave blank to keep"
                          : "Enter credential"
                      }
                    />
                  ) : k === "port" ? (
                    <InputNumber min={1} max={65535} />
                  ) : k === "security" ? (
                    <Select
                      options={["STARTTLS", "SSL"].map((value) => ({ value }))}
                    />
                  ) : (
                    <Input />
                  )}
                </Form.Item>
              ),
            )}
          </div>
          <Button type="primary" htmlType="submit" loading={busy}>
            Save email settings
          </Button>
        </Form>
      </Card>
    </>
  );
}
