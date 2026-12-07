"use client";

import { animate, useReducedMotion } from "motion/react";
import { useEffect, useRef, useState } from "react";

/** Counts from the previous value to the new one whenever `value` changes. */
export default function AnimatedNumber({ value, format }: { value: number | null | undefined; format: (v: number) => string }) {
  const [shown, setShown] = useState<number | null>(null);
  const current = useRef<number | null>(null);
  const reduce = useReducedMotion();

  useEffect(() => {
    if (value == null || Number.isNaN(value)) {
      current.current = null;
      setShown(null);
      return;
    }
    if (reduce) {
      current.current = value;
      setShown(value);
      return;
    }
    const c = animate(current.current ?? 0, value, {
      duration: 0.9,
      ease: [0.2, 0.7, 0.2, 1],
      onUpdate: (v) => {
        current.current = v;
        setShown(v);
      },
    });
    return () => c.stop();
  }, [value, reduce]);

  return <>{shown == null ? "–" : format(shown)}</>;
}
