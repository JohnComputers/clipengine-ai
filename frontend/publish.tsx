import { useEffect, useMemo, useState } from "react"
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"
import {
  Activity,
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  Clapperboard,
  Download,
  ExternalLink,
  Film,
  FolderOutput,
  Music2,
  Plus,
  Save,
  ShieldCheck,
  SlidersHorizontal,
  Trash2,
  TriangleAlert,
  Upload,
  Video,
  Watch,
  Youtube,
} from "lucide-react"
import {
  type State,
  type Clip,
  type Post,
  type Notice,
  type Mutate,
  api,
  date,
  duration,
  errorText,
  label,
  num,
} from "./model"
import { Empty, Field, Select, StatePill } from "./ui"
import { Intro } from "./workspace"

const isPending = (p: Post) =>
  ["ready", "needs_action", "draft"].includes(p.state)
export function Calendar({
  s,
  open,
  mutate,
}: {
  s: State
  open: (c: Clip) => void
  mutate: Mutate
}) {
  const [month, setMonth] = useState(
      () => new Date(new Date().getFullYear(), new Date().getMonth(), 1),
    ),
    [platform, setPlatform] = useState("All platforms"),
    [view, setView] = useState("Calendar"),
    [day, setDay] = useState<string | null>(null)
  const key = (d: Date) =>
    [
      d.getFullYear(),
      String(d.getMonth() + 1).padStart(2, "0"),
      String(d.getDate()).padStart(2, "0"),
    ].join("-")
  const today = key(new Date()),
    first = new Date(month)
  first.setDate(1 - ((first.getDay() + 6) % 7))
  const days = Array.from(
    {
      length:
        Math.ceil(
          (((month.getDay() + 6) % 7) +
            new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate()) /
            7,
        ) * 7,
    },
    (_, i) =>
      new Date(first.getFullYear(), first.getMonth(), first.getDate() + i),
  )
  const posts = s.posts.filter(
    (p) => platform === "All platforms" || p.platform === platform,
  )
  const filtered = posts.filter((p) =>
    view === "Awaiting action"
      ? isPending(p)
      : p.due &&
        (day
          ? key(new Date(p.due)) === day
          : new Date(p.due).getMonth() === month.getMonth() &&
            new Date(p.due).getFullYear() === month.getFullYear()),
  )
  const navigate = (n: number) => {
    setMonth(new Date(month.getFullYear(), month.getMonth() + n, 1))
    setDay(null)
  }
  function move(pid: string, d: Date) {
    const p = posts.find((p) => p.id === pid)
    if (!p?.due) return
    const from = new Date(p.due)
    const when = new Date(
      d.getFullYear(),
      d.getMonth(),
      d.getDate(),
      from.getHours(),
      from.getMinutes(),
    )
    void mutate(
      "posts/" + pid,
      "PATCH",
      { due: when.toISOString() },
      "Post rescheduled.",
    )
  }
  return (
    <>
      <Intro
        title="Publishing calendar"
        sub="Manage release dates, platform transfers and posts that need your consent."
      />
      {s.accounts.filter(a=>a.platform==="YouTube" && a.config.automatic).map(a=>{
        const day=(t:string)=>new Intl.DateTimeFormat("en-CA",{timeZone:a.config.timezone,year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date(t));
        const today=day(s.server_time);
        const tomorrow=new Date(Date.parse(today+"T12:00:00Z")+86400000).toISOString().slice(0,10);
        const booked=s.posts.filter(p=>p.account_id===a.id && p.due && ["scheduled","platform_scheduled","uploading","verifying","published","uploaded"].includes(p.state));
        const count=(date:string)=>booked.filter(p=>day(p.due!)===date).length;
        return <section className="panel form-body spaced" key={a.id}><strong>{a.name} · Daily releases</strong><p>Today {count(today)} / {a.config.daily_limit} booked · Tomorrow {count(tomorrow)} / {a.config.daily_limit} booked</p><small>{a.config.slots.join(" · ")} · {a.config.timezone}{a.config.paused?" · Paused":""}</small></section>
      })}
      <div className="filterbar">
        <div className="segmented compact">
          {["Calendar", "Awaiting action"].map((t) => (
            <button
              className={t === view ? "active" : ""}
              onClick={() => setView(t)}
              key={t}
            >
              {t}
            </button>
          ))}
        </div>
        <div className="grow" />
        <Select
          value={platform}
          onChange={setPlatform}
          options={["All platforms", "YouTube", "TikTok"]}
        />
      </div>
      {view === "Calendar" && (
        <section className="panel cal-panel">
          <div className="panel-heading">
            <h2>
              {month.toLocaleDateString(undefined, {
                month: "long",
                year: "numeric",
              })}
            </h2>
            <div className="row">
              <button
                className="icon-btn"
                aria-label="Previous month"
                onClick={() => navigate(-1)}
              >
                <ChevronLeft size={17} />
              </button>
              <button
                className="btn small"
                onClick={() => {
                  setMonth(
                    new Date(
                      new Date().getFullYear(),
                      new Date().getMonth(),
                      1,
                    ),
                  )
                  setDay(null)
                }}
              >
                Today
              </button>
              <button
                className="icon-btn"
                aria-label="Next month"
                onClick={() => navigate(1)}
              >
                <ChevronRight size={17} />
              </button>
            </div>
          </div>
          <div className="calendar-grid">
            {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((n) => (
              <strong className="dow" key={n}>
                {n}
              </strong>
            ))}
            {days.map((d) => {
              const k = key(d),
                items = posts.filter((p) => p.due && key(new Date(p.due)) === k)
              return (
                <div
                  key={k}
                  className={
                    "cal-day " +
                    (d.getMonth() !== month.getMonth() ? "outside " : "") +
                    (day === k ? "selected" : "")
                  }
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={(e) => {
                    e.preventDefault()
                    move(e.dataTransfer.getData("text/plain"), d)
                  }}
                >
                  <button
                    aria-label={"Show posts on " + k}
                    className={k === today ? "today" : ""}
                    onClick={() => setDay(k === day ? null : k)}
                  >
                    {d.getDate()}
                  </button>
                  {items.slice(0, 3).map((p) => (
                    <button
                      draggable={p.state === "scheduled"}
                      onDragStart={(e) =>
                        e.dataTransfer.setData("text/plain", p.id)
                      }
                      className={"cal-event " + p.platform.toLowerCase()}
                      key={p.id}
                      onClick={() =>
                        open(s.clips.find((c) => c.id === p.clip_id)!)
                      }
                    >
                      {p.title}
                    </button>
                  ))}
                </div>
              )
            })}
          </div>
        </section>
      )}
      <section className="panel spaced">
        <div className="panel-heading">
          <h2>
            {view === "Awaiting action"
              ? "Publishing queue"
              : day
                ? "Posts for " + day
                : "This month’s posts"}
          </h2>
          <span className="count">{filtered.length}</span>
        </div>
        {filtered.length ? (
          filtered.map((p) => (
            <div key={p.id} className="list-row">
              <div className="source-icon">
                {p.platform === "YouTube" ? (
                  <Youtube size={20} />
                ) : (
                  <Music2 size={20} />
                )}
              </div>
              <div className="grow">
                <button
                  className="plain-title"
                  onClick={() => open(s.clips.find((c) => c.id === p.clip_id)!)}
                >
                  {p.title}
                </button>
                <small>
                  {p.platform} · {p.account || "Local export"}
                  {p.due
                    ? " · " +
                      date(p.due, {
                        month: "short",
                        day: "numeric",
                        hour: "numeric",
                        minute: "2-digit",
                      })
                    : ""}
                </small>
                <small>{p.detail}</small>
              </div>
              <StatePill value={p.state} />
              {p.state === "scheduled" && (
                <button
                  className="subtle"
                  onClick={() =>
                    void mutate(
                      "posts/" + p.id,
                      "PATCH",
                      { cancel: true },
                      "Schedule cancelled.",
                    )
                  }
                >
                  Cancel
                </button>
              )}
              {p.state === "needs_action" && p.account_id && (
                <button
                  className="btn small"
                  onClick={() =>
                    void mutate(
                      "posts/" + p.id,
                      "PATCH",
                      { resume: true },
                      "Checking the saved upload session.",
                    )
                  }
                >
                  Resume
                </button>
              )}
            </div>
          ))
        ) : (
          <div className="quiet-row">
            <CalendarDays size={17} />
            {view === "Awaiting action"
              ? "No posts currently need action."
              : "No posts scheduled for this period."}
          </div>
        )}
      </section>
    </>
  )
}
export function Analytics({ s }: { s: State }) {
  const [range, setRange] = useState("30 days"),
    [measure, setMeasure] = useState("views"),
    [group, setGroup] = useState("Day"),
    [localMode, setLocalMode] = useState("Clip score")
  const since = Date.now() - Number.parseInt(range) * 86400000
  const all = s.metrics.filter(
    (m) => new Date(m.day + "T23:59:59").getTime() >= since,
  )
  const grouped = new Map<string, number>()
  const last = new Map<string, number>()
  for (const m of all) {
    let k =
      group === "Day"
        ? m.day
        : group === "Creator"
          ? m.creator || "Uncredited"
          : group === "Category"
            ? m.category
            : group === "Caption style"
              ? m.caption
              : group === "Clip length"
                ? Math.floor(m.length / 10) * 10 +
                  "–" +
                  (Math.floor(m.length / 10) * 10 + 9) +
                  " s"
                : group === "Predicted score"
                  ? String(Math.floor(m.score / 10) * 10) + "s"
                  : m.published_at
                    ? new Date(m.published_at).getHours() + ":00"
                    : "Unknown"
    let v = m.body[measure]
    if (typeof v !== "number") continue
    if (m.origin === "TikTok cumulative") {
      const prev = last.get(m.post_id)
      last.set(m.post_id, v)
      if (prev === undefined) continue
      v = Math.max(0, v - prev)
    }
    grouped.set(k, (grouped.get(k) || 0) + v)
  }
  const points = Array.from(grouped, ([name, value]) => ({ name, value }))
  const localPoints = s.clips
    .filter((c) => new Date(c.created).getTime() >= since)
    .slice(0, 20)
    .reverse()
    .map((c) => ({
      name: c.title,
      value: localMode === "Clip score" ? c.score : Math.round(c.end - c.start),
    }))
  const formatTooltip = (v: any) => num(Number(v))
  const theme = {
    background: "#151a1d",
    border: "1px solid #374047",
    color: "#f1f3f1",
    borderRadius: 6,
  }
  return (
    <>
      <Intro
        title="Analytics"
        sub="Explore local clip quality and performance reported by connected accounts."
        action={
          <Select
            value={range}
            onChange={setRange}
            options={["7 days", "30 days", "90 days", "365 days"]}
          />
        }
      />
      <div className="analytics-stats">
        {[
          ["Total views", num(s.stats.views)],
          ["Published clips", num(s.stats.published)],
          ["Average clip score", num(s.stats.score)],
          ["Failed jobs", num(s.stats.failed)],
        ].map(([l, n]) => (
          <div className="panel analytic-stat" key={l}>
            <small>{l}</small>
            <strong>{n}</strong>
          </div>
        ))}
      </div>
      <section className="panel chart-panel">
        <div className="panel-heading">
          <h2>
            <Activity size={17} />
            Platform performance
          </h2>
          <div className="row">
            <Select
              value={measure}
              onChange={setMeasure}
              options={[
                ["views", "Views"],
                ["likes", "Likes"],
                ["comments", "Comments"],
                ["shares", "Shares"],
                ["estimatedMinutesWatched", "Watch minutes"],
                ["subscribersGained", "Subscribers gained"],
              ]}
            />
            <Select
              value={group}
              onChange={setGroup}
              options={[
                "Day",
                "Creator",
                "Category",
                "Caption style",
                "Clip length",
                "Publishing hour",
                "Predicted score",
              ]}
            />
          </div>
        </div>
        {points.length ? (
          <div className="chart">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart
                data={points}
                margin={{ left: 0, top: 15, right: 20, bottom: 5 }}
              >
                <CartesianGrid
                  stroke="#39433b"
                  strokeDasharray="3 5"
                  vertical={false}
                />
                <XAxis dataKey="name" stroke="#88938e" fontSize={12} />
                <YAxis stroke="#88938e" fontSize={12} />
                <Tooltip contentStyle={theme} formatter={formatTooltip} />
                <Area
                  type="monotone"
                  dataKey="value"
                  name={measure}
                  stroke="#b0ef72"
                  fill="#9ed667"
                  fillOpacity={0.15}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <Empty
            icon="queue"
            title="Waiting for platform analytics"
            detail="Connect an account and publish a clip to see official performance data here."
          />
        )}
      </section>
      <section className="panel chart-panel spaced">
        <div className="panel-heading">
          <h2>
            <Clapperboard size={17} />
            Clip performance estimates
          </h2>
          <Select
            value={localMode}
            onChange={setLocalMode}
            options={["Clip score", "Clip length"]}
          />
        </div>
        {localPoints.length ? (
          <div className="chart">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={localPoints}
                margin={{ top: 15, right: 25, bottom: 5, left: 0 }}
              >
                <CartesianGrid
                  stroke="#39433b"
                  strokeDasharray="3 5"
                  vertical={false}
                />
                <XAxis
                  dataKey="name"
                  tickFormatter={(v) =>
                    v.length > 21 ? v.slice(0, 19) + "…" : v
                  }
                  fontSize={12}
                  stroke="#8e9791"
                />
                <YAxis
                  domain={localMode === "Clip score" ? [0, 100] : [0, "auto"]}
                  fontSize={12}
                  stroke="#8e9791"
                />
                <Tooltip contentStyle={theme} cursor={{ fill: "#70846c22" }} />
                <Bar
                  dataKey="value"
                  name={localMode}
                  fill="#a9db79"
                  maxBarSize={68}
                  radius={[4, 4, 0, 0]}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        ) : (
          <Empty
            title="No clip estimates yet"
            detail="Completed clips add their local estimates to this chart."
          />
        )}
      </section>
    </>
  )
}
export function ClipDetail({
  c,
  s,
  notice,
  refresh,
  close,
  settings,
}: {
  c: Clip
  s: State
  notice: Notice
  refresh: () => Promise<void>
  close: () => void
  settings: () => void
}) {
  const [tab, setTab] = useState("Overview"),
    [title, setTitle] = useState(c.title),
    [description, setDescription] = useState(c.meta.description),
    [caption, setCaption] = useState(c.meta.tiktok_caption || ""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [confirm, setConfirm] = useState(false),
    [rating, setRating] = useState(""),
    [aid, setAid] = useState(s.accounts[0]?.id || ""),
    [privacy, setPrivacy] = useState("private"),
    [due, setDue] = useState(""),
    [consent, setConsent] = useState(false),
    [mode, setMode] = useState("draft"),
    [creator, setCreator] = useState<any>(null),
    [flags, setFlags] = useState<Record<string, boolean>>({})
  const account = s.accounts.find((a) => a.id === aid)
  useEffect(() => {
    setConsent(false)
    setCreator(null)
    setFlags({})
    setMode("draft")
    setPrivacy(account?.platform === "TikTok" ? "" : "private")
    if (account?.platform === "TikTok") {
      let live = true
      api("accounts/" + aid + "/creator")
        .then((v) => {
          if (live) setCreator(v)
        })
        .catch((e) => {
          if (live) setError(errorText(e))
        })
      return () => {
        live = false
      }
    }
  }, [aid, account?.platform])
  async function action(fn: () => Promise<any>, message: string) {
    setBusy(true)
    setError("")
    try {
      await fn()
      await refresh()
      notice(message)
      return true
    } catch (e) {
      setError(errorText(e))
      return false
    } finally {
      setBusy(false)
    }
  }
  const checkbox = (key: string, name: string, disabled = false) => (
    <label className="check">
      <input
        type="checkbox"
        checked={!!flags[key]}
        disabled={disabled}
        onChange={(e) => setFlags({ ...flags, [key]: e.target.checked })}
      />
      {name}
    </label>
  )
  return (
    <div className="detail-layout">
      <div className="video-side">
        <video
          key={c.id}
          controls
          playsInline
          preload="metadata"
          poster={c.thumbnail}
          src={c.media}
        />
        <div className="video-facts">
          <span>9:16 · 1080 × 1920</span>
          <span>H.264 / AAC</span>
        </div>
        <a className="btn" href={c.media + "?download=true"}>
          <Download size={15} />
          Download MP4
        </a>
        <a className="btn" href={"/api/clips/" + c.id + "/export"}>
          <FolderOutput size={15} />
          Export publishing kit
        </a>
      </div>
      <div className="detail-panel">
        <div className="segmented compact">
          {["Overview", "Edit", "Publish"].map((t) => (
            <button
              key={t}
              className={t === tab ? "active" : ""}
              onClick={() => {
                setTab(t)
                setError("")
              }}
            >
              {t}
            </button>
          ))}
        </div>
        {tab === "Overview" && (
          <>
            <h3 className="clip-name">{c.title}</h3>
            <p className="muted">{c.creator || c.source_title}</p>
            <div className="detail-grid">
              {[
                ["Clip score", num(c.score) + " / 100"],
                ["Source range", duration(c.start) + " – " + duration(c.end)],
                ["Layout", c.layout],
                ["Captions", c.caption],
                ["Content", c.category],
                ["Evaluation", c.meta.evaluation],
              ].map(([k, v]) => (
                <div key={k}>
                  <small>{k}</small>
                  <b>{v}</b>
                </div>
              ))}
            </div>
            <div className="qa">
              <strong>
                <ShieldCheck size={16} />
                Quality checks passed
              </strong>
              <ul>
                {c.qa.checks.map((v: string) => (
                  <li key={v}>{v}</li>
                ))}
              </ul>
            </div>
            {c.meta.concerns?.length > 0 && (
              <div className="callout">
                <small>{c.meta.concerns.join(" ")}</small>
              </div>
            )}
            <details className="native-details">
              <summary>Transcript excerpt</summary>
              <p>{c.meta.transcript}</p>
            </details>
            <details className="native-details">
              <summary>Independent performance feedback</summary>
              <Field
                name="Your own outcome rating (0–100)"
                hint="The studio can adjust scoring after 30 independently rated clips."
              >
                <input
                  type="number"
                  min={0}
                  max={100}
                  value={rating}
                  onChange={(e) => setRating(e.target.value)}
                />
              </Field>
              <button
                className="btn small"
                disabled={!rating || busy}
                onClick={() =>
                  void action(
                    () =>
                      api("clips/" + c.id + "/outcome", "POST", {
                        rating: Number(rating),
                      }),
                    "Outcome saved.",
                  )
                }
              >
                Save rating
              </button>
            </details>
          </>
        )}
        {tab === "Edit" && (
          <div className="stack">
            <Field name="Clip title">
              <input
                maxLength={100}
                value={title}
                onChange={(e) => setTitle(e.target.value)}
              />
            </Field>
            <Field name="YouTube description">
              <textarea
                rows={5}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            </Field>
            <Field name="TikTok caption">
              <textarea
                rows={3}
                value={caption}
                onChange={(e) => setCaption(e.target.value)}
              />
            </Field>
            <button
              disabled={busy}
              className="primary"
              onClick={() =>
                void action(
                  () =>
                    api("clips/" + c.id, "PATCH", {
                      title,
                      description,
                      tiktok_caption: caption,
                    }),
                  "Publishing metadata saved.",
                )
              }
            >
              <Save size={15} />
              Save changes
            </button>
            <button
              disabled={busy}
              className="btn"
              onClick={() =>
                void action(
                  () => api("clips/" + c.id + "/regenerate", "POST", {}),
                  "Regeneration queued with the current editing settings.",
                )
              }
            >
              {busy ? "Working…" : "Regenerate video"}
            </button>
            <button
              className="danger-text"
              onClick={() => setConfirm(!confirm)}
            >
              <Trash2 size={14} />
              Delete clip
            </button>
            {confirm && (
              <div className="callout">
                <p>Delete this clip, its local file and queue entries?</p>
                <button
                  className="danger"
                  onClick={async () => {
                    if (
                      await action(
                        () => api("clips/" + c.id, "DELETE"),
                        "Clip deleted.",
                      )
                    )
                      close()
                  }}
                >
                  Delete permanently
                </button>
              </div>
            )}
          </div>
        )}
        {tab === "Publish" &&
          (!s.accounts.length ? (
            <div className="stack">
              <h3>Publishing accounts</h3>
              <p className="muted">
                Connect an account to schedule this clip. The publishing kit
                includes the finished video, captions for posting, and creator
                attribution.
              </p>
              <button className="primary" onClick={settings}>
                Connect an account
              </button>
              <a className="btn" href={"/api/clips/" + c.id + "/export"}>
                <Download size={15} />
                Export publishing kit
              </a>
            </div>
          ) : (
            <form
              className="stack"
              onSubmit={(e) => {
                e.preventDefault()
                void action(
                  () =>
                    api("publish/" + c.id, "POST", {
                      account_id: aid,
                      due: due ? new Date(due).toISOString() : null,
                      options: { consent, mode, caption, privacy, ...flags },
                    }),
                  "Post added to the publishing schedule.",
                )
              }}
            >
              <Field name="Publishing account">
                <Select
                  value={aid}
                  onChange={setAid}
                  options={s.accounts.map((a) => [
                    a.id,
                    a.name + " · " + a.platform,
                  ])}
                />
              </Field>
              {account?.platform === "YouTube" ? (
                <>
                  <Field name="Privacy">
                    <Select
                      value={privacy}
                      onChange={setPrivacy}
                      options={["private", "unlisted", "public"]}
                    />
                  </Field>
                  {privacy === "public" &&
                    checkbox(
                      "platform_schedule",
                      "Upload privately now and let YouTube release it at the selected time",
                    )}
                  {checkbox("made_for_kids", "Made for kids")}
                  {checkbox(
                    "synthetic",
                    "Contains realistic altered or synthetic content",
                  )}
                </>
              ) : (
                <>
                  <Field name="TikTok delivery">
                    <Select
                      value={mode}
                      onChange={setMode}
                      options={
                        creator?.direct
                          ? [
                              ["draft", "Send to creator inbox"],
                              ["direct", "Direct post"],
                            ]
                          : [["draft", "Send to creator inbox"]]
                      }
                    />
                  </Field>
                  {mode === "direct" && (
                    <>
                      <strong>{creator?.creator.creator_nickname}</strong>
                      <Field name="Privacy">
                        <Select
                          value={privacy}
                          onChange={setPrivacy}
                          options={[
                            ["", "Select privacy"],
                            ...(creator?.creator.privacy_level_options || []),
                          ]}
                        />
                      </Field>
                      {checkbox(
                        "allow_comments",
                        "Allow comments",
                        creator?.creator.comment_disabled,
                      )}
                      {checkbox(
                        "allow_duet",
                        "Allow Duet",
                        creator?.creator.duet_disabled,
                      )}
                      {checkbox(
                        "allow_stitch",
                        "Allow Stitch",
                        creator?.creator.stitch_disabled,
                      )}
                      {checkbox("branded", "Paid partnership")}
                      {checkbox("own_brand", "Promotes my own brand")}
                      {checkbox("synthetic", "AI-generated content")}
                      <Field name="Post caption">
                        <textarea
                          value={caption}
                          onChange={(e) => setCaption(e.target.value)}
                        />
                      </Field>
                    </>
                  )}
                </>
              )}
              <Field
                name="Publish time"
                hint="Leave blank to use this account’s next available slot."
              >
                <input
                  type="datetime-local"
                  value={due}
                  onChange={(e) => setDue(e.target.value)}
                />
              </Field>
              <label className="check rights">
                <input
                  type="checkbox"
                  checked={consent}
                  onChange={(e) => setConsent(e.target.checked)}
                />
                {account?.platform === "TikTok"
                  ? "I reviewed this clip, approve the selected delivery and agree to TikTok’s Music Usage Confirmation."
                  : "I approve this video, account, privacy and audience setting."}
              </label>
              {account?.platform === "TikTok" && (
                <a
                  className="subtle"
                  href="https://www.tiktok.com/legal/page/global/music-usage-confirmation/en"
                  target="_blank"
                  rel="noreferrer"
                >
                  Music Usage Confirmation
                  <ExternalLink size={12} />
                </a>
              )}
              <button
                className="primary"
                disabled={busy || !consent || (mode === "direct" && !privacy)}
              >
                Schedule clip
              </button>
            </form>
          ))}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </div>
    </div>
  )
}
