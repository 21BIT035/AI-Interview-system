// Keep capture running while earlier clips are transcribed, then append text in capture order.
export function recordClips({ stream, onClip, onError, onEnd, remaining }) {
  const mime = ["audio/webm", "audio/mp4", "audio/ogg"].find((value) =>
    MediaRecorder.isTypeSupported(value),
  );
  if (!mime) throw Error("No supported audio recording format.");
  let stopped = false,
    recorder,
    timer,
    queue = Promise.resolve();
  const audio = new MediaStream(stream.getAudioTracks());
  function stop() {
    stopped = true;
    clearTimeout(timer);
    if (recorder?.state === "recording") recorder.stop();
  }
  function capture() {
    const parts = [];
    recorder = new MediaRecorder(audio, { mimeType: mime });
    recorder.ondataavailable = (event) => {
      if (event.data.size) parts.push(event.data);
    };
    recorder.onerror = () => {
      onError(Error("Microphone capture interrupted."));
      stop();
    };
    recorder.onstop = () => {
      clearTimeout(timer);
      if (parts.length) {
        const clip = new Blob(parts, { type: mime });
        queue = queue
          .then(() => onClip(clip))
          .catch((err) => {
            onError(err);
            stop();
          });
      }
      if (stopped || remaining() < 3) {
        stopped = true;
        queue.finally(onEnd);
      } else {
        try {
          capture();
        } catch (err) {
          onError(err);
          queue.finally(onEnd);
        }
      }
    };
    recorder.start();
    timer = setTimeout(
      () => {
        if (recorder.state === "recording") recorder.stop();
      },
      Math.min(8000, Math.max(400, (remaining() - 3) * 1000)),
    );
  }
  capture();
  return { stop };
}
