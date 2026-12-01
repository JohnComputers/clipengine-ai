import { useMemo, useState } from "react"
import {
  Activity,
  AudioLines,
  BarChart3,
  CalendarClock,
  ChartNoAxesCombined,
  Check,
  CheckCheck,
  ChevronRight,
  Clapperboard,
  Clock3,
  Cpu,
  Database,
  Download,
  Ellipsis,
  FileVideo,
  Film,
  FolderClosed,
  Gauge,
  HardDrive,
  Layers3,
  Link2,
  ListPlus,
  ListVideo,
  LoaderCircle,
  MonitorPlay,
  Plus,
  Radio,
  RefreshCw,
  Rss,
  Search,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Upload,
  Video,
  Zap,
} from "lucide-react"
import type { Clip, Job, Mutate, Route, State } from "./model"
import { date, duration, gb, label, num } from "./model"
import { ClipCard, Empty, Select, Spectrum, StatePill, Toggle } from "./ui"
import type { IntakeMode } from "./intake"
type Props = {
  s: State
  go: (r: Route) => void
  intake: (m: IntakeMode, url?: string) => void
  open: (c: Clip) => void
  mutate: Mutate
}
export function SystemMonitor({ s }: { s: State }) {
  const h = s.hardware,
    g = h.gpu
  const bars = [
    {
      icon: Cpu,
      name: "GPU utilization",
      value: g ? Math.round(g.percent) + "%" : "Unavailable",
      pct: g?.percent || 0,
      color: "mint",
    },
    {
      icon: Layers3,
      name: "Video memory",
      value: g
        ? (g.used / 1024).toFixed(1) +
          " / " +
          (g.total / 1024).toFixed(0) +
          " GB"
        : "Unavailable",
      pct: g ? (100 * g.used) / g.total : 0,
      color: "lilac",
    },
    {
      icon: Activity,
      name: "CPU utilization",
      value: Math.round(h.cpu) + "%",
      pct: h.cpu,
      color: "blue",
    },
  ]
  return (
    <section className="panel system">
      <div className="panel-heading">
        <h2>
          <Activity size={17} />
          System monitor
        </h2>
        <span className="live-mark">
          <i />
          Live
        </span>
      </div>
      <div className="gpu-name">
        <Cpu size={16} />
        {g ? g.name.replace("NVIDIA GeForce ", "NVIDIA ") : "CPU processing"}
      </div>
      <div className="meters">
        {bars.map((b) => (
          <div className="meter" key={b.name}>
            <div>
              <span>{b.name}</span>
              <b>{b.value}</b>
            </div>
            <div className={"meter-track " + b.color}>
              <i style={{ width: Math.max(0, Math.min(100, b.pct)) + "%" }} />
            </div>
          </div>
        ))}
      </div>
      <div className="disk-foot">
        <HardDrive size={16} />
        <span>Available storage</span>
        <b>{gb(h.disk_free)}</b>
      </div>
    </section>
  )
}
export function Dashboard({ s, go, intake, open, mutate }: Props) {
  const [url, setUrl] = useState("")
  const cards = [
    {
      title: "Clips generated",
      value: num(s.stats.total),
      icon: Clapperboard,
      tint: "mint",
      sub: num(s.stats.today) + " today",
      route: "library",
    },
    {
      title: "Awaiting publication",
      value: num(s.stats.awaiting),
      icon: Layers3,
      tint: "amber",
      sub: "In publishing queue",
      route: "calendar",
    },
    {
      title: "Published clips",
      value: num(s.stats.published),
      icon: MonitorPlay,
      tint: "blue",
      sub: "Confirmed by platform",
      route: "calendar",
    },
    {
      title: "Average clip score",
      value: num(s.stats.score),
      icon: AudioLines,
      tint: "lilac",
      sub: "Estimated out of 100",
      route: "analytics",
    },
  ]
  const upcoming = s.posts.find((p) =>
    ["scheduled", "platform_scheduled"].includes(p.state),
  )
  const running = s.jobs.filter((j) => j.status === "running")
  const last = running[0] || s.jobs[0]
  return (
    <>
      <div className="page-intro">
        <div>
          <h1>Studio overview</h1>
          <p>Your local clipping and publishing workspace.</p>
        </div>
        <div className="autopilot">
          <Zap size={16} />
          <div>
            <strong>Autopilot</strong>
          </div>
          <Toggle
            value={s.settings.autopilot}
            disabled={s.settings.stopped}
            onChange={() =>
              void mutate(
                "settings",
                "PATCH",
                { autopilot: !s.settings.autopilot },
                "Autopilot " + (s.settings.autopilot ? "paused." : "enabled."),
              )
            }
            label="Enable Autopilot"
          />
        </div>
      </div>
      <section className="intake-hero">
        <Spectrum />
        <div className="hero-content">
          <div className="eyebrow">
            <span className="square-dot" />
            Source intake
          </div>
          <h2>Create clips from a video.</h2>
          <form
            className="hero-input"
            onSubmit={(e) => {
              e.preventDefault()
              intake("url", url)
            }}
          >
            <Link2 size={17} />
            <input
              aria-label="Source video URL"
              placeholder="Paste a video URL…"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
            />
            <button className="primary" type="submit">
              <Plus size={16} />
              Add source
            </button>
          </form>
          <div className="hero-links">
            <button onClick={() => intake("file")}>
              <Upload size={14} />
              Upload a file
            </button>
            <span />
            <button onClick={() => intake("bulk")}>
              <ListPlus size={15} />
              Bulk import
            </button>
          </div>
        </div>
      </section>
      <div className="stat-grid">
        {cards.map((c) => (
          <button
            className="stat-card"
            key={c.title}
            onClick={() => go(c.route as Route)}
          >
            <div className="stat-title">
              <span>{c.title}</span>
              <span className={"stat-icon " + c.tint}>
                <c.icon size={16} />
              </span>
            </div>
            <div className="stat-value">
              {c.value}
              {c.title === "Average clip score" && s.stats.score !== null && (
                <small>/100</small>
              )}
            </div>
            <span className="stat-note">{c.sub}</span>
          </button>
        ))}
      </div>
      <div className="dashboard-grid">
        <div className="dashboard-main">
          <section className="panel recent">
            <div className="panel-heading">
              <h2>
                <Film size={17} />
                Recent clips
              </h2>
              <button className="text-button" onClick={() => go("library")}>
                View library
                <ChevronRight size={14} />
              </button>
            </div>
            {s.clips.length ? (
              <div className="mini-grid">
                {s.clips.slice(0, 3).map((c) => (
                  <ClipCard key={c.id} clip={c} open={() => open(c)} />
                ))}
              </div>
            ) : (
              <Empty
                title="Your clips will appear here"
                detail="Import an authorized video to create your first clips."
              />
            )}
          </section>
          <section className="panel">
            <div className="panel-heading">
              <h2>
                <ListVideo size={18} />
                Processing queue
              </h2>
              <button className="text-button" onClick={() => go("queue")}>
                View queue
                <ChevronRight size={14} />
              </button>
            </div>
            {last ? (
              <div className="job-compact">
                <div className="source-icon">
                  <FileVideo size={20} />
                </div>
                <div className="grow">
                  <strong>{last.title}</strong>
                  <small>{last.operation}</small>
                </div>
                <StatePill value={last.status} />
              </div>
            ) : (
              <div className="quiet-row">
                <CheckCheck size={18} />
                Your processing queue is clear.
              </div>
            )}
            <div className="disk-foot">
              <Activity size={14} />
              <span>Failed jobs</span>
              <b>{num(s.stats.failed)}</b>
            </div>
          </section>
        </div>
        <div className="dashboard-side">
          <SystemMonitor s={s} />
          <section className="panel next-upload">
            <div className="panel-heading">
              <h2>
                <CalendarClock size={17} />
                Next publication
              </h2>
            </div>
            <div className="upcoming">
              <strong>{upcoming?.title || "No posts scheduled"}</strong>
              <small>
                {upcoming?.due
                  ? date(upcoming.due, {
                      weekday: "short",
                      hour: "numeric",
                      minute: "2-digit",
                    }) +
                    " · " +
                    upcoming.account
                  : "Your next scheduled upload will appear here."}
              </small>
            </div>
            <div
              className="disk-foot"
              title="Views reported by connected platforms"
            >
              <BarChart3 size={15} />
              <span>Total views</span>
              <b>{num(s.stats.views)}</b>
            </div>
          </section>
        </div>
      </div>
    </>
  )
}
export function Queue({
  s,
  mutate,
  intake,
}: {
  s: State
  mutate: Mutate
  intake: () => void
}) {
  const [tab, setTab] = useState("All jobs"),
    [expanded, setExpanded] = useState<string | null>(null)
  const list = s.jobs.filter(
    (j) =>
      tab === "All jobs" ||
      (tab === "Active" &&
        ["running", "pending", "retry"].includes(j.status)) ||
      (tab === "Completed" && j.status === "ready") ||
      (tab === "Needs original" && j.status === "awaiting_original") ||
      (tab === "Failed" && j.status === "failed"),
  )
  return (
    <>
      <Intro
        title="Processing queue"
        sub="Follow each source from acquisition through quality checks."
        action={
          <button className="primary" onClick={intake}>
            <Plus size={16} />
            Add source
          </button>
        }
      />
      <div className="tab-bar">
        {["All jobs", "Active", "Needs original", "Completed", "Failed"].map((v) => (
          <button
            key={v}
            className={tab === v ? "active" : ""}
            onClick={() => setTab(v)}
          >
            {v}
            {v === "All jobs" && <b>{s.jobs.length}</b>}
          </button>
        ))}
      </div>
      {!list.length ? (
        <section className="panel">
          <Empty
            icon="queue"
            title="No jobs in this view"
            detail="Every source moves through the queue automatically."
          />
        </section>
      ) : (
        <div className="stack">
          {list.map((j) => {
            const active = j.status === "running"
            const start = j.started ? new Date(j.started).getTime() : 0,
              elapsed = start
                ? Math.max(
                    0,
                    ((j.finished
                      ? new Date(j.finished)
                      : new Date()
                    ).getTime() -
                      start) /
                      1000,
                  )
                : 0
            return (
              <section key={j.id} className="panel job-detail">
                <button
                  className="job-head"
                  onClick={() => setExpanded(expanded === j.id ? null : j.id)}
                  aria-expanded={expanded === j.id}
                >
                  <div className="source-icon">
                    <FileVideo size={22} />
                  </div>
                  <div className="grow">
                    <h3>{j.title}</h3>
                    <small>
                      {j.creator || j.kind} ·{" "}
                      {date(j.created, {
                        month: "short",
                        day: "numeric",
                        hour: "numeric",
                        minute: "2-digit",
                      })}
                    </small>
                  </div>
                  <StatePill value={j.status} />
                  <ChevronRight
                    className={expanded === j.id ? "rotated" : ""}
                    size={17}
                  />
                </button>
                <div className="progress-info">
                  <span>{j.operation}</span>
                  <b>{Math.round(j.progress)}%</b>
                </div>
                <div className="meter-track mint">
                  <i style={{ width: j.progress + "%" }} />
                </div>
                {expanded === j.id && (
                  <div className="stage-list">
                    {s.stages.map((name, i) => (
                      <span key={name} className={i <= j.stage ? "done" : ""}>
                        {i < j.stage || j.status === "ready" ? (
                          <Check size={13} />
                        ) : (
                          <span className="dot-outline" />
                        )}
                        {name}
                      </span>
                    ))}
                  </div>
                )}
                {j.error && <p className="error">{j.error}</p>}
                {j.status==="awaiting_original" && <p className="quiet-row"><a href={s.sources.find(source=>source.id===j.source_id)?.url} rel="noreferrer" target="_blank">View source</a> · Attach the original here, or sync it to the originals-inbox folder using its YouTube video ID as the filename.</p>}
                <div className="job-foot">
                  <span>
                    <Clock3 size={13} />
                    {duration(elapsed)} elapsed
                    {active &&
                      j.progress > 13 &&
                      " · ~" +
                        duration((elapsed * (100 - j.progress)) / j.progress) +
                        " left"}
                  </span>
                  <div>
                    {j.stage > 2 && (
                      <a
                        className="subtle"
                        href={"/api/jobs/" + j.id + "/transcript"}
                      >
                        <Download size={13} />
                        Transcript
                      </a>
                    )}
                    {["failed","awaiting_original"].includes(j.status) && j.stage <= 1 && (
                      <label
                        className="subtle file-btn"
                        title="Continue with the authorized original video"
                      >
                        <Upload size={14} />
                        Attach original
                        <input
                          aria-label={
                            "Attach authorized original for " + j.title
                          }
                          type="file"
                          accept=".mp4,.mov,.mkv,.webm"
                          onChange={async (e) => {
                            const input = e.currentTarget
                            const file = input.files?.[0]
                            if (!file) return
                            const fd = new FormData()
                            fd.set("file", file)
                            await mutate(
                              "sources/" + j.source_id + "/original",
                              "POST",
                              fd,
                              "Original attached. Processing will resume.",
                            )
                            input.value = ""
                          }}
                        />
                      </label>
                    )}
                    {["failed", "retry"].includes(j.status) && (
                      <button
                        className="subtle"
                        onClick={() =>
                          void mutate(
                            "jobs/" + j.id + "/retry",
                            "POST",
                            {},
                            "Job queued for retry.",
                          )
                        }
                      >
                        <RefreshCw size={13} />
                        Retry
                      </button>
                    )}
                    {["ready", "failed"].includes(j.status) && (
                      <button
                        className="subtle"
                        onClick={() =>
                          void mutate(
                            "jobs/" + j.id + "/reprocess",
                            "POST",
                            {},
                            "A new processing run was queued.",
                          )
                        }
                      >
                        <RefreshCw size={13} />
                        Reprocess
                      </button>
                    )}
                  </div>
                </div>
              </section>
            )
          })}
        </div>
      )}
    </>
  )
}
export function Intro({
  title,
  sub,
  action,
}: {
  title: string
  sub: string
  action?: React.ReactNode
}) {
  return (
    <div className="page-intro">
      <div>
        <h1>{title}</h1>
        <p>{sub}</p>
      </div>
      {action}
    </div>
  )
}
export function Library({
  s,
  open,
  intake,
}: {
  s: State
  open: (c: Clip) => void
  intake: () => void
}) {
  const [query, setQuery] = useState(""),
    [sort, setSort] = useState("Newest first"),
    [filter, setFilter] = useState("All statuses")
  const status = (c: Clip) => {
    const matches = s.posts.filter((p) => p.clip_id === c.id)
    return (
      [
        "published",
        "platform_scheduled",
        "scheduled",
        "uploading",
        "verifying",
        "draft",
        "needs_action",
        "uploaded",
        "failed",
        "ready",
      ].find((t) => matches.some((p) => p.state === t)) || "ready"
    )
  }
  const clips = s.clips
    .filter(
      (c) =>
        (!query ||
          [c.title, c.creator, c.category, c.source_title]
            .join(" ")
            .toLowerCase()
            .includes(query.toLowerCase())) &&
        (filter === "All statuses" || status(c) === filter),
    )
    .sort((a, b) =>
      sort === "Highest score"
        ? b.score - a.score
        : sort === "Longest first"
          ? b.end - b.start - (a.end - a.start)
          : b.created.localeCompare(a.created),
    )
  return (
    <>
      <Intro
        title="Clip library"
        sub="Review, edit and export the clips your studio has produced."
        action={
          <button className="primary" onClick={intake}>
            <Plus size={16} />
            Add source
          </button>
        }
      />
      <div className="filterbar">
        <label className="search-box">
          <Search size={16} />
          <input
            placeholder="Search clips or creators…"
            aria-label="Search clips or creators"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        <Select
          value={filter}
          onChange={setFilter}
          options={[
            "All statuses",
            ...[
              "ready",
              "scheduled",
              "published",
              "draft",
              "needs_action",
              "uploaded",
              "failed",
            ].map((k): [string, string] => [k, label(k)]),
          ]}
        />
        <Select
          value={sort}
          onChange={setSort}
          options={["Newest first", "Highest score", "Longest first"]}
        />
      </div>
      <div className="result-count">
        {clips.length} {clips.length === 1 ? "clip" : "clips"}
      </div>
      {clips.length ? (
        <div className="library-grid">
          {clips.map((c) => (
            <ClipCard
              full
              key={c.id}
              status={status(c)}
              clip={c}
              open={() => open(c)}
            />
          ))}
        </div>
      ) : (
        <section className="panel">
          <Empty
            title="No matching clips"
            detail={
              s.clips.length
                ? "Try a different search or publishing status."
                : "Import a video to fill your local library."
            }
          />
        </section>
      )}
    </>
  )
}
export function Sources({
  s,
  intake,
  edit,
  remove,
  rights,
}: {
  s: State
  intake: (m: IntakeMode) => void
  edit: (m: Record<string, any>) => void
  remove: (id: string) => void
  rights: (id: string) => void
}) {
  return (
    <>
      <Intro
        title="Sources"
        sub="Import authorized videos and manage the creators you monitor."
        action={
          <button className="primary" onClick={() => intake("url")}>
            <Plus size={16} />
            Add source
          </button>
        }
      />
      <div className="source-tiles">
        {(
          [
            ["url", "Video URL", "Import an authorized online video.", Link2],
            ["file", "Local file", "Add a video from your computer.", Upload],
            [
              "bulk",
              "Bulk URLs",
              "Queue several video links together.",
              ListPlus,
            ],
            ["feed", "Creator feed", "Monitor a creator for new videos.", Rss],
          ] as const
        ).map(([key, title, detail, Icon]) => (
          <button key={key} onClick={() => intake(key)}>
            <span className="tile-icon">
              <Icon size={21} />
            </span>
            <strong>{title}</strong>
            <small>{detail}</small>
          </button>
        ))}
      </div>
      <section className="panel">
        <div className="panel-heading">
          <h2>
            <Database size={17} />
            Source library
          </h2>
          <span className="count">{s.sources.length}</span>
        </div>
        {s.sources.length ? (
          s.sources.map((src) => (
            <div key={src.id} className="list-row">
              <div className="source-icon">
                <FileVideo size={19} />
              </div>
              <div className="grow">
                <strong>{src.title}</strong>
                <small>
                  {src.creator || src.kind} ·{" "}
                  {src.info.duration ? duration(src.info.duration) + " · " : ""}
                  {src.kind}
                </small>
              </div>
              <button
                className={src.permission.revoked ? "danger-text" : "granted"}
                title="Manage source authorization"
                onClick={() => rights(src.id)}
              >
                <ShieldCheck size={14} />
                {src.permission.revoked ? "Revoked" : "Authorized"}
              </button>
            </div>
          ))
        ) : (
          <Empty
            title="No sources yet"
            detail="Choose an import method to get started."
            icon="folder"
          />
        )}
      </section>
      <section className="panel spaced">
        <div className="panel-heading">
          <h2>
            <Radio size={17} />
            Creator monitors
          </h2>
          <button className="text-button" onClick={() => intake("feed")}>
            <Plus size={14} />
            Add monitor
          </button>
        </div>
        {s.monitors.length ? (
          s.monitors.map((m) => (
            <div className="list-row" key={m.id}>
              <Rss size={19} />
              <div className="grow">
                <strong>{m.name}</strong>
                <small>
                  {m.config.enabled
                    ? "Every " + m.config.minutes + " min"
                    : "Disabled"}{" "}
                  · {m.detail}
                </small>
              </div>
              <button className="btn" onClick={() => edit(m)}>
                Configure
              </button>
              <button className="subtle" onClick={() => remove(m.id)}>
                Remove
              </button>
            </div>
          ))
        ) : (
          <div className="quiet-row">
            Authorized feeds appear here when you add a creator monitor.
          </div>
        )}
      </section>
    </>
  )
}
