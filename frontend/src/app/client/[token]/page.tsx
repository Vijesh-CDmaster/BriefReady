import type { Metadata } from "next";

import ClientPortal from "./client-portal";

export const metadata: Metadata = {
  title: "Client portal · BriefReady Studio",
  robots: { index: false, follow: false },
  referrer: "no-referrer",
};

export const instant = false;

export default async function ClientPortalPage({
  params,
}: {
  params: Promise<{ token: string }>;
}) {
  const { token } = await params;
  return <ClientPortal token={token} />;
}
