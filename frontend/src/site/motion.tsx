import { m, useReducedMotion } from "framer-motion";
import { createContext, useContext, type ReactNode } from "react";

/** Рендер для пререндера (статичный HTML): без анимаций, контент сразу виден. */
export const PrerenderContext = createContext(false);

/** Без движения: пререндер, prefers-reduced-motion или ?still. */
export function useStill(): boolean {
  const prerender = useContext(PrerenderContext);
  const reduce = useReducedMotion();
  // ?still — последний кадр без движения: скриншоты, картинка для превью ссылки.
  const forced = typeof window !== "undefined" && new URLSearchParams(window.location.search).has("still");
  return prerender || !!reduce || forced;
}

const EASE = [0.16, 1, 0.3, 1] as const;

/** Появление при прокрутке: сдвиг 24 px + прозрачность, 500 мс (раскадровка Figma). */
export function Reveal({
  children,
  delay = 0,
  className,
}: {
  children: ReactNode;
  delay?: number;
  className?: string;
}) {
  const still = useStill();
  if (still) return <div className={className}>{children}</div>;
  return (
    <m.div
      className={className}
      initial={{ opacity: 0, y: 24 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: "-60px" }}
      transition={{ duration: 0.5, ease: EASE, delay }}
    >
      {children}
    </m.div>
  );
}
