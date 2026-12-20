import type { Metadata } from "next";
import "./globals.css";
import { Sidebar } from "@/components/Sidebar";

export const metadata: Metadata = {
  title: "ClipAgent — Local AI Video Clipper",
  description: "Turn long videos into viral 9:16 clips with smart reframing and animated word-by-word captions.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen bg-[#090b10] text-zinc-100 antialiased">
        <Sidebar />
        <main className="lg:pl-60 min-h-screen">{children}</main>
      </body>
    </html>
  );
}
