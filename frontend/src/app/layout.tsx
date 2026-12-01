import "./globals.css";
import React from "react";

export const metadata = {
  title: "Document Intelligence System",
  description: "AI-Powered Invoice Processing, Validation & Cross-Verification",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="bg-slate-50 text-slate-900 min-h-screen">{children}</body>
    </html>
  );
}
