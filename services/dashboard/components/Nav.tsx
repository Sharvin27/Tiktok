"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { DEMO } from "@/lib/api";

const links = [
  { href: "/", label: "Live" },
  { href: "/videos", label: "Videos" },
  { href: "/model", label: "Model" },
  { href: "/about", label: "How it works" },
];

export default function Nav() {
  const path = usePathname();
  return (
    <header className="topbar">
      <div className="topbar-inner">
        <Link href="/" className="brand">
          <span className="brand-mark">▶</span> ReelPulse
        </Link>
        <nav className="nav">
          {links.map((l) => (
            <Link key={l.href} href={l.href} className={path === l.href ? "active" : ""}>
              {l.label}
            </Link>
          ))}
        </nav>
        <span className="spacer" />
        {!DEMO && (
          <a className="nav-api muted" href="/docs" style={{ fontSize: 13 }}>
            API docs ↗
          </a>
        )}
      </div>
    </header>
  );
}
