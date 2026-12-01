import { useEffect, useState } from "react"
import {
  Activity,
  AudioLines,
  CalendarClock,
  Check,
  ChevronRight,
  Cpu,
  Database,
  Download,
  ExternalLink,
  Folder,
  HardDrive,
  Link2,
  Music2,
  OctagonPause,
  Palette,
  Power,
  Save,
  Settings2,
  ShieldCheck,
  SlidersHorizontal,
  Unplug,
  Upload,
  Video,
  WandSparkles,
  Youtube,
  Zap,
} from "lucide-react"
import {
  api,
  errorText,
  gb,
  type State,
  type Notice,
  type Account,
} from "./model"
import { Field, Modal, Select, Toggle } from "./ui"
import { Intro } from "./workspace"
type Props = {
  s: State
  refresh: () => Promise<void>
  notice: Notice
  startWizard?: boolean
}
function AccountRow({
  a,
  refresh,
  notice,
}: {
  a: Account
  refresh: () => Promise<void>
  notice: Notice
}) {
  const [cfg, set] = useState({ ...a.config }),
    [slots, setSlots] = useState(a.config.slots.join(", ")),
    [confirm, setConfirm] = useState(false),
    [error, setError] = useState(""),
    [expanded, setExpanded] = useState(false)
  const edit = (k: string, v: any) => set((p) => ({ ...p, [k]: v }))
  async function save() {
    try {
      await api("accounts/" + a.id + "/schedule", "PATCH", {
        ...cfg,
        slots: slots
          .split(",")
          .map((s: string) => s.trim())
          .filter(Boolean),
      })
      await refresh()
      notice("Account schedule saved.")
    } catch (e) {
      setError(errorText(e))
    }
  }
  return (
    <div className="account-entry">
      <div className="row">
        <div className="tile-icon">
          {a.platform === "YouTube" ? (
            <Youtube size={20} />
          ) : (
            <Music2 size={20} />
          )}
        </div>
        <div className="grow">
          <strong>{a.name}</strong>
          <small>
            {a.platform} · {a.config.paused ? "Paused" : "Connected"}
            {a.platform === "YouTube"
              ? " · " + a.upload_calls_today + " upload requests today"
              : ""}
          </small>
        </div>
        <button className="btn small" onClick={() => setExpanded(!expanded)}>
          Configure
        </button>
      </div>
      {expanded && (
        <div className="stack spaced">
          <div className="two-col">
            <Field name="Timezone">
              <input
                value={cfg.timezone}
                onChange={(e) => edit("timezone", e.target.value)}
              />
            </Field>
            <Field name="Daily posting limit">
              <input
                type="number"
                min={1}
                value={cfg.daily_limit}
                onChange={(e) => edit("daily_limit", +e.target.value)}
              />
            </Field>
            <Field name="Posting times (24-hour)" hint="Each time can take one clip. Five daily posts need five available times.">
              <input value={slots} onChange={(e) => setSlots(e.target.value)} />
            </Field>
            <button type="button" className="btn" onClick={()=>{set({...cfg, daily_limit:5, spacing:60, weekdays:[0,1,2,3,4,5,6], window_start:"00:00",window_end:"23:59"});setSlots("09:00, 12:00, 16:00, 18:00, 20:00")}}>Use five daily times</button>
            <Field name="Window start">
              <input
                type="time"
                value={cfg.window_start || "00:00"}
                onChange={(e) => edit("window_start", e.target.value)}
              />
            </Field>
            <Field name="Window end">
              <input
                type="time"
                value={cfg.window_end || "23:59"}
                onChange={(e) => edit("window_end", e.target.value)}
              />
            </Field>
            <Field name="Posting priority (1–10)">
              <input
                type="number"
                min={1}
                max={10}
                value={cfg.priority}
                onChange={(e) => edit("priority", +e.target.value)}
              />
            </Field>
            <Field name="Spacing in minutes">
              <input
                type="number"
                min={1}
                value={cfg.spacing}
                onChange={(e) => edit("spacing", +e.target.value)}
              />
            </Field>
          </div>
          <div className="weekday-picker">
            {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((v, i) => (
              <button
                key={v}
                className={cfg.weekdays.includes(i) ? "selected" : ""}
                onClick={() =>
                  edit(
                    "weekdays",
                    cfg.weekdays.includes(i)
                      ? cfg.weekdays.filter((d: number) => d !== i)
                      : [...cfg.weekdays, i],
                  )
                }
              >
                {v}
              </button>
            ))}
          </div>
          <label className="check">
            <input
              type="checkbox"
              checked={cfg.paused}
              onChange={(e) => edit("paused", e.target.checked)}
            />
            Pause this account’s publishing queue
          </label>
          {a.platform === "YouTube" && (
            <>
              <Field name="Saved privacy setting">
                <Select
                  value={cfg.privacy}
                  onChange={(v) => edit("privacy", v)}
                  options={["private", "unlisted", "public"]}
                />
              </Field>
              {[
                ["made_for_kids", "Videos are made for kids"],
                ["synthetic", "Disclose altered or synthetic content"],
                ["use_reserves","Fill gaps today and over the next two days with the highest-scoring quality-checked reserves down to the minimum clip score"],
                [
                  "automatic",
                  "Authorize Autopilot to upload qualifying clips to this channel using these settings",
                ],
              ].map(([k, l]) => (
                <label className="check" key={k}>
                  <input
                    type="checkbox"
                    checked={!!cfg[k]}
                    onChange={(e) => edit(k, e.target.checked)}
                  />
                  {l}
                </label>
              ))}
            </>
          )}
          <div className="row">
            <button className="primary" onClick={save}>
              Save schedule
            </button>
            <button className="danger-text" onClick={() => setConfirm(true)}>
              Disconnect
            </button>
          </div>
          {confirm && (
            <div className="callout">
              <p>
                Revoke account access and remove its locally stored platform
                analytics?
              </p>
              <button
                className="danger"
                onClick={async () => {
                  try {
                    const r = await api("accounts/" + a.id, "DELETE")
                    await refresh()
                    notice(r.message)
                  } catch (e) {
                    setError(errorText(e))
                  }
                }}
              >
                Disconnect account
              </button>
            </div>
          )}
          {error && <p className="error">{error}</p>}
        </div>
      )}
    </div>
  )
}
export function SettingsPage({
  s,
  refresh,
  notice,
  startWizard = false,
}: Props) {
  const [tab, setTab] = useState(
      location.hash.includes("tab=accounts") ? "Accounts" : "Processing",
    ),
    [cfg, set] = useState({ ...s.settings }),
    [setup, setSetup] = useState<any>(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [wizard, setWizard] = useState(
      startWizard || location.hash.includes("setup=1"),
    ),
    [step, setStep] = useState(0),
    [provider, setProvider] = useState(
      location.hash.includes("tiktok=1") ? "TikTok" : "YouTube",
    ),
    [backup, setBackup] = useState(""),
    [confirm, setConfirm] = useState(false)
  const info = () =>
    api("setup")
      .then(setSetup)
      .catch((e) => setError(errorText(e)))
  useEffect(() => {
    void info()
  }, [])
  const edit = (k: string, v: any) => set((c) => ({ ...c, [k]: v }))
  async function action(fn: () => Promise<any>, message?: string) {
    setBusy(true)
    setError("")
    try {
      const result = await fn()
      await refresh()
      if (message) notice(message)
      return result
    } catch (e) {
      setError(errorText(e))
      return null
    } finally {
      setBusy(false)
    }
  }
  async function save(extras: Record<string, any> = {}) {
    const changed = Object.fromEntries(
      Object.entries(cfg).filter(
        ([k, v]) =>
          !["autopilot", "stopped", "setup_done", "theme"].includes(k) &&
          v !== s.settings[k],
      ),
    )
    return action(
      () => api("settings", "PATCH", { ...changed, ...extras }),
      "Settings saved.",
    )
  }
  const n = (key: string, name: string, min: number, max: number, step = 1) => (
    <Field key={key} name={name}>
      <input
        type="number"
        min={min}
        max={max}
        step={step}
        value={cfg[key]}
        onChange={(e) => edit(key, Number(e.target.value))}
      />
    </Field>
  )
  const select = (key: string, name: string, options: string[]) => (
    <Field key={key} name={name}>
      <Select
        value={String(cfg[key])}
        onChange={(v) => edit(key, key === "fps" ? Number(v) : v)}
        options={options}
      />
    </Field>
  )
  const switches = (list: [string, string][]) =>
    list.map(([k, l]) => (
      <div key={k} className="switch-row">
        <span>{l}</span>
        <Toggle value={cfg[k]} label={l} onChange={() => edit(k, !cfg[k])} />
      </div>
    ))
  const processing = (
    <>
      <div className="two-col">
        {select("preset", "Hardware preset", [
          "Low memory",
          "Balanced",
          "Maximum quality",
        ])}
        {select("device", "Acceleration", ["Auto", "CPU", "GPU"])}
        {select("whisper", "Speech model", [
          "tiny",
          "tiny.en",
          "base",
          "small",
          "medium",
        ])}
        <Field name="Local language model">
          <input
            list="ollama-models"
            value={cfg.llm}
            onChange={(e) => edit("llm", e.target.value)}
          />
          <datalist id="ollama-models">
            {(setup?.models || []).map((v: string) => (
              <option key={v}>{v}</option>
            ))}
          </datalist>
        </Field>
        {n("vram_mb", "GPU memory budget (MB)", 512, 32768)}
        {n("cpu_threads", "CPU threads", 1, 32)}
        {n("cpu_workers", "Concurrent CPU jobs", 1, 3)}
        <Field
          name="Transcription language"
          hint="Leave blank for automatic detection."
        >
          <input
            maxLength={3}
            placeholder="Auto"
            value={cfg.language}
            onChange={(e) => edit("language", e.target.value)}
          />
        </Field>
      </div>
      <div className="callout">
        <Cpu size={16} />
        <span>
          {s.hardware.gpu?.name || "CPU processing"} ·{" "}
          {gb(s.hardware.ram_total)} system memory
        </span>
      </div>
    </>
  )
  const storage = (
    <>
      <div className="path-box">
        <Folder size={18} />
        <div>
          <small>Local data folder</small>
          <code>{setup?.data_path || "Loading…"}</code>
        </div>
      </div>
      <div className="two-col">
        {n("free_gb", "Free-space reserve (GB)", 0.1, 1000, 0.1)}
        {n("retention_days", "Original retention (days)", 0, 3650)}
      </div>
      <small>
        Zero retains original videos indefinitely. Final clips stay in your
        library until you delete them.
      </small>
    </>
  )
  const accountConnect = (
    <div className="stack">
      <div className="segmented compact">
        {["YouTube", "TikTok"].map((p) => (
          <button
            className={provider === p ? "active" : ""}
            onClick={() => setProvider(p)}
            key={p}
          >
            {p === "YouTube" ? <Youtube size={15} /> : <Music2 size={15} />}
            {p}
          </button>
        ))}
      </div>
      {provider === "YouTube" ? (
        <ol className="setup-list">
          <li>
            In Google Cloud Console, create a project and enable YouTube Data
            API v3 and YouTube Analytics API.
          </li>
          <li>
            Configure the OAuth consent screen. If the app is in testing, add
            your Google account as a test user.
          </li>
          <li>
            Create an OAuth client with the <b>Desktop app</b> application type.
            Download its client JSON and import it below.
          </li>
        </ol>
      ) : (
        <ol className="setup-list">
          <li>
            Create a desktop app in TikTok for Developers. Enable Login Kit and
            Content Posting API with the approved scopes.
          </li>
          <li>
            Register the desktop callback <code>{setup?.redirect}</code>.
          </li>
          <li>
            Choose <b>Enter credentials</b> below and supply the key and secret
            from TikTok. Enable Direct Post only after TikTok approves it for
            your app.
          </li>
        </ol>
      )}
      <a
        className="subtle"
        href={
          provider === "YouTube"
            ? "https://console.cloud.google.com/apis/credentials"
            : "https://developers.tiktok.com/apps/"
        }
        target="_blank"
        rel="noreferrer"
      >
        Open{" "}
        {provider === "YouTube"
          ? "Google Cloud Console"
          : "TikTok developer portal"}
        <ExternalLink size={13} />
      </a>
      <div className="row wrap">
        {provider === "TikTok" && (
          <a className="btn" href="/configure/tiktok">
            <ShieldCheck size={14} />
            Enter credentials
          </a>
        )}
        <label className="btn file-btn">
          <Upload size={14} />
          Import credentials
          <input
            type="file"
            accept=".json"
            onChange={async (e) => {
              const f = e.target.files?.[0]
              if (!f) return
              const fd = new FormData()
              fd.set("file", f)
              if (
                await action(
                  () =>
                    api("accounts/" + provider + "/credentials", "POST", fd),
                  "Credentials secured on this computer.",
                )
              )
                await info()
            }}
          />
        </label>
        <button
          disabled={
            busy ||
            !setup?.[
              provider === "YouTube"
                ? "youtube_credentials"
                : "tiktok_credentials"
            ]
          }
          className="primary"
          onClick={async () => {
            const r = await action(() =>
              api("accounts/" + provider + "/connect", "POST"),
            )
            if (r) window.location.assign(r.url)
          }}
        >
          <Link2 size={14} />
          Connect {provider}
        </button>
      </div>
    </div>
  )
  function content() {
    switch (tab) {
      case "Processing":
        return (
          <>
            {processing}
            <h3>Highlight selection</h3>
            <div className="two-col">
              {n("score_min", "Minimum clip score", 0, 100)}
              {n("publish_min", "Autopilot publication score", 0, 100)}
              {n("min_seconds", "Minimum clip length (seconds)", 5, 120)}
              {n("max_seconds", "Maximum clip length (seconds)", 10, 180)}
              {n("max_clips", "Default clips per source", 1, 30)}
              {n(
                "sample_seconds",
                "Frame sampling interval (seconds)",
                0.35,
                5,
                0.05,
              )}
            </div>
            {switches([
              ["prevent_sleep", "Keep Windows awake while processing"],
            ])}
          </>
        )
      case "Editing":
        return (
          <>
            <div className="two-col">
              {select("layout", "Reframing layout", s.layouts)}
              {select("caption", "Caption preset", [
                "Impact",
                "Studio",
                "Minimal",
                "Karaoke",
                "None",
              ])}
              <Field name="Active word color">
                <input
                  type="color"
                  value={cfg.highlight}
                  onChange={(e) => edit("highlight", e.target.value)}
                />
              </Field>
              {n("caption_safe", "Bottom caption margin (px)", 140, 780)}
              {select("fps", "Output frame rate", ["30", "60"])}
              {n("bitrate", "Video bitrate (Mbps)", 8, 12)}
              {cfg.layout === "Manual crop" &&
                n("crop_x", "Horizontal focus (0–1)", 0, 1, 0.01)}
              {cfg.layout === "Manual crop" &&
                n("crop_y", "Vertical focus (0–1)", 0, 1, 0.01)}
            </div>
            <h3>Editing preferences</h3>
            <div className="two-col toggles">
              {switches([
                ["trim", "Trim dead space"],
                ["normalize", "Normalize audio"],
                ["denoise", "Reduce noise"],
                ["compress", "Compress dynamics"],
                ["color", "Correct color and contrast"],
                ["sharpen", "Sharpen picture"],
                ["zoom", "Speaker punch-in"],
                ["fade", "Fade out audio"],
                ["hook_text", "Opening hook overlay"],
                ["attribution", "Creator credit overlay"],
                ["profanity", "Mute strong language and mask captions"],
                ["audience_edit", "General-audience edit"],
                ["emoji", "Emphasize questions"],
              ])}
            </div>
            <small>General-audience editing mutes detected English profanity and removes intervals around sampled frames that suggest explicit nudity or graphic gore. Heavily affected clips are skipped. First use downloads a local vision model. This applies to new renders and regenerated clips.</small>
            <Field name="Account branding">
              <input
                value={cfg.branding}
                onChange={(e) => edit("branding", e.target.value)}
                maxLength={48}
              />
            </Field>
            <Field
              name="Description template"
              hint="Available fields include {title}, {creator}, {source_url}, {description} and {hashtags}."
            >
              <textarea
                rows={4}
                value={cfg.metadata_template}
                onChange={(e) => edit("metadata_template", e.target.value)}
              />
            </Field>
          </>
        )
      case "Accounts":
        return (
          <>
            {s.accounts.map((a) => (
              <AccountRow a={a} key={a.id} refresh={refresh} notice={notice} />
            ))}
            <h3>Connect a publishing account</h3>
            {accountConnect}
          </>
        )
      case "Storage":
        return (
          <>
            {storage}
            <h3>Database backup</h3>
            <p className="muted">
              Backups include studio records, settings and queue checkpoints.
              Media files and Windows-protected credentials stay in their
              existing locations.
            </p>
            <div className="row wrap">
              <button
                className="btn"
                disabled={busy}
                onClick={async () => {
                  const r = await action(
                    () => api("backup", "POST", {}),
                    "Database backup created.",
                  )
                  if (r) {
                    await info()
                    setBackup(r.filename)
                  }
                }}
              >
                <Database size={15} />
                Create backup
              </button>
              <Select
                value={backup}
                onChange={setBackup}
                options={[["", "Select backup"], ...(setup?.backups || [])]}
              />
              <button
                disabled={busy || !backup}
                className="btn"
                onClick={() => setConfirm(true)}
              >
                Restore
              </button>
            </div>
            {confirm && (
              <div className="callout">
                <p>
                  Restore this snapshot over the current studio records? Pause
                  all work with Emergency stop first.
                </p>
                <button
                  className="danger"
                  onClick={async () => {
                    if (
                      await action(
                        () => api("restore", "POST", { filename: backup }),
                        "Backup restored. The worker is paused.",
                      )
                    )
                      setConfirm(false)
                  }}
                >
                  Restore selected backup
                </button>
              </div>
            )}
          </>
        )
      default:
        return (
          <>
            <div className="switch-row">
              <div>
                <strong>Autopilot</strong>
                <small>
                  Monitor authorized feeds and schedule qualifying clips for
                  enabled accounts.
                </small>
              </div>
              <Toggle
                value={s.settings.autopilot}
                disabled={s.settings.stopped}
                label="Autopilot"
                onChange={() =>
                  void action(
                    () =>
                      api("settings", "PATCH", {
                        autopilot: !s.settings.autopilot,
                      }),
                    "Autopilot updated.",
                  )
                }
              />
            </div>
            <div className="callout danger-zone">
              <OctagonPause size={20} />
              <div className="grow">
                <strong>Emergency stop</strong>
                <p>
                  Pause acquisition, processing and publication. Jobs retain
                  their last completed stage.
                </p>
              </div>
              <button
                className={s.settings.stopped ? "btn" : "danger"}
                onClick={() =>
                  void action(
                    () =>
                      api("settings", "PATCH", {
                        stopped: !s.settings.stopped,
                        ...(!s.settings.stopped ? { autopilot: false } : {}),
                      }),
                    s.settings.stopped
                      ? "Worker resumed."
                      : "Emergency stop active.",
                  )
                }
              >
                {s.settings.stopped ? "Resume" : "Stop all work"}
              </button>
            </div>
          </>
        )
    }
  }
  return (
    <>
      <Intro
        title="Settings"
        sub="Configure local processing, editing, account access and storage."
        action={
          <button
            className="btn"
            onClick={() => {
              setStep(0)
              setWizard(true)
            }}
          >
            <WandSparkles size={15} />
            Setup wizard
          </button>
        }
      />
      <div className="settings-tabs tab-bar">
        {["Processing", "Editing", "Accounts", "Storage", "Automation"].map(
          (t) => (
            <button
              className={t === tab ? "active" : ""}
              onClick={() => {
                setTab(t)
                setError("")
              }}
              key={t}
            >
              {t}
            </button>
          ),
        )}
      </div>
      <section className="panel settings-panel">
        <div className="panel-heading">
          <h2>
            <Settings2 size={17} />
            {tab === "Processing"
              ? "Processing engine"
              : tab === "Editing"
                ? "Video and captions"
                : tab === "Accounts"
                  ? "Publishing accounts"
                  : tab === "Storage"
                    ? "Workspace storage"
                    : "Automation controls"}
          </h2>
        </div>
        <div className="form-body stack">
          {content()}
          {error && !wizard && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
          {["Processing", "Editing", "Storage"].includes(tab) && (
            <div className="form-footer">
              <button
                disabled={busy}
                className="primary"
                onClick={() => void save()}
              >
                <Save size={15} />
                Save settings
              </button>
            </div>
          )}
        </div>
      </section>
      {wizard && (
        <Modal title="Set up your studio" close={() => setWizard(false)}>
          <div className="form-body stack">
            <div className="steps">
              {["Local AI", "Storage", "Accounts"].map((v, i) => (
                <span className={i <= step ? "current" : ""} key={v}>
                  {i + 1}. {v}
                </span>
              ))}
            </div>
            {step === 0 ? processing : step === 1 ? storage : accountConnect}
            {error && <p className="error">{error}</p>}
            <div className="form-footer">
              {step > 0 && (
                <button className="btn" onClick={() => setStep(step - 1)}>
                  Back
                </button>
              )}
              <button
                className="primary"
                disabled={busy}
                onClick={async () => {
                  if (step < 2) setStep(step + 1)
                  else if (await save({ setup_done: true })) setWizard(false)
                }}
              >
                {step === 2 ? "Finish setup" : "Continue"}
              </button>
            </div>
          </div>
        </Modal>
      )}
    </>
  )
}
