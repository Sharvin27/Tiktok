import type { Metadata } from "next";
import { Inter, JetBrains_Mono } from "next/font/google";
import Nav from "@/components/Nav";
import DemoBanner from "@/components/DemoBanner";
import Intro from "@/components/Intro";
import "./globals.css";

const sans = Inter({ subsets: ["latin"], variable: "--font-sans", display: "swap" });
const mono = JetBrains_Mono({ subsets: ["latin"], variable: "--font-mono", display: "swap" });

export const metadata: Metadata = {
  title: "ReelPulse · Real-time short-video analytics",
  description:
    "Live engagement analytics for short videos: Kafka, Spark Structured Streaming, ClickHouse and an in-stream ML model predicting early swipe-aways.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${sans.variable} ${mono.variable}`}>
      <body>
        <DemoBanner />
        <Nav />
        <main className="shell">{children}</main>
        <Intro />
      </body>
    </html>
  );
}
