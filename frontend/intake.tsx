import { useState } from "react"
import {
  Check,
  ChevronDown,
  FileVideo,
  Link2,
  ListPlus,
  Plus,
  Radio,
  Rss,
  Settings2,
  Upload,
} from "lucide-react"
import { api, errorText, type State, type Notice } from "./model"
import { Field, FileChoice, Select, Toggle } from "./ui"
export type IntakeMode = "url" | "bulk" | "file" | "feed"
export function Intake({
  state,
  mode: initial = "url",
  seed = "",
  done,
  notice,
  existing,
}: {
  state: State
  mode?: IntakeMode
  seed?: string
  done: (m: IntakeMode) => void
  notice: Notice
  existing?: Record<string, any>
}) {
  const e = existing?.config || {},
    o = e.options || {}
  const [mode, setMode] = useState<IntakeMode>(initial),
    [url, setUrl] = useState(existing?.url || seed),
    [file, setFile] = useState<File | null>(null),
    [rights, setRights] = useState(!!o.authorized),
    [basis, setBasis] = useState(o.permission || ""),
    [access, setAccess] = useState(!!o.platform_download)
  const [creator, setCreator] = useState(existing?.name || o.creator || ""),
    [direct, setDirect] = useState(""),
    [cat, setCat] = useState(o.category || "Automatic"),
    [qty, setQty] = useState(o.max_clips || state.settings.max_clips),
    [layout, setLayout] = useState(o.layout || "Automatic"),
    [details, setDetails] = useState(!!existing)
  const [mins, setMins] = useState(e.minutes || 60),
    [minDur, setMinDur] = useState(e.min_duration || 15),
    [maxDur, setMaxDur] = useState(e.max_duration || 14400),
    [include, setInclude] = useState(!!e.start_existing),
    [enabled, setEnabled] = useState(e.enabled ?? true),
    [targets, setTargets] = useState<string[]>(o.targets || [])
  const [busy, setBusy] = useState(false),
    [err, setErr] = useState("")
  const platform = /youtu\.be|youtube\.com|twitch\.tv/i.test(url)
  async function submit(evt: React.FormEvent) {
    evt.preventDefault()
    setErr("")
    if (!rights) {
      setErr("Confirm source authorization to continue.")
      return
    }
    setBusy(true)
    try {
      const options = {
        authorized: rights,
        permission: basis,
        creator,
        category: cat,
        max_clips: Number(qty),
        layout,
        platform_download: access,
        media_url: direct,
        targets,
      }
      if (mode === "feed") {
        await api("monitors", "POST", {
          id: existing?.id,
          name: creator,
          url,
          config: {
            enabled,
            minutes: Number(mins),
            min_duration: Number(minDur),
            max_duration: Number(maxDur),
            options,
            start_existing: include,
          },
        })
        notice("Creator monitor saved.")
      } else {
        let res
        if (mode === "file") {
          if (!file) throw Error("Choose a video file first.")
          const data = new FormData()
          data.set("file", file)
          data.set("options", JSON.stringify(options))
          res = await api("sources/file", "POST", data)
        } else {
          res = await api("sources/urls", "POST", {
            urls: url
              .split(/[\n,]+/)
              .map((s: string) => s.trim())
              .filter(Boolean),
            options,
          })
        }
        if (res.errors?.length) {
          if (res.added.length) notice(res.added.length + " sources queued.")
          setUrl(res.errors.map((a: any) => a.url).join("\n"))
          throw Error(res.errors.map((a: any) => a.detail).join(" "))
        }
        notice(
          res.added.length +
            " source" +
            (res.added.length === 1 ? "" : "s") +
            " added to the processing queue.",
        )
      }
      done(mode)
    } catch (e) {
      setErr(errorText(e))
    } finally {
      setBusy(false)
    }
  }
  return (
    <form className="intake form-body" onSubmit={submit}>
      {!existing && (
        <div className="segmented">
          {(
            [
              ["url", "Video URL", Link2],
              ["file", "Local file", FileVideo],
              ["bulk", "Bulk URLs", ListPlus],
              ["feed", "Creator feed", Rss],
            ] as const
          ).map(([m, name, Icon]) => (
            <button
              key={m}
              type="button"
              className={mode === m ? "active" : ""}
              onClick={() => {
                setMode(m)
                setErr("")
              }}
            >
              <Icon size={15} />
              {name}
            </button>
          ))}
        </div>
      )}
      {mode === "file" ? (
        <FileChoice file={file} setFile={setFile} />
      ) : (
        <Field
          name={
            mode === "feed"
              ? "Public creator feed"
              : mode === "bulk"
                ? "Video URLs"
                : "Video URL"
          }
          hint={
            mode === "feed"
                ? "Use a creator’s direct-media feed, a YouTube channel URL or an @handle URL. Viewing links can wait in the queue for an original."
              : mode === "bulk"
                ? "Put each source URL on its own line."
                : undefined
          }
        >
          {mode === "bulk" ? (
            <textarea
              required
              rows={4}
              placeholder="One public video URL per line"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
            />
          ) : (
            <input
              required
              type="url"
              placeholder={
                mode === "feed" ? "https://creator.com/feed.xml" : "https://…"
              }
              value={url}
              onChange={(e) => setUrl(e.target.value)}
            />
          )}
        </Field>
      )}
      {mode === "feed" && (
        <Field name="Creator name">
          <input
            value={creator}
            required
            onChange={(e) => setCreator(e.target.value)}
            placeholder="Name this source"
          />
        </Field>
      )}
      {platform && mode !== "file" && (
        <div className="callout">
          <strong>Platform download access</strong>
          <p>
            Use the creator’s link to the video file, upload the original under
            Local file, or confirm platform download permission.
          </p>
          {mode === "url" && (
            <Field name="Direct video file URL (optional)">
              <input
                type="url"
                placeholder="https://example.com/original.mp4"
                value={direct}
                onChange={(e) => setDirect(e.target.value)}
              />
            </Field>
          )}
          <label className="check">
            <input
              type="checkbox"
              checked={access}
              onChange={(e) => setAccess(e.target.checked)}
            />
            The platform permits this download.
          </label>
        </div>
      )}
      <div className="two-col">
        <Field name="Clips per source">
          <input
            required
            type="number"
            min={1}
            max={30}
            value={qty}
            onChange={(e) => setQty(e.target.value)}
          />
        </Field>
        <Field name="Content category">
          <Select value={cat} onChange={setCat} options={state.categories} />
        </Field>
      </div>
      <button
        type="button"
        className="disclosure"
        onClick={() => setDetails(!details)}
        aria-expanded={details}
      >
        <Settings2 size={16} />
        Source preferences
        <ChevronDown size={15} />
      </button>
      {details && (
        <div className="sub-form">
          {mode !== "feed" && (
            <Field name="Creator credit">
              <input
                value={creator}
                onChange={(e) => setCreator(e.target.value)}
                placeholder="As credited in the source"
              />
            </Field>
          )}
          <Field name="Framing layout">
            <Select
              value={layout}
              onChange={setLayout}
              options={state.layouts}
            />
          </Field>
          <Field name="Authorization record">
            <input
              value={basis}
              onChange={(e) => setBasis(e.target.value)}
              placeholder="For example, I recorded and own this video"
            />
          </Field>
          {state.accounts.length > 0 && (
            <fieldset>
              <legend>Target accounts</legend>
              {state.accounts.map((a) => (
                <label key={a.id} className="check">
                  <input
                    type="checkbox"
                    checked={targets.includes(a.id)}
                    onChange={(e) =>
                      setTargets(
                        e.target.checked
                          ? [...targets, a.id]
                          : targets.filter((v) => v !== a.id),
                      )
                    }
                  />
                  {a.name} · {a.platform}
                </label>
              ))}
            </fieldset>
          )}
        </div>
      )}
      {mode === "feed" && (
        <div className="sub-form">
          <div className="row between">
            <span>Monitor this feed</span>
            <Toggle
              value={enabled}
              onChange={() => setEnabled(!enabled)}
              label="Monitor this feed"
            />
          </div>
          <div className="three-col">
            <Field name="Check every (min)">
              <input
                type="number"
                min={5}
                required
                value={mins}
                onChange={(e) => setMins(e.target.value)}
              />
            </Field>
            <Field name="Min. length (s)">
              <input
                type="number"
                min={1}
                required
                value={minDur}
                onChange={(e) => setMinDur(e.target.value)}
              />
            </Field>
            <Field name="Max. length (s)">
              <input
                type="number"
                min={2}
                required
                value={maxDur}
                onChange={(e) => setMaxDur(e.target.value)}
              />
            </Field>
          </div>
          <label className="check">
            <input
              type="checkbox"
              checked={include}
              onChange={(e) => setInclude(e.target.checked)}
            />
            Include videos already in this feed on its first check.
          </label>
          <small>
            Autopilot checks enabled feeds while ClipEngine is running.
          </small>
        </div>
      )}
      <label className="check rights">
        <input
          type="checkbox"
          checked={rights}
          onChange={(e) => setRights(e.target.checked)}
        />
        I own this content or have permission to clip and publish it.
      </label>
      {err && (
        <p role="alert" className="error">
          {err}
        </p>
      )}
      <div className="form-footer">
        <button
          className="primary"
          disabled={busy || !rights || state.settings.stopped}
        >
          {busy
            ? "Saving…"
            : mode === "feed"
              ? "Save creator monitor"
              : "Add to processing queue"}
          <Check size={16} />
        </button>
      </div>
    </form>
  )
}
