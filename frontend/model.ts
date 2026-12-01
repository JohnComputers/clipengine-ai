export type Settings = Record<string, any>
export type Job = {
  id: string
  source_id: string
  title: string
  creator: string
  kind: string
  stage: number
  status: string
  progress: number
  operation: string
  attempts: number
  created: string
  started: string | null
  updated: string
  finished: string | null
  error: string | null
}
export type Clip = {
  id: string
  job_id: string
  source_id: string
  title: string
  source_title: string
  creator: string
  start: number
  end: number
  score: number
  category: string
  caption: string
  layout: string
  meta: Record<string, any>
  qa: Record<string, any>
  created: string
  media: string
  thumbnail: string
}
export type Post = {
  id: string
  clip_id: string
  platform: string
  account_id: string
  state: string
  due: string | null
  detail: string
  title: string
  account: string
  options: Record<string, any>
}
export type Account = {
  id: string
  name: string
  platform: string
  scopes: string
  upload_calls_today: number
  config: Record<string, any>
}
export type State = {
  settings: Settings
  stats: Record<string, number | null>
  hardware: {
    gpu: { name: string; percent: number; used: number; total: number } | null
    cpu: number
    ram_used: number
    ram_total: number
    disk_free: number
    disk_total: number
  }
  jobs: Job[]
  clips: Clip[]
  posts: Post[]
  accounts: Account[]
  monitors: Record<string, any>[]
  sources: Record<string, any>[]
  metrics: Record<string, any>[]
  events: { seq: number; kind: string; message: string; created: string }[]
  stages: string[]
  categories: string[]
  layouts: string[]
  server_time: string
}
export type Route =
  | "overview"
  | "sources"
  | "queue"
  | "library"
  | "calendar"
  | "analytics"
  | "settings"
export async function api<T = any>(
  path: string,
  method = "GET",
  body?: unknown,
): Promise<T> {
  const file = body instanceof FormData
  const r = await fetch("/api/" + path, {
    method,
    headers: {
      "X-ClipEngine": "studio",
      ...(file || body === undefined
        ? {}
        : { "Content-Type": "application/json" }),
    },
    body: file ? body : body === undefined ? undefined : JSON.stringify(body),
    cache: "no-store",
  })
  const result = await r.json().catch(() => ({}))
  if (!r.ok)
    throw Error(
      typeof result.detail === "string"
        ? result.detail
        : Array.isArray(result.detail)
          ? result.detail.map((v: any) => v.msg).join(", ")
          : "The local service could not complete this action.",
    )
  return result
}
export const duration = (s: number) => {
  const n = Math.max(0, Math.round(s))
  return Math.floor(n / 60) + ":" + String(n % 60).padStart(2, "0")
}
export const num = (n: number | null | undefined) =>
  n == null
    ? "—"
    : new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 }).format(n)
export const date = (
  s: string,
  opts: Intl.DateTimeFormatOptions = { month: "short", day: "numeric" },
) => new Date(s).toLocaleString(undefined, opts)
export const gb = (n: number) => num(n / 1024 ** 3) + " GB"
export const errorText = (e: unknown) =>
  e instanceof Error ? e.message : String(e)
export const label = (s: string) =>
  ({
    ready: "Ready",
    scheduled: "Scheduled",
    platform_scheduled: "Scheduled on YouTube",
    published: "Published",
    uploaded: "Uploaded",
    draft: "In TikTok inbox",
    failed: "Failed",
    needs_action: "Needs action",
    awaiting_original: "Needs original",
    running: "Processing",
    pending: "Pending",
    retry: "Retrying",
    uploading: "Uploading",
    verifying: "Verifying",
  })[s] || s
export type Notice = (text: string, error?: boolean) => void
export type Mutate = (
  path: string,
  method?: string,
  body?: unknown,
  message?: string,
) => Promise<any>
