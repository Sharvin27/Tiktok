import type { Metadata } from "next";
import Nav from "@/components/Nav";
import "./globals.css";

export const metadata: Metadata = {
  title: "ReelPulse · Real-time short-video analytics",
  description:
    "Live engagement analytics for short videos: Kafka, Spark Structured Streaming, ClickHouse and an in-stream ML model predicting early swipe-aways.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Nav />
        <main className="shell">{children}</main>
      </body>
    </html>
  );
}
