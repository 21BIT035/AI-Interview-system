import React, { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  Alert,
  Button,
  Card,
  Input,
  Modal,
  Progress,
  Result,
  Skeleton,
  Spin,
  Tag,
} from "antd";
import { CheckCircle2, Mic, MicOff, Timer, Video } from "lucide-react";
import { motion } from "framer-motion";
import { api, errorText } from "./api";
import { Logo, useAuth } from "./main";
import { recordClips } from "./voice";
const terminal = (s) => ["Completed", "Submitted", "Terminated"].includes(s);
const format = (s) =>
  Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
export function Session() {
  const { id } = useParams(),
    base = "/interviews/" + id,
    nav = useNavigate(),
    { user } = useAuth();
  const [s, setS] = useState(null),
    [err, setErr] = useState(""),
    [t, setTime] = useState(0),
    [ready, setReady] = useState(false),
    [admitted, setAdmitted] = useState(false),
    [level, setLevel] = useState(0),
    [answer, setAnswer] = useState(""),
    [saved, setSaved] = useState(""),
    [listening, setListening] = useState(false),
    [busy, setBusy] = useState(false),
    [confirm, setConfirm] = useState(false);
  const live = useRef(null),
    stream = useRef(null),
    video = useRef(null),
    ctx = useRef(null),
    meter = useRef(null),
    rec = useRef(null),
    pendingVoice = useRef(null),
    draft = useRef({}),
    offset = useRef(0),
    active = useRef(false),
    mounted = useRef(true),
    lock = useRef(false),
    ending = useRef(false),
    timer = useRef(null),
    sync = useRef(Promise.resolve()),
    spoken = useRef(""),
    permission = useRef(null),
    guard = useRef(null),
    voiceError = useRef(false);
  const dkey = (q) => "draft-" + id + "-" + q;
  function stopVoice() {
    const r = rec.current;
    if (r) {
      try {
        r.stop();
      } catch {}
    }
    return pendingVoice.current || Promise.resolve();
  }
  function release() {
    window.speechSynthesis?.cancel();
    stopVoice();
    stream.current?.getTracks().forEach((track) => track.stop());
    stream.current = null;
    clearInterval(meter.current);
    ctx.current?.close().catch(() => {});
    ctx.current = null;
    if (permission.current) permission.current.onchange = null;
  }
  function apply(data) {
    if (!mounted.current) return;
    if (live.current && data.version < live.current.version) return;
    if (terminal(live.current?.status) && !terminal(data.status)) return;
    if (live.current?.index > data.index && data.status === "Active") return;
    const prev = live.current?.question?.id,
      q = data.question;
    if (q && prev !== q.id) {
      if (prev) sessionStorage.removeItem(dkey(prev));
      stopVoice();
      let local;
      try {
        local = JSON.parse(sessionStorage.getItem(dkey(q.id)));
      } catch {}
      draft.current =
        local && local.revision > q.revision
          ? local
          : { questionId: q.id, answer: q.answer, revision: q.revision };
      setAnswer(draft.current.answer);
      setSaved(
        local && local.revision > q.revision ? "Draft on this device" : "Saved",
      );
    }
    live.current = data;
    active.current = data.status === "Active";
    offset.current = data.serverTime - performance.now() / 1000;
    setTime(data.serverTime);
    setS(data);
    if (terminal(data.status) || data.status === "Awaiting submission") {
      active.current = false;
      release();
      if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
      if (prev) sessionStorage.removeItem(dkey(prev));
    }
  }
  async function refresh() {
    try {
      const { data } = await api.get(base + "/status");
      apply(data);
      return data;
    } catch (e) {
      if (mounted.current) setErr(errorText(e));
    }
  }
  useEffect(() => {
    mounted.current = true;
    refresh();
    let polling = false;
    const p = setInterval(async () => {
      if (
        polling ||
        lock.current ||
        terminal(live.current?.status) ||
        live.current?.status === "Generation failed"
      )
        return;
      polling = true;
      await refresh();
      polling = false;
    }, 1800);
    const clock = setInterval(
      () => setTime(performance.now() / 1000 + offset.current),
      220,
    );
    return () => {
      mounted.current = false;
      active.current = false;
      clearInterval(p);
      clearInterval(clock);
      clearTimeout(timer.current);
      release();
    };
  }, [id]);
  useEffect(() => {
    if (!terminal(s?.status)) return;
    const t = setTimeout(() => nav("/student", { replace: true }), 5500);
    return () => clearTimeout(t);
  }, [s?.status]);
  function persist() {
    if (!active.current || lock.current) return;
    const payload = { ...draft.current };
    sync.current = sync.current.then(async () => {
      if (!active.current || payload.questionId !== draft.current.questionId)
        return;
      try {
        await api.post(base + "/answers", payload);
        if (payload.revision === draft.current.revision) setSaved("Saved");
      } catch (e) {
        setSaved("Draft on this device · retrying");
        if (e.response?.status === 409) await refresh();
      }
    });
  }
  function edit(value) {
    if (!active.current) return;
    const d = {
      ...draft.current,
      answer: value.slice(0, 5000),
      revision: draft.current.revision + 1,
    };
    draft.current = d;
    sessionStorage.setItem(dkey(d.questionId), JSON.stringify(d));
    setAnswer(d.answer);
    setSaved("Saving…");
    clearTimeout(timer.current);
    timer.current = setTimeout(persist, 300);
  }
  useEffect(() => {
    const i = setInterval(() => {
      if (active.current && saved !== "Saved") persist();
    }, 2400);
    return () => clearInterval(i);
  }, [saved]);
  useEffect(() => {
    const q = s?.question;
    if (!q || s.status !== "Active" || spoken.current === q.id) return;
    spoken.current = q.id;
    const key = "spoken-" + id + "-" + q.id;
    if (sessionStorage.getItem(key)) return;
    if (!window.speechSynthesis) {
      setErr("Speech playback is unavailable. Read the displayed question.");
      return;
    }
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(q.text);
    u.lang = s.policy.language;
    u.rate = s.policy.rate;
    u.onerror = (e) => {
      if (!["canceled", "interrupted"].includes(e.error))
        setErr(
          "Voice playback failed. The current question is displayed below.",
        );
    };
    sessionStorage.setItem(key, "1");
    window.speechSynthesis.speak(u);
  }, [s?.question?.id]);
  function violation(kind, extra = {}, unloading = false) {
    if (!active.current || ending.current) return;
    const data = { ...draft.current, kind, ...extra };
    if (unloading) {
      fetch("/api" + base + "/violation", {
        method: "POST",
        keepalive: true,
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer " + sessionStorage.session,
        },
        body: JSON.stringify(data),
      }).catch(() => {});
      return;
    }
    if (guard.current === kind) return;
    guard.current = kind;
    api
      .post(base + "/violation", data)
      .then((r) => apply(r.data))
      .catch(async (e) => {
        if (e.response?.status === 409) {
          try {
            apply(
              (await api.post(base + "/violation", { kind, ...extra })).data,
            );
          } catch {
            await refresh();
          }
        } else setErr(errorText(e));
      })
      .finally(() => (guard.current = null));
  }
  useEffect(() => {
    let blurTimer;
    const hidden = () => {
        if (document.hidden) {
          clearTimeout(blurTimer);
          violation("tab_hidden");
        }
      },
      full = () => {
        if (!document.fullscreenElement) violation("fullscreen_exit");
      },
      blur = () => {
        clearTimeout(blurTimer);
        blurTimer = setTimeout(() => {
          if (!document.hidden && !document.hasFocus()) violation("focus_lost");
        }, 150);
      },
      leave = () => violation("page_left", {}, true),
      back = () => violation("page_left");
    document.addEventListener("visibilitychange", hidden);
    document.addEventListener("fullscreenchange", full);
    window.addEventListener("blur", blur);
    window.addEventListener("pagehide", leave);
    window.addEventListener("popstate", back);
    return () => {
      clearTimeout(blurTimer);
      document.removeEventListener("visibilitychange", hidden);
      document.removeEventListener("fullscreenchange", full);
      window.removeEventListener("blur", blur);
      window.removeEventListener("pagehide", leave);
      window.removeEventListener("popstate", back);
    };
  }, [id]);
  async function devices() {
    setErr("");
    setReady(false);
    setAdmitted(false);
    release();
    setBusy(true);
    try {
      if (!navigator.mediaDevices)
        throw Error("Open the app on localhost or HTTPS to enable devices.");
      if (
        s.policy.speech === "browser" &&
        !(window.SpeechRecognition || window.webkitSpeechRecognition)
      )
        throw Error(
          "Browser speech recognition is unavailable. Use a supported browser or ask HR to select Groq transcription.",
        );
      if (s.policy.speech === "groq" && !window.MediaRecorder)
        throw Error("This browser cannot capture audio.");
      const media = await navigator.mediaDevices.getUserMedia({
        audio: true,
        video: s.policy.camera,
      });
      stream.current = media;
      if (video.current) video.current.srcObject = media;
      for (const track of media.getTracks())
        track.onended = () => {
          setReady(false);
          setErr(track.kind + " disconnected. Recheck your devices.");
          violation(
            track.kind === "video"
              ? "camera_disconnected"
              : "microphone_interrupted",
          );
        };
      const ac = new AudioContext();
      ctx.current = ac;
      await ac.resume();
      const input = ac.createMediaStreamSource(media),
        an = ac.createAnalyser();
      an.fftSize = 256;
      input.connect(an);
      const bytes = new Uint8Array(an.fftSize);
      meter.current = setInterval(() => {
        an.getByteTimeDomainData(bytes);
        setLevel(
          Math.min(
            100,
            Math.round(Math.max(...bytes.map((v) => Math.abs(v - 128))) * 2),
          ),
        );
      }, 120);
      if (s.policy.camera && navigator.permissions) {
        try {
          const p = await navigator.permissions.query({ name: "camera" });
          permission.current = p;
          p.onchange = () =>
            violation("camera_permission", { permission: p.state });
        } catch {}
      }
      setReady(true);
    } catch (e) {
      release();
      setErr("Device check failed. " + errorText(e));
    } finally {
      setBusy(false);
    }
  }
  async function start() {
    setBusy(true);
    setErr("");
    try {
      if (s.policy.fullscreen && !document.fullscreenElement)
        await document.documentElement.requestFullscreen();
      if (
        !stream.current?.getAudioTracks().some((x) => x.readyState === "live")
      )
        throw Error("Check microphone first.");
      if (s.status === "Ready")
        apply(
          (
            await api.post(base + "/start", {
              microphone: true,
              camera: !!stream.current
                ?.getVideoTracks()
                .some((x) => x.readyState === "live"),
              fullscreen: !!document.fullscreenElement,
            })
          ).data,
        );
      else await refresh();
      setAdmitted(true);
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  function record() {
    if (rec.current) {
      stopVoice();
      return;
    }
    if (!ready) {
      setErr("Recheck your microphone first.");
      return;
    }
    voiceError.current = false;
    window.speechSynthesis?.cancel();
    setErr("");
    const qid = draft.current.questionId;
    let finish;
    pendingVoice.current = new Promise((resolve) => (finish = resolve));
    function done() {
      rec.current = null;
      setListening(false);
      finish();
      pendingVoice.current = null;
    }
    try {
      if (s.policy.speech === "browser") {
        const R = window.SpeechRecognition || window.webkitSpeechRecognition,
          r = new R();
        rec.current = r;
        r.lang = s.policy.language;
        r.continuous = true;
        r.interimResults = true;
        const initial = draft.current.answer;
        r.onresult = (e) => {
          if (draft.current.questionId === qid)
            edit(
              [initial, ...Array.from(e.results, (x) => x[0].transcript)]
                .filter(Boolean)
                .join(" "),
            );
        };
        r.onerror = (e) =>
          setErr("Microphone: " + e.error + ". Retry or edit your transcript.");
        r.onend = done;
        r.start();
      } else {
        rec.current = recordClips({
          stream: stream.current,
          remaining: () =>
            Math.min(s.questionEnd, s.deadline) -
            offset.current -
            performance.now() / 1000,
          onClip: async (clip) => {
            if (!active.current || draft.current.questionId !== qid) return;
            const form = new FormData();
            form.append("audio", clip, "answer." + clip.type.split("/")[1]);
            form.append("questionId", qid);
            const { data } = await api.post(base + "/transcribe", form, {
              timeout: 80000,
            });
            if (active.current && draft.current.questionId === qid)
              edit((draft.current.answer + " " + data.text).trim());
          },
          onError: (e) => {
            voiceError.current = true;
            setErr(errorText(e));
          },
          onEnd: done,
        });
      }
      setListening(true);
    } catch (e) {
      done();
      setErr(errorText(e));
    }
  }
  async function action(which) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setErr("");
    clearTimeout(timer.current);
    try {
      const hadVoice = !!pendingVoice.current;
      await stopVoice();
      if (hadVoice && voiceError.current)
        throw Error(
          "Transcription failed. Review your saved answer before continuing.",
        );
      await sync.current;
      ending.current = which === "submit";
      const { data } = await api.post(base + "/" + which, { ...draft.current });
      apply(data);
      setConfirm(false);
    } catch (e) {
      setErr(errorText(e));
      await refresh();
    } finally {
      ending.current = false;
      lock.current = false;
      setBusy(false);
    }
  }
  const camera = useCallback((el) => {
    video.current = el;
    if (el) el.srcObject = stream.current;
  }, []);
  const error = err && (
    <Alert
      type="warning"
      showIcon
      message={err}
      closable
      onClose={() => setErr("")}
    />
  );
  if (!s) return <main className="center">{error || <Skeleton active />}</main>;
  if (terminal(s.status))
    return (
      <main className="center">
        <Result
          icon={
            <motion.div initial={{ scale: 0.65 }} animate={{ scale: 1 }}>
              <CheckCircle2 size={65} />
            </motion.div>
          }
          title={
            s.status === "Terminated"
              ? "Interview terminated"
              : "Thank you for your interview"
          }
          subTitle={
            s.status === "Terminated"
              ? "Your saved answers and monitoring event are available for HR review."
              : "Interview submitted successfully. Your responses have been submitted for evaluation."
          }
          extra={
            <Link to="/student">
              <Button>Return to dashboard</Button>
            </Link>
          }
        />
      </main>
    );
  if (s.status === "Generating" || s.status === "Generation failed")
    return (
      <main className="center">
        <Card>
          <Logo />
          <h1>
            {s.status === "Generating"
              ? "Preparing your interview"
              : "Question generation failed"}
          </h1>
          {s.status === "Generating" ? (
            <>
              <Spin />
              <p>{s.progress}</p>
            </>
          ) : (
            <p>{s.generationError}</p>
          )}
          {error}
          <Link to="/student/prepare">Return to interview panel</Link>
        </Card>
      </main>
    );
  if (s.status === "Awaiting submission")
    return (
      <main className="center">
        <Card title="Answering time has ended">
          <p>Your saved answers are locked. Submit to begin evaluation.</p>
          {error}
          <Button type="primary" onClick={() => action("submit")}>
            Submit interview
          </Button>
        </Card>
      </main>
    );
  const policy = s.policy;
  const preview = (
    <div className="device">
      <div>
        {policy.camera ? (
          <>
            <Video size={16} /> Camera preview
          </>
        ) : (
          <Tag>Camera testing mode</Tag>
        )}
      </div>
      {policy.camera && <video ref={camera} autoPlay muted playsInline />}
      <div>
        <Mic size={16} />
        {ready ? "Microphone connected" : "Microphone check required"}
      </div>
      <Progress percent={level} showInfo={false} />
    </div>
  );
  if (s.status === "Ready" || !ready || !admitted)
    return (
      <main className="center">
        <Card>
          <Logo />
          <h1>
            {s.status === "Ready"
              ? "Your interview is ready"
              : "Reconnect devices"}
          </h1>
          <p>
            {s.role} · {policy.count} questions · {policy.minutes} minutes ·{" "}
            {policy.seconds} seconds per question
          </p>
          <p>
            {policy.camera
              ? "Camera access is required."
              : "Camera access is optional in testing mode."}{" "}
            Microphone access is required.{" "}
            {policy.fullscreen ? "Stay in fullscreen." : ""}{" "}
            {policy.tab
              ? "Switching tabs triggers the configured monitoring action."
              : ""}{" "}
            {policy.focus ? "Window focus loss is monitored." : ""}
          </p>
          <p>
            Browser monitoring can miss activity. Leaving the page may close
            your attempt. Audio is transcribed by{" "}
            {policy.speech === "groq"
              ? "Groq"
              : "your browser’s speech service"}
            . This app retains transcripts only.
          </p>
          {preview}
          {error}
          <div className="actions">
            <Button loading={busy} onClick={devices}>
              Test devices
            </Button>
            <Button
              type="primary"
              disabled={!ready}
              loading={busy}
              onClick={start}
            >
              Start interview
            </Button>
          </div>
        </Card>
      </main>
    );
  const totalLeft = Math.max(0, Math.ceil(s.deadline - t)),
    qLeft = Math.max(0, Math.ceil(Math.min(s.questionEnd, s.deadline) - t));
  return (
    <div className="live">
      <header>
        <Logo />
        <span>
          {user.name} · {s.role}
        </span>
        <Tag color={totalLeft < 300 ? "red" : "blue"}>
          <Timer size={14} /> {format(totalLeft)} remaining
        </Tag>
      </header>
      <main>
        <Progress
          percent={Math.round(((s.index + 1) / policy.count) * 100)}
          showInfo={false}
        />
        <div className="livegrid">
          <section>
            <div className="question">
              <small className="eyebrow">
                QUESTION {s.index + 1} OF {policy.count}
              </small>
              <h1>{s.question.text}</h1>
              <Tag>{format(qLeft)} for this question</Tag>
            </div>
            <div className="record">
              <Button
                aria-label={listening ? "Stop microphone" : "Record answer"}
                className={"mic " + (listening ? "on" : "")}
                onClick={() => record()}
                disabled={busy}
              >
                {listening ? <MicOff /> : <Mic />}
              </Button>
              <div>
                <strong>
                  {listening ? "Listening…" : "Record your answer"}
                </strong>
                <p>
                  {listening
                    ? "Stop to review the transcript."
                    : "Click the microphone to speak or continue recording."}
                </p>
              </div>
            </div>
            <label htmlFor="transcript">
              Your answer <small>{saved}</small>
            </label>
            <Input.TextArea
              id="transcript"
              rows={5}
              value={answer}
              disabled={listening || busy}
              maxLength={5000}
              onChange={(e) => edit(e.target.value)}
              placeholder="Your transcript appears here. You can edit it before continuing."
            />
            <div className="actions">
              <Button
                disabled={busy || listening}
                onClick={() => {
                  edit("");
                  record();
                }}
              >
                Retry recording
              </Button>
              <Button disabled={busy} onClick={() => action("skip")}>
                Skip question
              </Button>
              <Button
                loading={busy}
                type="primary"
                onClick={() =>
                  s.index + 1 === policy.count
                    ? setConfirm(true)
                    : action("next")
                }
              >
                {s.index + 1 === policy.count
                  ? "Finish interview"
                  : "Next question"}
              </Button>
            </div>
          </section>
          <aside>
            {preview}
            <Button block disabled={busy} onClick={() => setConfirm(true)}>
              Submit interview
            </Button>
          </aside>
        </div>
        {error}
      </main>
      <Modal
        open={confirm}
        title="Submit this interview?"
        onCancel={() => setConfirm(false)}
        confirmLoading={busy}
        onOk={() => action("submit")}
        okText="Submit interview"
      >
        <p>
          Your current answer will be saved. Any unanswered questions receive
          zero marks.
        </p>
      </Modal>
    </div>
  );
}
