import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

test("project owner shares a client link and receives a client message", async ({
  page,
  browser,
}) => {
  const projectName = `Portal project ${randomUUID().slice(0, 8)}`;
  const clientMessage =
    "Please include the existing loyalty program in the project scope and checkout flow.";

  await page.goto("/register", { waitUntil: "networkidle" });
  await page.getByLabel("Name").fill("Portal Owner");
  await page.getByLabel("Email").fill(`portal-${randomUUID()}@example.test`);
  await page.getByLabel("Password", { exact: true }).fill("StrongPass123!");
  await page.getByLabel("Re-enter password").fill("StrongPass123!");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/dashboard$/, { timeout: 15000 });

  await page.goto("/dashboard/projects/new", { waitUntil: "domcontentloaded" });
  await page.getByLabel("Project name").fill(projectName);
  await page.getByRole("button", { name: "Create project" }).click();
  await expect(page).toHaveURL(/\/dashboard\/projects\/(?!new$)[^/]+$/, { timeout: 15000 });
  const projectUrl = new URL(page.url());
  const projectId = projectUrl.pathname.split("/").at(-1);
  if (!projectId) throw new Error("Project id was not present in the project URL.");

  const briefId = await page.evaluate(async (id) => {
    const cookie = document.cookie
      .split("; ")
      .find((item) => item.startsWith("briefready_csrf="));
    const csrf = cookie
      ? decodeURIComponent(cookie.slice("briefready_csrf=".length))
      : "";
    if (!csrf) throw new Error("CSRF cookie is unavailable.");
    const post = async (path: string, body: unknown) => {
      const response = await fetch(`/api/v1${path}`, {
        method: "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": csrf,
        },
        body: JSON.stringify(body),
      });
      if (!response.ok) {
        throw new Error(`POST ${path} failed with status ${response.status}.`);
      }
      return (await response.json()) as Record<string, unknown>;
    };
    const source = await post(`/projects/${id}/sources`, {
      raw_text:
        "Create a responsive public website with a contact form for qualified inquiries.",
      label: "Initial client request",
    });
    const analysis = await post(`/projects/${id}/analysis`, {
      source_id: source.id,
      use_ai: false,
    });
    if (typeof analysis.id !== "string") {
      throw new Error("Analysis returned no id.");
    }
    const brief = await post(`/projects/${id}/briefs`, {});
    if (typeof brief.id !== "string") {
      throw new Error("Brief creation returned no id.");
    }
    return brief.id;
  }, projectId);

  await page.goto(`/dashboard/projects/${projectId}/client-access`, { waitUntil: "networkidle" });
  await expect(page.getByRole("heading", { name: "Client access" })).toBeVisible();
  await page
    .getByLabel("Recipient email (reference only)")
    .fill("client@example.test");
  await page.getByRole("button", { name: "Create link" }).click();
  const linkField = page.getByLabel("New invitation link");
  await expect(linkField).toBeVisible();
  const invitationUrl = await linkField.inputValue();

  const clientContext = await browser.newContext();
  try {
    const clientPage = await clientContext.newPage();
    await clientPage.goto(invitationUrl, { waitUntil: "networkidle" });
    await expect(clientPage.getByRole("heading", { name: projectName })).toBeVisible();
    await expect(
      clientPage.getByRole("heading", { name: "Review the project brief" }),
    ).toBeVisible();
    await clientPage.getByRole("button", { name: "Approve this version" }).click();
    await expect(clientPage.getByRole("status")).toContainText(
      "Your review was recorded for this brief version.",
    );

    const internalStatus = await page.evaluate(async (id) => {
      const response = await fetch(`/api/v1/briefs/${id}`, {
        credentials: "include",
      });
      if (!response.ok) throw new Error("Could not reload the internal brief.");
      const brief = (await response.json()) as { status: string };
      return brief.status;
    }, briefId);
    expect(internalStatus).toBe("draft");

    await clientPage.getByLabel("Message to the project team").fill(clientMessage);
    await clientPage.getByRole("button", { name: "Send message" }).click();
    await expect(clientPage.getByText("Message received.")).toBeVisible();

    await page.goto(`/dashboard/projects/${projectId}`, { waitUntil: "networkidle" });
    await expect(page.getByText(clientMessage)).toBeVisible();
  } finally {
    await clientContext.close();
  }
});