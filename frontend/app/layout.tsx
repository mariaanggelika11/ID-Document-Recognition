import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Clearline · Driver License OCR",
  description:
    "A private workspace for extracting and reviewing US driver license front-side information.",
};
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
