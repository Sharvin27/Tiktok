import { LOGOS, type LogoName } from "@/lib/logos";

/** A brand mark as inline SVG (HTML contexts). Light marks (ClickHouse yellow) sit on a dark tile. */
export function LogoMark({ name, size = 16, tile = false }: { name: LogoName; size?: number; tile?: boolean }) {
  const l = LOGOS[name];
  const dark = name === "clickhouse";
  const box = tile || dark;
  return (
    <span
      className="logo-mark"
      title={l.title}
      style={{
        width: size + (box ? 8 : 0),
        height: size + (box ? 8 : 0),
        background: box ? (dark ? "#161616" : "#fff") : "transparent",
        border: box && !dark ? "1px solid var(--line)" : undefined,
      }}
    >
      <svg viewBox="0 0 24 24" width={size} height={size} aria-hidden>
        <path d={l.path} fill={l.hex} />
      </svg>
    </span>
  );
}

/** Same mark inside an existing SVG, centred on (x, y). */
export function SvgLogo({ name, x, y, size = 32 }: { name: LogoName; x: number; y: number; size?: number }) {
  const l = LOGOS[name];
  const s = size / 24;
  if (name === "clickhouse") {
    return (
      <g>
        <rect x={x - size / 2 - 5} y={y - size / 2 - 5} width={size + 10} height={size + 10} rx={8} fill="#161616" />
        <path d={l.path} fill={l.hex} transform={`translate(${x - size / 2},${y - size / 2}) scale(${s})`} />
      </g>
    );
  }
  return <path d={l.path} fill={l.hex} transform={`translate(${x - size / 2},${y - size / 2}) scale(${s})`} />;
}

export function TechChip({ name, label }: { name: LogoName; label?: string }) {
  return (
    <span className="tech-chip">
      <LogoMark name={name} size={14} />
      {label ?? LOGOS[name].title}
    </span>
  );
}
