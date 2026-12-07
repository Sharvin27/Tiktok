"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { DEMO } from "@/lib/demo";
import { openIntro } from "./Intro";

const links = [
  { href: "/", label: "Live" },
  { href: "/videos", label: "Videos" },
  { href: "/model", label: "Model" },
  { href: "/story", label: "▶ Walkthrough", cls: "nav-story" },
  { href: "/about", label: "Architecture" },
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
            <Link key={l.href} href={l.href} className={`${l.cls ?? ""} ${path === l.href ? "active" : ""}`}>
              {l.label}
            </Link>
          ))}
        </nav>
        <span className="spacer" />
        <button className="icon-btn" onClick={openIntro}>What is this?</button>
        {!DEMO && (
          <a className="icon-btn" href="/docs">
            API docs ↗
          </a>
        )}
      </div>
    </header>
  );
}
