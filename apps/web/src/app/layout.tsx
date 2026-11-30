import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: "Virtual Farm Lab",
  description:
    "Khám phá, điều khiển và quan sát nông trại ảo — Virtual Farm Lab UI demo.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="vi">
      <body>{children}</body>
    </html>
  );
}
