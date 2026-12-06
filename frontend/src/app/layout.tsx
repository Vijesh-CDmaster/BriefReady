import type { Metadata } from "next";
import "@fontsource-variable/inter";
import "@fontsource-variable/fraunces";
import "@fontsource-variable/geist-mono";
import "./globals.css";

import { Providers } from "@/components/providers";

export const metadata: Metadata = {
  title: "BriefReady Studio",
  description: "Evidence-driven project scope intelligence system.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    // Browser extensions inject attributes before hydration; suppress the mismatch.
    <html lang="en" className="h-full antialiased" suppressHydrationWarning>
      <body
        className="min-h-full flex flex-col bg-background font-sans text-foreground"
        suppressHydrationWarning
      >
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
