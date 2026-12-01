import { useEffect, useRef, useState, type ReactNode } from "react"
import {
  AudioLines,
  Check,
  ChevronDown,
  Clapperboard,
  Copy,
  Download,
  Film,
  FolderOpen,
  Play,
  SlidersHorizontal,
  X,
} from "lucide-react"
import { type Clip, type Notice, label, duration } from "./model"

export function Brand() {
  return (
    <div className="brand">
      <span className="brand-mark">
        <i />
        <i />
        <i />
      </span>
      <b>ClipEngine</b>
      <small>AI</small>
    </div>
  )
}
export function Modal({
  title,
  children,
  close,
  wide = false,
}: {
  title: string
  children: ReactNode
  close: () => void
  wide?: boolean
}) {
  const ref = useRef<HTMLDivElement>(null),
    closeRef = useRef(close)
  closeRef.current = close
  useEffect(() => {
    const prior = document.activeElement as HTMLElement
    document.body.style.overflow = "hidden"
    const el = ref.current
    el?.focus()
    function keys(e: KeyboardEvent) {
      if (e.key === "Escape") closeRef.current()
      if (e.key === "Tab" && el) {
        const items = Array.from(
          el.querySelectorAll<HTMLElement>(
            "button:not(:disabled),a[href],input:not(:disabled),select:not(:disabled),textarea:not(:disabled),[tabindex='0']",
          ),
        ).filter((item) => item.offsetParent !== null)
        if (!items.length) return
        if (
          e.shiftKey &&
          (document.activeElement === items[0] || document.activeElement === el)
        ) {
          e.preventDefault()
          items.at(-1)?.focus()
        } else if (!e.shiftKey && document.activeElement === items.at(-1)) {
          e.preventDefault()
          items[0].focus()
        }
      }
    }
    document.addEventListener("keydown", keys)
    return () => {
      document.removeEventListener("keydown", keys)
      document.body.style.overflow = ""
      prior?.focus()
    }
  }, [])
  return (
    <div
      className="veil"
      onMouseDown={(e) => {
        if (e.currentTarget === e.target) close()
      }}
    >
      <div
        className={"modal " + (wide ? "wide" : "")}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        ref={ref}
        tabIndex={-1}
      >
        <div className="modal-head">
          <h2>{title}</h2>
          <button
            className="icon-btn"
            onClick={close}
            aria-label="Close dialog"
          >
            <X size={19} />
          </button>
        </div>
        {children}
      </div>
    </div>
  )
}
export function StatePill({ value }: { value: string }) {
  return (
    <span className={"pill " + value}>
      <i />
      {label(value)}
    </span>
  )
}
export function Empty({
  title,
  detail,
  children,
  icon = "clips",
}: {
  title: string
  detail: string
  children?: ReactNode
  icon?: string
}) {
  const Icon =
    icon === "queue"
      ? AudioLines
      : icon === "folder"
        ? FolderOpen
        : Clapperboard
  return (
    <div className="empty">
      <div className="empty-icon">
        <Icon size={25} />
      </div>
      <h3>{title}</h3>
      <p>{detail}</p>
      {children}
    </div>
  )
}
export function Toggle({
  value,
  onChange,
  label: aria,
  disabled = false,
}: {
  value: boolean
  onChange: () => void
  label: string
  disabled?: boolean
}) {
  return (
    <button
      role="switch"
      aria-checked={value}
      aria-label={aria}
      disabled={disabled}
      type="button"
      className={"toggle " + (value ? "on" : "")}
      onClick={onChange}
    >
      <span />
    </button>
  )
}
export function Field({
  name,
  hint,
  children,
}: {
  name: string
  hint?: string
  children: ReactNode
}) {
  return (
    <label className="field">
      <span>{name}</span>
      {children}
      {hint && <small>{hint}</small>}
    </label>
  )
}
export function Select({
  value,
  onChange,
  options,
  disabled = false,
}: {
  value: string
  onChange: (s: string) => void
  options: (string | [string, string])[]
  disabled?: boolean
}) {
  return (
    <span className="select-wrap">
      <select
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(e.target.value)}
      >
        {options.map((v) => {
          const [k, l] = Array.isArray(v) ? v : [v, v]
          return (
            <option key={k} value={k}>
              {l}
            </option>
          )
        })}
      </select>
      <ChevronDown size={14} />
    </span>
  )
}
export function ClipCard({
  clip,
  open,
  full = false,
  status = "ready",
}: {
  clip: Clip
  open: () => void
  full?: boolean
  status?: string
}) {
  return (
    <button className={"clip-card " + (full ? "full" : "")} onClick={open}>
      <div className="clip-img">
        <img src={clip.thumbnail} alt="" loading="lazy" />
        <span className="play-hover">
          <Play fill="currentColor" size={17} />
        </span>
        <span className="time-code">
          {duration(clip.qa.duration || clip.end - clip.start)}
        </span>
        {full && (
          <span className="clip-state">
            <StatePill value={status} />
          </span>
        )}
      </div>
      <div className="clip-text">
        <h3>{clip.title}</h3>
        <small>{clip.creator || clip.source_title}</small>
        <div className="clip-bottom">
          <span className="score">
            <AudioLines size={12} />
            {Math.round(clip.score)} <em>score</em>
          </span>
          {full && <span className="secondary">{clip.caption} captions</span>}
        </div>
      </div>
    </button>
  )
}
export function Spectrum() {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const canvas = ref.current
    if (!canvas) return
    const draw = () => {
      const w = canvas.clientWidth,
        h = canvas.clientHeight,
        dpr = Math.min(devicePixelRatio || 1, 2)
      if (!w || !h) return
      canvas.width = w * dpr
      canvas.height = h * dpr
      const ctx = canvas.getContext("2d")
      if (!ctx) return
      ctx.scale(dpr, dpr)
      const project = (u: number, v: number) => {
        const x = (u * 1.17 - 0.09) * w + (v - 0.5) * w * 0.2
        const env = Math.exp(-((u - 0.6) ** 2) / 0.08)
        const flap = 0.25 + 0.75 * Math.sin(u * 9.1 + v * 2.25 - 0.57) ** 2
        const amp = env * flap * (0.57 + 0.43 * Math.cos(v * 4.7 - u * 3.4))
        const y =
          h *
          (0.65 + v * 0.3 - amp * 0.65 + Math.sin(u * 10 + v * 5) * env * 0.09)
        return [x, y]
      }
      for (let i = 0; i <= 32; i++) {
        const v = i / 32
        ctx.beginPath()
        for (let j = 0; j <= 155; j++) {
          const [x, y] = project(j / 155, v)
          j ? ctx.lineTo(x, y) : ctx.moveTo(x, y)
        }
        ctx.strokeStyle =
          "rgba(177,255,104," + (0.14 + 0.6 * Math.sin(v * Math.PI)) + ")"
        ctx.lineWidth = 0.75
        ctx.stroke()
      }
      for (let j = 0; j <= 85; j++) {
        const u = j / 85
        ctx.beginPath()
        for (let k = 0; k <= 32; k++) {
          const [x, y] = project(u, k / 32)
          k ? ctx.lineTo(x, y) : ctx.moveTo(x, y)
        }
        ctx.strokeStyle =
          "rgba(169,242,100," + (0.11 + 0.3 * Math.sin(u * Math.PI)) + ")"
        ctx.lineWidth = 0.65
        ctx.stroke()
      }
    }
    const ro = new ResizeObserver(draw)
    ro.observe(canvas)
    draw()
    return () => ro.disconnect()
  }, [])
  return (
    <div className="spectrum" aria-hidden="true">
      <canvas ref={ref} />
    </div>
  )
}
export function FileChoice({
  file,
  setFile,
}: {
  file: File | null
  setFile: (f: File | null) => void
}) {
  const [over, setOver] = useState(false)
  return (
    <label
      className={"drop " + (over ? "over" : "")}
      onDragOver={(e) => {
        e.preventDefault()
        setOver(true)
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault()
        setOver(false)
        setFile(e.dataTransfer.files[0] || null)
      }}
    >
      <FolderOpen size={25} />
      <strong>{file?.name || "Choose a video or drop it here"}</strong>
      <small>
        {file
          ? Math.round(file.size / 1024 ** 2) + " MB"
          : "MP4, MKV, MOV or WebM"}
      </small>
      <input
        type="file"
        accept=".mp4,.mkv,.mov,.webm"
        onChange={(e) => setFile(e.target.files?.[0] || null)}
      />
    </label>
  )
}
