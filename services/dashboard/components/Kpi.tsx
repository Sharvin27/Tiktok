import AnimatedNumber from "./AnimatedNumber";
import Sparkline from "./Sparkline";

type Props = {
  label: string;
  value?: string;
  n?: number | null;
  fmt?: (v: number) => string;
  hint?: string;
  tone?: string;
  spark?: number[];
  sparkColor?: string;
};

export default function Kpi({ label, value, n, fmt, hint, tone, spark, sparkColor = "#257de0" }: Props) {
  return (
    <div className="card kpi">
      <div className="label">{label}</div>
      <div className={`value ${tone ?? ""}`}>{fmt ? <AnimatedNumber value={n} format={fmt} /> : value}</div>
      {hint && <div className="hint">{hint}</div>}
      {spark && fmt && <Sparkline data={spark} color={sparkColor} format={fmt} />}
    </div>
  );
}
