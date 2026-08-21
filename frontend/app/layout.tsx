import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "SimpleBank AI",
  description: "AI banking assistant — RAG, analytics, transfers, and web search in one chat.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
