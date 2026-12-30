import React, { createContext, useContext, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  BrowserRouter,
  Link,
  NavLink,
  Navigate,
  Outlet,
  Route,
  Routes,
  useLocation,
  useNavigate,
} from "react-router-dom";
import {
  Alert,
  Button,
  ConfigProvider,
  Form,
  Input,
  Skeleton,
  message,
} from "antd";
import {
  AudioLines,
  LayoutDashboard,
  Mic,
  UserRound,
  SlidersHorizontal,
  LogOut,
  UsersRound,
  ListOrdered,
  ChevronRight,
  Menu,
} from "lucide-react";
import { motion } from "framer-motion";
import { api, errorText } from "./api";
import { Dashboard, Profile, Prepare } from "./student";
import { Session } from "./session";
import { Overview, Candidates, Detail, Settings } from "./hr";
import "./style.css";
export const Auth = createContext(null);
export function useAuth() {
  return useContext(Auth);
}
export function Logo() {
  return (
    <div className="logo">
      <i>
        <AudioLines size={22} />
      </i>
      Cadence
    </div>
  );
}
function Provider({ children }) {
  const [user, setUser] = useState(null),
    [busy, setBusy] = useState(true),
    [error, setError] = useState("");
  async function restore() {
    setBusy(true);
    setError("");
    try {
      if (sessionStorage.session) setUser((await api.get("/auth/me")).data);
    } catch (e) {
      if ([401, 422].includes(e.response?.status))
        sessionStorage.removeItem("session");
      else setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    restore();
    const hook = api.interceptors.response.use(
      (r) => r,
      (e) => {
        if (e.response?.status === 401 && sessionStorage.session) {
          sessionStorage.removeItem("session");
          setUser(null);
        }
        return Promise.reject(e);
      },
    );
    return () => api.interceptors.response.eject(hook);
  }, []);
  async function logout() {
    try {
      await api.post("/auth/logout");
      sessionStorage.removeItem("session");
      setUser(null);
    } catch (e) {
      message.error(errorText(e));
    }
  }
  if (busy) return <Skeleton active />;
  if (error)
    return (
      <Alert
        type="error"
        message={error}
        action={<Button onClick={restore}>Retry</Button>}
      />
    );
  return (
    <Auth.Provider value={{ user, setUser, logout }}>{children}</Auth.Provider>
  );
}
function Gate({ role }) {
  const { user } = useAuth();
  return user?.role === role ? (
    <Outlet />
  ) : (
    <Navigate replace to={role === "admin" ? "/hr/login" : "/login"} />
  );
}
function Login({ admin = false, register = false }) {
  const { user, setUser } = useAuth(),
    nav = useNavigate(),
    [err, setErr] = useState(""),
    [busy, setBusy] = useState(false);
  useEffect(() => setErr(""), [admin, register]);
  if (user)
    return <Navigate replace to={user.role === "admin" ? "/hr" : "/student"} />;
  async function submit(values) {
    setBusy(true);
    setErr("");
    try {
      if (register) {
        await api.post("/auth/register", values);
        message.success("Account created. Sign in to continue.");
        nav("/login");
      } else {
        const { data } = await api.post("/auth/login", {
          ...values,
          portal: admin ? "admin" : "student",
        });
        sessionStorage.setItem("session", data.token);
        setUser(data.user);
        nav(admin ? "/hr" : "/student");
      }
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="auth">
      <aside>
        <Logo />
        <div>
          <span className="eyebrow">INTERVIEW STUDIO</span>
          <h1>
            {admin ? "Recruitment workspace" : "Your interview workspace"}
          </h1>
          <p>
            {admin
              ? "Review interviews, compare evidence and manage candidate decisions."
              : "Prepare with your resume, answer by voice and track your interview."}
          </p>
          <Wave />
        </div>
        <small>Student screening platform</small>
      </aside>
      <main>
        <motion.section
          key={admin + "-" + register}
          initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
        >
          <span className="eyebrow">
            {admin ? "HR PORTAL" : "STUDENT PORTAL"}
          </span>
          <h1>{register ? "Create an account" : "Welcome back"}</h1>
          <p>
            {register
              ? "Register your student details to get started."
              : "Sign in to continue to your workspace."}
          </p>
          {err && <Alert type="error" message={err} />}
          <Form layout="vertical" onFinish={submit}>
            {register && <Field name="name" label="Full name" />}
            <Field name="email" label="Email address" type="email" />
            {register && <Field name="roll" label="Roll number" />}
            <Field
              name="password"
              label="Password"
              password
              min={register ? 10 : 1}
            />
            {register && (
              <Field name="confirm" label="Confirm password" password />
            )}
            <Button block type="primary" htmlType="submit" loading={busy}>
              {register ? "Create account" : "Sign in"}{" "}
              <ChevronRight size={16} />
            </Button>
          </Form>
          <div className="authlinks">
            {register ? (
              <Link to="/login">Already registered? Sign in</Link>
            ) : (
              !admin && <Link to="/register">Create student account</Link>
            )}
            <Link to={admin ? "/login" : "/hr/login"}>
              {admin ? "Student sign in" : "HR sign in"}
            </Link>
          </div>
        </motion.section>
      </main>
    </div>
  );
}
export function Field({ name, label, password, type, min = 1 }) {
  return (
    <Form.Item
      name={name}
      label={label}
      rules={[
        { required: true },
        { min },
        ...(type === "email" ? [{ type: "email" }] : []),
      ]}
    >
      {password ? (
        <Input.Password
          autoComplete={name === "oldPassword" ? "current-password" : "off"}
        />
      ) : (
        <Input type={type} />
      )}
    </Form.Item>
  );
}
export function Wave() {
  return (
    <div aria-hidden="true" className="wave">
      {Array.from({ length: 48 }, (_, i) => (
        <b
          key={i}
          style={{
            height:
              12 + Math.abs(Math.sin(i * 0.51) * Math.cos(i * 0.13)) * 88 + "%",
          }}
        />
      ))}
    </div>
  );
}
function Shell({ admin = false }) {
  const { user, logout } = useAuth(),
    [open, setOpen] = useState(false),
    loc = useLocation();
  const base = admin ? "/hr" : "/student";
  const links = admin
    ? [
        [base, "Overview", LayoutDashboard],
        [base + "/candidates", "Candidates", UsersRound],
        [base + "/ranks", "Rank list", ListOrdered],
        [base + "/settings", "Settings", SlidersHorizontal],
      ]
    : [
        [base, "Dashboard", LayoutDashboard],
        [base + "/prepare", "Interview panel", Mic],
        [base + "/profile", "Profile", UserRound],
        [base + "/settings", "Settings", SlidersHorizontal],
      ];
  useEffect(() => setOpen(false), [loc.pathname]);
  return (
    <div className={"shell " + (open ? "open" : "")}>
      <aside>
        <Logo />
        <small>{admin ? "RECRUITMENT" : "STUDENT WORKSPACE"}</small>
        {links.map(([to, label, Icon]) => (
          <NavLink key={to} to={to} end={to === base}>
            <Icon size={18} />
            {label}
          </NavLink>
        ))}
        <button onClick={logout}>
          <LogOut size={18} />
          Log out
        </button>
      </aside>
      <div className="workspace">
        <header>
          <button aria-label="Toggle navigation" onClick={() => setOpen(!open)}>
            <Menu size={19} />
          </button>
          <span>{admin ? "HR portal" : "Student portal"}</span>
          <div className="identity">
            <i>{user.name.slice(0, 1)}</i>
            {user.name}
          </div>
        </header>
        <main>
          <Outlet />
        </main>
      </div>
    </div>
  );
}
function App() {
  return (
    <ConfigProvider
      theme={{
        token: {
          colorPrimary: "#4f54ca",
          borderRadius: 9,
          fontFamily: "Inter, Segoe UI, sans-serif",
          controlHeight: 40,
        },
      }}
    >
      <BrowserRouter>
        <Provider>
          <Routes>
            <Route path="/login" element={<Login />} />
            <Route path="/register" element={<Login register />} />
            <Route path="/hr/login" element={<Login admin />} />
            <Route element={<Gate role="student" />}>
              <Route path="/session/:id" element={<Session />} />
              <Route path="/student" element={<Shell />}>
                <Route index element={<Dashboard />} />
                <Route path="prepare" element={<Prepare />} />
                <Route path="profile" element={<Profile />} />
                <Route path="settings" element={<Profile edit />} />
              </Route>
            </Route>
            <Route element={<Gate role="admin" />}>
              <Route path="/hr" element={<Shell admin />}>
                <Route index element={<Overview />} />
                <Route path="candidates" element={<Candidates />} />
                <Route path="candidates/:id" element={<Detail />} />
                <Route path="ranks" element={<Candidates ranks />} />
                <Route path="settings" element={<Settings />} />
              </Route>
            </Route>
            <Route path="*" element={<Navigate to="/login" replace />} />
          </Routes>
        </Provider>
      </BrowserRouter>
    </ConfigProvider>
  );
}
createRoot(document.getElementById("root")).render(<App />);
