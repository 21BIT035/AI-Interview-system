import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Button,
  Card,
  Descriptions,
  Empty,
  Form,
  Input,
  Select,
  Table,
  Upload,
  Alert,
  message,
} from "antd";
import {
  Mic,
  FileUp,
  Clock3,
  CalendarDays,
  Activity,
  ArrowRight,
} from "lucide-react";
import { api, date, errorText } from "./api";
import { Field, Wave, useAuth } from "./main";
import { Heading, Status, Wait, useLoad } from "./shared";
const roles = [
  "Software engineer",
  "Data analyst",
  "Frontend developer",
  "QA engineer",
  "Mechanical engineer",
  "Other",
];
const closed = (s) => ["Completed", "Terminated", "Submitted"].includes(s);
function History({ rows }) {
  return (
    <Table
      size="small"
      rowKey="id"
      scroll={{ x: 500 }}
      dataSource={rows}
      pagination={{ pageSize: 6, hideOnSinglePage: true }}
      columns={[
        { title: "Role", dataIndex: "role" },
        {
          title: "Interview date",
          render: (_, r) => date(r.start || r.created),
        },
        { title: "Status", render: (_, r) => <Status value={r.status} /> },
        {
          title: "Result",
          render: (_, r) =>
            r.result ? r.result.total + " / " + r.result.maximum : "—",
        },
      ]}
      locale={{ emptyText: <Empty description="No interviews yet" /> }}
    />
  );
}
function Identity({ user }) {
  return (
    <Descriptions
      column={1}
      items={[
        ["Full name", user.name],
        ["Roll number", user.roll],
        ["Email address", user.email],
        ["Registered", date(user.registered)],
      ].map(([label, children]) => ({ key: label, label, children }))}
    />
  );
}
export function Dashboard() {
  const load = useLoad("/student/dashboard");
  if (!load.data) return <Wait load={load} />;
  const { user, interviews } = load.data,
    latest = interviews[0];
  return (
    <>
      <Heading
        group="STUDENT WORKSPACE"
        title={"Welcome, " + user.name.split(" ")[0]}
      />
      <section className="hero">
        <div>
          <small>INTERVIEW PANEL</small>
          <h2>{latest ? latest.role : "Start your first interview"}</h2>
          <p>
            {latest
              ? "View the status and details of your latest interview."
              : "Choose a role and upload your resume to prepare your questions."}
          </p>
          <Link to="/student/prepare">
            <Button>
              {latest ? "Open interview panel" : "Start interview"}{" "}
              <ArrowRight size={15} />
            </Button>
          </Link>
        </div>
        <Wave />
      </section>
      <div className="metrics">
        {[
          [Activity, "Latest status", latest?.status || "Not started"],
          [
            CalendarDays,
            "Interview date",
            latest ? date(latest.start || latest.created) : "Unscheduled",
          ],
          [
            Clock3,
            "Duration",
            latest ? latest.minutes + " minutes" : "Set at preparation",
          ],
        ].map(([I, k, v]) => (
          <div key={k}>
            <I />
            <small>{k}</small>
            <strong>{v}</strong>
          </div>
        ))}
      </div>
      <section className="split">
        <Card title="Registration details">
          <Identity user={user} />
        </Card>
        <Card title="Before your interview">
          <ol>
            <li>Choose a role and upload a readable resume.</li>
            <li>Test your microphone and any required camera.</li>
            <li>
              Stay in the interview tab and review each transcript before
              continuing.
            </li>
          </ol>
        </Card>
      </section>
      <Card title="Interview history">
        <History rows={interviews} />
      </Card>
    </>
  );
}
export function Profile({ edit = false }) {
  const load = useLoad("/student/dashboard"),
    { setUser } = useAuth(),
    [busy, setBusy] = useState(false);
  if (!load.data) return <Wait load={load} />;
  const { user, interviews } = load.data;
  async function update(values) {
    setBusy(true);
    try {
      await api.put("/student/profile", values);
      if (values.password) {
        sessionStorage.removeItem("session");
        setUser(null);
        message.success("Password changed. Sign in again.");
      } else {
        setUser({ ...user, ...values });
        load.reload();
        message.success("Profile updated");
      }
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <Heading
        group="YOUR ACCOUNT"
        title={edit ? "Account settings" : "Student profile"}
      />
      {edit ? (
        <div className="split">
          <Card title="Display name">
            <Form
              layout="vertical"
              initialValues={{ name: user.name }}
              onFinish={update}
            >
              <Field name="name" label="Full name" />
              <Button type="primary" loading={busy} htmlType="submit">
                Save name
              </Button>
            </Form>
          </Card>
          <Card title="Change password">
            <Form layout="vertical" onFinish={update}>
              <Field name="oldPassword" label="Current password" password />
              <Field name="password" label="New password" min={10} password />
              <Button loading={busy} htmlType="submit">
                Update password
              </Button>
            </Form>
          </Card>
        </div>
      ) : (
        <>
          <Card title="Registration details">
            <Identity user={user} />
          </Card>
          <Card title="Interview history">
            <History rows={interviews} />
          </Card>
        </>
      )}
    </>
  );
}
export function Prepare() {
  const load = useLoad("/student/dashboard"),
    nav = useNavigate(),
    [file, setFile] = useState(null),
    [busy, setBusy] = useState(false),
    [err, setErr] = useState("");
  if (!load.data) return <Wait load={load} />;
  const { user, interviews } = load.data,
    latest = interviews[0];
  if (
    latest &&
    latest.status !== "Generation failed" &&
    (!closed(latest.status) || !latest.retakeGranted)
  )
    return (
      <>
        <Heading group="INTERVIEW PANEL" title={latest.role} />
        <Card>
          <Status value={latest.status} />
          <p>
            {closed(latest.status)
              ? "This attempt is closed. HR can authorize a retake."
              : "Continue your current interview attempt."}
          </p>
          {!closed(latest.status) && (
            <Link to={"/session/" + latest.id}>
              <Button type="primary">Continue</Button>
            </Link>
          )}
        </Card>
      </>
    );
  async function prepare(v) {
    if (!file) {
      setErr("Choose your resume.");
      return;
    }
    setBusy(true);
    setErr("");
    try {
      const form = new FormData();
      form.append("resume", file);
      form.append("role", v.role === "Other" ? v.custom : v.role);
      const { data } = await api.post("/interviews/prepare", form);
      nav("/session/" + data.id);
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <Heading group="INTERVIEW PANEL" title="Interview preparation" />
      <Card className="narrow">
        {latest?.status === "Generation failed" && (
          <Alert
            type="warning"
            message="Generation failed. You can retry with the same resume."
          />
        )}
        <Form layout="vertical" onFinish={prepare}>
          <div className="split">
            {[
              ["Full name", user.name],
              ["Roll number", user.roll],
              ["Email address", user.email],
            ].map(([label, v]) => (
              <Form.Item key={label} label={label}>
                <Input disabled value={v} />
              </Form.Item>
            ))}
          </div>
          <Form.Item
            name="role"
            label="Interview role"
            rules={[{ required: true }]}
          >
            <Select options={roles.map((value) => ({ value }))} />
          </Form.Item>
          <Form.Item noStyle shouldUpdate>
            {({ getFieldValue }) =>
              getFieldValue("role") === "Other" && (
                <Field name="custom" label="Role title" />
              )
            }
          </Form.Item>
          <Form.Item label="Resume">
            <Upload.Dragger
              accept=".pdf,.doc,.docx"
              maxCount={1}
              beforeUpload={(f) => {
                if (f.size > 5 * 1024 * 1024) {
                  message.error("Maximum size is 5 MB");
                  return Upload.LIST_IGNORE;
                }
                setFile(f);
                return false;
              }}
              onRemove={() => setFile(null)}
            >
              <FileUp size={30} />
              <p>Choose or drop your resume</p>
              <small>PDF, DOC or DOCX · Up to 5 MB</small>
            </Upload.Dragger>
          </Form.Item>
          <p>
            Your name, role and resume text are sent to the AI provider to
            prepare role-specific questions.
          </p>
          {err && <Alert type="error" message={err} />}
          <div className="actions">
            <Button onClick={() => nav("/student")}>Cancel</Button>
            <Button type="primary" htmlType="submit" loading={busy}>
              Ready for interview
            </Button>
          </div>
        </Form>
      </Card>
    </>
  );
}
