// Chart colors for the light theme. Series hues are validated with the dataviz palette checker
// (light surface): blue = views/events, orange = swipe-away / risk, aqua = retention / rollups.
export const C = {
  blue: "#257de0",
  orange: "#f47230",
  aqua: "#00b894",
  accent: "#4f46e5",
  grid: "#e9edf4",
  axis: "#7a8499",
  text: "#0f172a",
};

export const tip = {
  background: "rgba(255,255,255,0.97)",
  border: "1px solid #e3e8f1",
  borderRadius: 10,
  boxShadow: "0 10px 30px -14px rgba(15,23,42,0.25)",
  fontSize: 12.5,
};

export const axis = { stroke: C.axis, fontSize: 12, tickLine: false, axisLine: false } as const;
