import { useCallback, useEffect, useRef, useState } from "react"
import { createRoot } from "react-dom/client"
import {
  Activity,
  AudioLines,
  BarChart3,
  Bell,
  CalendarDays,
  Check,
  ChevronRight,
  ChevronsUpDown,
  CircleAlert,
  Clapperboard,
  Command,
  Ellipsis,
  Film,
  FolderInput,
  HardDrive,
  House,
  LayoutDashboard,
  ListVideo,
  Menu,
  Monitor,
  MonitorPlay,
  Moon,
  PanelLeftClose,
  Plus,
  Radio,
  Search,
  Settings2,
  SquareTerminal,
  Sun,
  X,
  Zap,
} from "lucide-react"
import "@fontsource-variable/geist"
import "@fontsource/ibm-plex-mono/400.css"
import "@fontsource/ibm-plex-mono/500.css"
import "./style.css"
import {
  api,
  date,
  errorText,
  type Clip,
  type Mutate,
  type Route,
  type State,
} from "./model"
import { Brand, Modal } from "./ui"
import { Intake, type IntakeMode } from "./intake"
import { Dashboard, Library, Queue, Sources } from "./workspace"
import { Analytics, Calendar, ClipDetail } from "./publish"
import { SettingsPage } from "./settings"

const groups = [
  {
    name: "Workspace",
    items: [
      ["overview", "Overview", LayoutDashboard],
      ["sources", "Sources", FolderInput],
      ["queue", "Processing queue", ListVideo],
      ["library", "Clip library", Clapperboard],
    ],
  },
  {
    name: "Publishing",
    items: [
      ["calendar", "Calendar", CalendarDays],
      ["analytics", "Analytics", BarChart3],
    ],
  },
  { name: "System", items: [["settings", "Settings", Settings2]] },
] as const
const pages = groups.flatMap((g) =>
  g.items.map(([id, label]) => ({ id, label })),
)
const routeFromHash = (): Route => {
  const v = location.hash.slice(1).split("?")[0]
  return pages.find((p) => p.id === v)?.id || "overview"
}
type Dialog =
  | {
      type: "intake"
      mode: IntakeMode
      url?: string
      monitor?: Record<string, any>
    }
  | { type: "clip"; id: string }
  | { type: "search" | "activity" }
  | { type: "remove" | "rights"; id: string }
  | null
function App() {
  const [state, setState] = useState<State | null>(null),
    [route, setRoute] = useState<Route>(routeFromHash),
    [dialog, setDialog] = useState<Dialog>(null),
    [side, setSide] = useState(false),
    [search, setSearch] = useState(""),
    [connected, setConnected] = useState(true),
    [initialError, setInitialError] = useState(""),
    [toast, setToast] = useState<{ text: string; error: boolean } | null>(null),
    [seen, setSeen] = useState(() =>
      Number(localStorage.getItem("ce.seen") || 0),
    )
  const pending = useRef<Promise<void> | null>(null),
    toastTimer = useRef<number | undefined>(undefined)
  const notify = useCallback((text: string, error = false) => {
    setToast({ text, error })
    window.clearTimeout(toastTimer.current)
    toastTimer.current = window.setTimeout(
      () => setToast(null),
      error ? 8000 : 4200,
    )
  }, [])
  const refresh = useCallback(() => {
    if (!pending.current) {
      pending.current = api<State>("state")
        .then((data) => {
          setState(data)
          setConnected(true)
          setInitialError("")
          document.documentElement.dataset.theme = data.settings.theme
        })
        .catch((e) => {
          setConnected(false)
          setInitialError(errorText(e))
        })
        .finally(() => {
          pending.current = null
        })
    }
    return pending.current
  }, [])
  useEffect(() => {
    void refresh()
    const stream = new EventSource("/api/events")
    stream.addEventListener("change", () => void refresh())
    stream.onerror = () => setConnected(false)
    stream.onopen = () => setConnected(true)
    const timer = setInterval(() => void refresh(), 10000)
    const hash = () => {
      setRoute(routeFromHash())
      setSide(false)
      window.scrollTo(0, 0)
    }
    window.addEventListener("hashchange", hash)
    const keys = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault()
        setSearch("")
        setDialog({ type: "search" })
      }
    }
    window.addEventListener("keydown", keys)
    return () => {
      stream.close()
      clearInterval(timer)
      window.removeEventListener("hashchange", hash)
      window.removeEventListener("keydown", keys)
    }
  }, [refresh])
  const go = (r: Route) => {
    setDialog(null)
    setSide(false)
    location.hash = r
    setRoute(r)
  }
  const mutate: Mutate = async (path, method = "POST", body = {}, message) => {
    try {
      const res = await api(path, method, body)
      await refresh()
      if (message) notify(message)
      return res
    } catch (e) {
      notify(errorText(e), true)
      return null
    }
  }
  const intake = (mode: IntakeMode, url = "") =>
      setDialog({ type: "intake", mode, url }),
    open = (c: Clip) => setDialog({ type: "clip", id: c.id }),
    close = () => setDialog(null)
  const current = pages.find((p) => p.id === route)?.label
  const activeJobs =
    state?.jobs.filter((j) =>
      ["running", "pending", "retry"].includes(j.status),
    ).length || 0
  const selected =
    dialog?.type === "clip"
      ? state?.clips.find((c) => c.id === dialog.id)
      : null
  const fresh = state?.events[0]?.seq || 0
  return (
    <div className="shell">
      {side && (
        <button
          className="sidebar-shade"
          aria-label="Close navigation"
          onClick={() => setSide(false)}
        />
      )}
      <aside className={"sidebar " + (side ? "shown" : "")}>
        <button
          className="brand-button"
          onClick={() => go("overview")}
          aria-label="ClipEngine AI overview"
        >
          <Brand />
        </button>
        <nav>
          {groups.map((g) => (
            <div key={g.name} className="nav-group">
              <div className="nav-label">{g.name}</div>
              {g.items.map(([id, name, Icon]) => (
                <button
                  key={id}
                  className={"nav-item " + (id === route ? "current" : "")}
                  onClick={() => go(id)}
                  aria-current={id === route ? "page" : undefined}
                >
                  <Icon size={17} strokeWidth={1.7} />
                  <span>{name}</span>
                  {id === "queue" && activeJobs > 0 && (
                    <small>{activeJobs}</small>
                  )}
                </button>
              ))}
            </div>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="local-tile">
            <span className="local-device">
              <SquareTerminal size={17} />
            </span>
            <div>
              <b>Local workspace</b>
              <small>
                <i className={connected ? "online-dot" : "offline-dot"} />
                {connected ? "Engine online" : "Reconnecting"}
              </small>
            </div>
          </div>
          <div className="version">
            ClipEngine Studio <span>v1.1</span>
          </div>
        </div>
      </aside>
      <main className="main">
        <header className="topbar">
          <div className="crumb">
            <button
              className="icon-btn menu-btn"
              onClick={() => setSide(true)}
              aria-label="Open navigation"
            >
              <Menu size={19} />
            </button>
            <span className="workspace-glyph">
              <LayersIcon />
            </span>
            <span>Workspace</span>
            <span className="slash">/</span>
            <b>{current}</b>
          </div>
          <div className="header-tools">
            <button
              className="global-search"
              onClick={() => {
                setSearch("")
                setDialog({ type: "search" })
              }}
            >
              <Search size={15} />
              <span>Search workspace</span>
              <kbd>Ctrl K</kbd>
            </button>
            <span className="tool-divider" />
            <button
              className="icon-btn"
              aria-label="Switch color theme"
              title="Switch color theme"
              onClick={() =>
                void mutate("settings", "PATCH", {
                  theme: state?.settings.theme === "light" ? "dark" : "light",
                })
              }
            >
              {state?.settings.theme === "light" ? (
                <Moon size={17} />
              ) : (
                <Sun size={17} />
              )}
            </button>
            <button
              className="icon-btn bell"
              aria-label="View activity"
              title="View activity"
              onClick={() => {
                setDialog({ type: "activity" })
                setSeen(fresh)
                localStorage.setItem("ce.seen", String(fresh))
              }}
            >
              <Bell size={17} />
              {fresh > seen && <i />}
            </button>
          </div>
        </header>
        <div className="page">
          {state?.settings.stopped && (
            <div className="stop-banner">
              <CircleAlert size={16} />
              <b>Emergency stop is active.</b>
              <button
                onClick={() =>
                  void mutate(
                    "settings",
                    "PATCH",
                    { stopped: false },
                    "Worker resumed.",
                  )
                }
              >
                Resume worker
              </button>
            </div>
          )}
          {!connected && state && (
            <div className="stop-banner">
              <Radio size={16} />
              Reconnecting to the local engine…
            </div>
          )}
          {!state ? (
            <div className="loading">
              <span className="loading-wave">
                <AudioLines />
              </span>
              <h2>
                {initialError
                  ? "Local engine unavailable"
                  : "Opening your studio…"}
              </h2>
              {initialError && (
                <>
                  <p>{initialError}</p>
                  <button className="btn" onClick={() => void refresh()}>
                    Reconnect
                  </button>
                </>
              )}
            </div>
          ) : route === "overview" ? (
            <Dashboard
              s={state}
              go={go}
              intake={intake}
              open={open}
              mutate={mutate}
            />
          ) : route === "sources" ? (
            <Sources
              s={state}
              intake={intake}
              edit={(m) =>
                setDialog({ type: "intake", mode: "feed", monitor: m })
              }
              remove={(id) => setDialog({ type: "remove", id })}
              rights={(id) => setDialog({ type: "rights", id })}
            />
          ) : route === "queue" ? (
            <Queue s={state} intake={() => intake("url")} mutate={mutate} />
          ) : route === "library" ? (
            <Library s={state} open={open} intake={() => intake("url")} />
          ) : route === "calendar" ? (
            <Calendar s={state} open={open} mutate={mutate} />
          ) : route === "analytics" ? (
            <Analytics s={state} />
          ) : (
            <SettingsPage s={state} refresh={refresh} notice={notify} />
          )}
        </div>
      </main>
      {state && dialog?.type === "intake" && (
        <Modal
          title={dialog.monitor ? "Configure creator monitor" : "Add a source"}
          close={close}
        >
          <Intake
            state={state}
            seed={dialog.url}
            mode={dialog.mode}
            existing={dialog.monitor}
            notice={notify}
            done={(m) => {
              void refresh()
              go(m === "feed" || dialog.monitor ? "sources" : "queue")
            }}
          />
        </Modal>
      )}
      {state && selected && (
        <Modal title="Clip details" close={close} wide>
          <ClipDetail
            c={selected}
            s={state}
            notice={notify}
            refresh={refresh}
            close={close}
            settings={() => {
              go("settings")
              location.hash = "settings?tab=accounts"
            }}
          />
        </Modal>
      )}
      {state && dialog?.type === "rights" && (
        <RightsDialog
          src={state.sources.find((src) => src.id === dialog.id)!}
          close={close}
          mutate={mutate}
        />
      )}
      {dialog?.type === "remove" && (
        <Modal title="Remove creator monitor?" close={close}>
          <div className="form-body stack">
            <p>This stops future feed checks for this creator.</p>
            <div className="form-footer">
              <button className="btn" onClick={close}>
                Keep monitor
              </button>
              <button
                className="danger"
                onClick={async () => {
                  if (
                    await mutate(
                      "monitors/" + dialog.id,
                      "DELETE",
                      undefined,
                      "Creator monitor removed.",
                    )
                  )
                    close()
                }}
              >
                Remove monitor
              </button>
            </div>
          </div>
        </Modal>
      )}
      {dialog?.type === "activity" && (
        <Modal title="Workspace activity" close={close}>
          <div className="activity-list">
            {state?.events.length ? (
              state.events.map((ev) => (
                <div className="activity" key={ev.seq}>
                  <span className="activity-dot" />
                  <div className="grow">
                    <b>{ev.kind}</b>
                    <p>{ev.message}</p>
                  </div>
                  <small>
                    {date(ev.created, { hour: "numeric", minute: "2-digit" })}
                  </small>
                </div>
              ))
            ) : (
              <p className="quiet-row">
                Your studio activity will appear here.
              </p>
            )}
          </div>
        </Modal>
      )}
      {dialog?.type === "search" && (
        <Modal title="Search workspace" close={close}>
          <div className="form-body">
            <label className="search-box">
              <Search size={16} />
              <input
                autoFocus
                placeholder="Search pages, clips or sources…"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </label>
            <div className="search-results">
              {pages
                .filter((p) =>
                  p.label.toLowerCase().includes(search.toLowerCase()),
                )
                .map((p) => (
                  <button key={p.id} onClick={() => go(p.id)}>
                    <LayoutDashboard size={15} />
                    <span>{p.label}</span>
                    <small>Page</small>
                  </button>
                ))}
              {(state?.clips || [])
                .filter((c) =>
                  c.title.toLowerCase().includes(search.toLowerCase()),
                )
                .slice(0, 15)
                .map((c) => (
                  <button key={c.id} onClick={() => open(c)}>
                    <Film size={15} />
                    <span>{c.title}</span>
                    <small>Clip</small>
                  </button>
                ))}
              {(state?.sources || [])
                .filter((i) =>
                  i.title.toLowerCase().includes(search.toLowerCase()),
                )
                .slice(0, 8)
                .map((i) => (
                  <button key={i.id} onClick={() => go("sources")}>
                    <FolderInput size={15} />
                    <span>{i.title}</span>
                    <small>Source</small>
                  </button>
                ))}
              {![
                ...pages.map((p) => p.label),
                ...(state?.clips || []).map((c) => c.title),
                ...(state?.sources || []).map((s) => s.title),
              ].some((v) => v.toLowerCase().includes(search.toLowerCase())) && (
                <p className="quiet-row">
                  No matching pages, clips or sources.
                </p>
              )}
            </div>
          </div>
        </Modal>
      )}
      {toast && (
        <div
          className={"toast " + (toast.error ? "failure" : "")}
          role="status"
        >
          {toast.error ? <CircleAlert size={17} /> : <Check size={17} />}
          <span>{toast.text}</span>
          <button
            className="icon-btn"
            aria-label="Dismiss message"
            onClick={() => setToast(null)}
          >
            <X size={14} />
          </button>
        </div>
      )}
    </div>
  )
}
function RightsDialog({
  src,
  close,
  mutate,
}: {
  src: Record<string, any>
  close: () => void
  mutate: Mutate
}) {
  const [basis, setBasis] = useState(src.permission.basis || ""),
    [granted, setGranted] = useState(!src.permission.revoked)
  return (
    <Modal title="Source authorization" close={close}>
      <form
        className="form-body stack"
        onSubmit={async (e) => {
          e.preventDefault()
          if (
            await mutate(
              "sources/" + src.id + "/authorization",
              "PATCH",
              { authorized: granted, basis },
              "Source authorization saved.",
            )
          )
            close()
        }}
      >
        <strong>{src.title}</strong>
        <label className="field">
          <span>Basis for permission</span>
          <textarea
            rows={3}
            value={basis}
            onChange={(e) => setBasis(e.target.value)}
          />
        </label>
        <label className="check">
          <input
            type="checkbox"
            checked={granted}
            onChange={(e) => setGranted(e.target.checked)}
          />
          Allow processing and publication of this source.
        </label>
        <small>
          Revoking authorization pauses further processing and publishing for
          this source.
        </small>
        <div className="form-footer">
          <button className="primary">Save authorization</button>
        </div>
      </form>
    </Modal>
  )
}
function LayersIcon() {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 20 20"
      fill="none"
      aria-hidden="true"
    >
      <path
        d="m10 3 7 4-7 4-7-4 7-4Zm-7 7 7 4 7-4M3 13l7 4 7-4"
        stroke="currentColor"
        strokeWidth="1.45"
        strokeLinejoin="round"
      />
    </svg>
  )
}
createRoot(document.getElementById("root")!).render(<App />)
