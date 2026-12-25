/**
 * Подключение к комнате групповой автоматизации (WebSocket /api/v1/collab/{id}).
 *
 * Сообщения — JSON. Клиент → сервер: aware (курсор, выделение, какой блок правлю), sync (вектор
 * состояния Yjs), update (свои правки Yjs, base64), ping. Сервер → клиент: hello, peer, leave,
 * sync, update, role, published, error, kick, pong. Связь пропала — переподключаемся сами,
 * правки Yjs копятся в документе и уходят после повторной синхронизации.
 */

export type Cursor = { x: number; y: number };

export type Peer = {
  sid: string;
  user_id: string;
  name: string;
  color: string;
  role: "owner" | "editor" | "viewer";
  cursor: Cursor | null;
  selection: string[];
  editing: string | null;
};

export type CollabStatus = "connecting" | "online" | "offline" | "closed";

type ServerMessage =
  | { t: "hello"; me: Peer; peers: Peer[] }
  | { t: "peer"; peer: Peer }
  | { t: "leave"; sid: string }
  | { t: "sync"; u: string; sv: string }
  | { t: "update"; u: string; by: string }
  | { t: "role"; role: Peer["role"] }
  | { t: "published"; by: string; version: number }
  | { t: "error"; reason: string }
  | { t: "kick"; reason: string }
  | { t: "pong" };

export type CollabEvents = {
  onState: () => void;
  onSync?: (update: Uint8Array, serverSv: string) => void;
  onUpdate?: (update: Uint8Array, by: Peer | undefined) => void;
  /** Подключились (и после разрыва) — время отправить свой вектор состояния. */
  onOnline?: () => void;
  onPublished?: (by: string, version: number) => void;
  onKick?: (reason: string) => void;
  onReadonly?: () => void;
};

export const toB64 = (bytes: Uint8Array) => {
  let s = "";
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(s);
};
export const fromB64 = (b64: string) => Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));

const AWARE_EVERY_MS = 60;
const PING_EVERY_MS = 25_000;

export class CollabClient {
  status: CollabStatus = "connecting";
  me: Peer | null = null;
  peers = new Map<string, Peer>();
  private ws: WebSocket | null = null;
  private retry = 0;
  private stopped = false;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private ping: ReturnType<typeof setInterval> | null = null;
  private aware: Partial<Pick<Peer, "cursor" | "selection" | "editing">> = {};
  private awareSent = 0;
  private awareTimer: ReturnType<typeof setTimeout> | null = null;

  constructor(
    private automationId: string,
    private events: CollabEvents,
  ) {
    this.connect();
    document.addEventListener("visibilitychange", this.wake);
    window.addEventListener("pageshow", this.wake);
  }

  /** iOS усыпляет WebSocket свёрнутой вкладки: вернулись — переподключаемся сразу, без ожидания. */
  private wake = () => {
    if (this.stopped || document.visibilityState !== "visible") return;
    if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) return;
    if (this.timer) clearTimeout(this.timer);
    this.retry = Math.max(this.retry, 1);
    this.connect();
  };

  private connect() {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${window.location.host}/api/v1/collab/${this.automationId}`);
    this.ws = ws;
    this.setStatus(this.retry ? "offline" : "connecting");
    ws.onmessage = (e) => this.receive(JSON.parse(String(e.data)) as ServerMessage);
    ws.onclose = (e) => {
      if (ws !== this.ws) return; // старый сокет закрылся после переподключения — его не перезапускаем
      if (this.ping) clearInterval(this.ping);
      this.peers.clear();
      if (this.stopped) return;
      // 4401/4403/4404 — нет доступа: не стучимся снова.
      if (e.code >= 4400 && e.code < 4500) {
        this.setStatus("closed");
        this.events.onKick?.(e.reason || "no_access");
        return;
      }
      this.setStatus("offline");
      this.retry += 1;
      this.timer = setTimeout(() => this.connect(), Math.min(15_000, 500 * 2 ** this.retry));
    };
  }

  private receive(m: ServerMessage) {
    switch (m.t) {
      case "hello":
        this.retry = 0;
        this.me = m.me;
        this.peers = new Map(m.peers.filter((p) => p.sid !== m.me.sid).map((p) => [p.sid, p]));
        this.setStatus("online");
        if (this.ping) clearInterval(this.ping);
        this.ping = setInterval(() => this.send({ t: "ping" }), PING_EVERY_MS);
        this.flushAware(true);
        this.events.onOnline?.();
        break;
      case "peer":
        if (m.peer.sid !== this.me?.sid) this.peers.set(m.peer.sid, m.peer);
        this.events.onState();
        break;
      case "leave":
        this.peers.delete(m.sid);
        this.events.onState();
        break;
      case "role":
        if (this.me) this.me = { ...this.me, role: m.role };
        this.events.onState();
        break;
      case "sync":
        this.events.onSync?.(fromB64(m.u), m.sv);
        break;
      case "update":
        this.events.onUpdate?.(fromB64(m.u), this.peers.get(m.by));
        break;
      case "published":
        this.events.onPublished?.(m.by, m.version);
        break;
      case "error":
        if (m.reason === "readonly") this.events.onReadonly?.();
        break;
      case "kick":
        this.stopped = true;
        this.setStatus("closed");
        this.events.onKick?.(m.reason);
        break;
    }
  }

  private setStatus(s: CollabStatus) {
    this.status = s;
    this.events.onState();
  }

  send(message: Record<string, unknown>) {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(message));
  }

  get online() {
    return this.status === "online";
  }

  /** Курсор / выделение / какой блок правлю — не чаще раза в 60 мс. */
  setAware(next: Partial<Pick<Peer, "cursor" | "selection" | "editing">>) {
    this.aware = { ...this.aware, ...next };
    this.flushAware(false);
  }

  private flushAware(now: boolean) {
    const wait = AWARE_EVERY_MS - (Date.now() - this.awareSent);
    if (!now && wait > 0) {
      if (!this.awareTimer) this.awareTimer = setTimeout(() => this.flushAware(true), wait);
      return;
    }
    if (this.awareTimer) clearTimeout(this.awareTimer);
    this.awareTimer = null;
    this.awareSent = Date.now();
    this.send({ t: "aware", ...this.aware });
  }

  close() {
    this.stopped = true;
    document.removeEventListener("visibilitychange", this.wake);
    window.removeEventListener("pageshow", this.wake);
    if (this.timer) clearTimeout(this.timer);
    if (this.ping) clearInterval(this.ping);
    if (this.awareTimer) clearTimeout(this.awareTimer);
    this.ws?.close();
  }
}
