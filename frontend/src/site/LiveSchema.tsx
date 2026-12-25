import { m } from "framer-motion";
import { useContext, useEffect, useState } from "react";
import { PrerenderContext, useStill } from "./motion";

/**
 * Живая схема главного экрана (раскадровка Figma): за 2,4 с блоки всплывают, связи рисуются,
 * затем по связям бегут точки-данные, подписи меняются, курсоры коллег ходят.
 * Координаты — из макета (поле 648×520), блоки стоят в процентах, связи — в SVG того же поля.
 */
const W = 648;
const H = 520;

type NodeSpec = {
  id: string;
  x: number;
  y: number;
  w: number;
  icon: string;
  title: string;
  short: string;
  at: number;
};
const NODES: NodeSpec[] = [
  { id: "msg", x: 96, y: 64, w: 212, icon: "✈", title: "Сообщение в чат", short: "Сообщение", at: 0.4 },
  {
    id: "ai",
    x: 216,
    y: 214,
    w: 242,
    icon: "✦",
    title: "ИИ: выбрать вариант",
    short: "ИИ: вариант",
    at: 1.2,
  },
  { id: "row", x: 64, y: 362, w: 233, icon: "▦", title: "Добавить строку", short: "Таблица", at: 2.0 },
  { id: "reply", x: 372, y: 362, w: 206, icon: "↩", title: "Ответить в чат", short: "Ответ", at: 2.2 },
];
const EDGES = [
  { d: "M202 126 C202 170 337 170 337 214", at: 0.8 },
  { d: "M300 277 C300 320 180 320 180 362", at: 1.8 },
  { d: "M374 277 C374 320 475 320 475 362", at: 1.8 },
];
// Что пришло боту и что выбрал ИИ: подписи меняются по кругу.
const STORY = [
  { text: "«Хочу заказать торт на субботу»", variant: "Заказ", sheet: "строка 41 · Заказ" },
  { text: "«Где мой заказ №1287?»", variant: "Вопрос", sheet: "строка 42 · Вопрос" },
  { text: "«Курьер опоздал на час»", variant: "Жалоба", sheet: "строка 43 · Жалоба" },
];

export function LiveSchema() {
  const prerender = useContext(PrerenderContext);
  const still = useStill();
  const [step, setStep] = useState(0);
  useEffect(() => {
    if (still) return;
    const t = window.setInterval(() => setStep((s) => (s + 1) % STORY.length), 2400);
    return () => window.clearInterval(t);
  }, [still]);
  const story = STORY[step];
  // В пререндере — только сетка (кадр 0,0 с): схема соберётся уже в браузере.
  if (prerender) return <div className="lp-schema" aria-hidden="true" />;

  const subtitle: Record<string, string> = {
    msg: still ? "Telegram · @sales_bot" : story.text,
    ai: still ? "Жалоба · Вопрос · Заказ" : `→ ${story.variant}`,
    row: still ? "Google Таблица «Заявки»" : story.sheet,
    reply: "«Спасибо, приняли!»",
  };

  return (
    <div
      className="lp-schema"
      role="img"
      aria-label="Схема: сообщение в чат → ИИ выбирает вариант → строка в таблицу и ответ в чат"
    >
      <svg
        className="lp-schema-edges"
        viewBox={`0 0 ${W} ${H}`}
        preserveAspectRatio="none"
        aria-hidden="true"
      >
        {EDGES.map((e, i) =>
          still ? (
            <path key={i} d={e.d} className="lp-edge" />
          ) : (
            <m.path
              key={i}
              d={e.d}
              className="lp-edge"
              initial={{ pathLength: 0 }}
              animate={{ pathLength: 1 }}
              transition={{ delay: e.at, duration: 0.6, ease: "easeInOut" }}
            />
          ),
        )}
        {!still &&
          EDGES.map((e, i) => (
            <circle key={`dot-${i}`} r="5" className="lp-dot">
              <animateMotion dur="1.6s" begin={`${2.6 + i * 0.5}s`} repeatCount="indefinite" path={e.d} />
            </circle>
          ))}
      </svg>
      {NODES.map((n) => (
        <m.div
          key={n.id}
          className={`lp-node${n.id === "ai" ? " lp-node--ai" : ""}`}
          style={{ left: `${(n.x / W) * 100}%`, top: `${(n.y / H) * 100}%`, width: `${(n.w / W) * 100}%` }}
          initial={still ? false : { opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: n.at, duration: 0.4, ease: [0.16, 1, 0.3, 1] }}
        >
          <span className="lp-node-icon">{n.icon}</span>
          <span className="lp-node-text">
            <strong className="lp-node-full">{n.title}</strong>
            <strong className="lp-node-short">{n.short}</strong>
            <small key={subtitle[n.id]}>{subtitle[n.id]}</small>
          </span>
        </m.div>
      ))}
      {!still && (
        <>
          <Cursor
            name="Анна"
            color="orange"
            path={{ left: ["74%", "70%", "76%", "74%"], top: ["34%", "40%", "30%", "34%"] }}
            at={2.4}
          />
          <Cursor
            name="Борис"
            color="blue"
            path={{ left: ["40%", "46%", "36%", "40%"], top: ["86%", "80%", "84%", "86%"] }}
            at={2.6}
          />
        </>
      )}
    </div>
  );
}

/** Курсор коллеги с именем: ходит по кругу (совместная правка). */
export function Cursor({
  name,
  color,
  path,
  at = 0,
}: {
  name: string;
  color: "orange" | "blue";
  path: { left: string[]; top: string[] };
  at?: number;
}) {
  return (
    <m.div
      className={`lp-cursor lp-cursor--${color}`}
      initial={{ opacity: 0, left: path.left[0], top: path.top[0] }}
      animate={{ opacity: 1, left: path.left, top: path.top }}
      transition={{
        opacity: { delay: at, duration: 0.3 },
        left: { delay: at, duration: 8, repeat: Infinity, ease: "easeInOut" },
        top: { delay: at, duration: 8, repeat: Infinity, ease: "easeInOut" },
      }}
      aria-hidden="true"
    >
      <CursorArrow name={name} />
    </m.div>
  );
}

function CursorArrow({ name }: { name: string }) {
  return (
    <>
      <svg width="18" height="18" viewBox="0 0 18 18">
        <path d="M2 2l13 6-6 1.5L7 16z" />
      </svg>
      <span>{name}</span>
    </>
  );
}

/** Курсор, который переходит в заданную точку (совместная правка: подводят мышь к блоку). */
export function PointCursor({
  name,
  color,
  left,
  top,
}: {
  name: string;
  color: "orange" | "blue";
  left: string;
  top: string;
}) {
  return (
    <m.div
      className={`lp-cursor lp-cursor--${color}`}
      initial={{ opacity: 0, left, top }}
      animate={{ opacity: 1, left, top }}
      transition={{ duration: 0.9, ease: "easeInOut" }}
      aria-hidden="true"
    >
      <CursorArrow name={name} />
    </m.div>
  );
}
