/* Без Mantine: знак нужен и лёгкому бандлу обложки и Docs (src/site). */
// Цвета знака берутся из темы (--af-logo-*, styles.css).
const bg = { fill: "var(--af-logo-bg)" };
const ink = { stroke: "var(--af-logo-ink)" };
const accent = { fill: "var(--af-logo-accent)" };

/** Знак AutoFlow: буква A, собранная из блоков схемы. */
export function LogoMark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 640 640" aria-hidden="true">
      <rect width="640" height="640" rx="140" style={bg} />
      <g fill="none" style={ink} strokeWidth={40} strokeLinecap="round" strokeLinejoin="round">
        <path d="M320 190 L210 440" />
        <path d="M320 190 L430 440" />
        <path d="M262 340 H378" />
      </g>
      <rect x={265} y={135} width={110} height={110} rx={28} style={accent} />
      <circle cx={320} cy={190} r={20} style={bg} />
      <circle cx={205} cy={450} r={48} style={accent} />
      <circle cx={435} cy={450} r={48} style={accent} />
      <path
        d="M419 428 L449 450 L419 472"
        fill="none"
        style={{ stroke: "var(--af-logo-bg)" }}
        strokeWidth={16}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
