import type { Metadata, Viewport } from "next";
import { Heebo } from "next/font/google";

import "./globals.css";

const heebo = Heebo({
  subsets: ["hebrew", "latin"],
  weight: ["400", "600"],
  variable: "--font-heebo",
});

export const metadata: Metadata = {
  title: "JobPilot",
  description: "עוזר לחיפוש עבודה",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="he" dir="rtl" className={heebo.variable}>
      <body className="font-sans">{children}</body>
    </html>
  );
}
