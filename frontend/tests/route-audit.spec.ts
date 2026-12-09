import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

const PASSWORD = "StrongPass123!";
const ROUTES = [
  "",
  "/documents",
  "/analyse",
  "/analysis",
  "/audit",
  "/scope",
  "/scope-diff",
  "/brief",
  "/clarifications",
  "/client-access",
  "/changes",
  "/dependencies",
  "/risks",
  "/monitoring",
  "/reports",
  "/readiness-history",
  "/advanced",
];

test("route audit: valid project routes, invalid ids, unknown urls, protected routes", async ({ page }) => {
  test.setTimeout(180000);
  await page.goto("/register", { waitUntil: "networkidle" });
  await page.getByLabel("Name").fill("Route Audit User");
  await page.getByLabel("Email").fill(`routes-${randomUUID()}@example.test`);
  await page.locator('input[autocomplete="new-password"]').first().fill(PASSWORD);
  await page.locator('input[autocomplete="new-password"]').nth(1).fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/dashboard$/, { timeout: 20000 });

  const projectId = await page.evaluate(async () => {
    const csrfCookie = document.cookie.split("; ").find((c) => c.startsWith("briefready_csrf="));
    const csrfToken = csrfCookie ? decodeURIComponent(csrfCookie.slice("briefready_csrf=".length)) : "";
    const me = await (await fetch("/api/v1/auth/me", { credentials: "include" })).json() as { workspace: { id: string } };
    const response = await fetch(`/api/v1/workspaces/${me.workspace.id}/projects`, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
      body: JSON.stringify({ name: "Route Audit Project", project_type: "website" }),
    });
    if (!response.ok) throw new Error(`project create failed ${response.status}`);
    return ((await response.json()) as { id: string }).id;
  });

  for (const route of ROUTES) {
    await page.goto(`/dashboard/projects/${projectId}${route}`, { waitUntil: "domcontentloaded" });
    await page.waitForTimeout(500);
    const body = await page.locator("body").innerText();
    expect(body, `route ${route || "/"}`).not.toMatch(/This page could not be found|404 Not Found|Internal Server Error/i);
    expect(page.url(), `route ${route || "/"}`).toContain(`/dashboard/projects/${projectId}`);
    expect(page.url(), `route ${route || "/"}`).not.toContain("/login");
  }

  await page.goto("/dashboard/projects/00000000-0000-0000-0000-000000000000", { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(1200);
  await expect(page.locator("body")).toContainText(/not found|Project not found|could not be found/i);

  await page.goto("/this-route-does-not-exist", { waitUntil: "domcontentloaded" });
  await expect(page.locator("body")).toContainText(/404|could not be found|not found/i);

  await page.context().clearCookies();
  await page.goto(`/dashboard/projects/${projectId}/brief`, { waitUntil: "domcontentloaded" });
  await expect(page).toHaveURL(/\/login/, { timeout: 15000 });
});