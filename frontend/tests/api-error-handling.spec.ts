import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

const PASSWORD = "StrongPass123!";
const UNREACHABLE =
  "The API server did not respond. Start the backend on 127.0.0.1:8000 and try again.";

test("API errors show useful messages without crashing", async ({ page }) => {
  test.setTimeout(120000);

  await page.goto("/register", { waitUntil: "domcontentloaded" });
  const email = `api-errors-${randomUUID()}@example.test`;
  await page.evaluate(async ({ email, password }) => {
    const cookie = document.cookie
      .split("; ")
      .find((item) => item.startsWith("briefready_csrf="));
    const csrf = cookie
      ? decodeURIComponent(cookie.slice("briefready_csrf=".length))
      : "";
    const response = await fetch("/api/v1/auth/register", {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
      body: JSON.stringify({ email, password, display_name: "API Error User" }),
    });
    if (!response.ok) throw new Error(`register failed ${response.status}`);
  }, { email, password: PASSWORD });
  await page.goto("/dashboard", { waitUntil: "domcontentloaded" });
  await expect(page.getByRole("heading", { name: "Workspace Projects" })).toBeVisible({ timeout: 20000 });
  await expect(page.locator('main [role="alert"]')).toHaveCount(0);

  const projectsPattern = "**/api/v1/workspaces/*/projects";

  // 5xx with no JSON body.
  await page.route(projectsPattern, (route) =>
    route.fulfill({ status: 500, body: "" }),
  );
  await page.reload({ waitUntil: "domcontentloaded" });
  await expect(page.locator('main [role="alert"]')).toContainText(UNREACHABLE, { timeout: 15000 });

  // 5xx with JSON detail keeps the server detail.
  await page.unroute(projectsPattern);
  await page.route(projectsPattern, (route) =>
    route.fulfill({
      status: 500,
      contentType: "application/json",
      body: JSON.stringify({ detail: "Database is offline." }),
    }),
  );
  await page.reload({ waitUntil: "domcontentloaded" });
  await expect(page.locator('main [role="alert"]')).toContainText("Database is offline.");

  // Normal success works after the error states.
  await page.unroute(projectsPattern);
  await page.reload({ waitUntil: "domcontentloaded" });
  await expect(page.getByRole("heading", { name: "Workspace Projects" })).toBeVisible();
  await expect(page.locator('main [role="alert"]')).toHaveCount(0);

  const projectId = await page.evaluate(async () => {
    const csrfCookie = document.cookie.split("; ").find((c) => c.startsWith("briefready_csrf="));
    const csrfToken = csrfCookie ? decodeURIComponent(csrfCookie.slice("briefready_csrf=".length)) : "";
    const me = await (await fetch("/api/v1/auth/me", { credentials: "include" })).json() as { workspace: { id: string } };
    const response = await fetch(`/api/v1/workspaces/${me.workspace.id}/projects`, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
      body: JSON.stringify({ name: "API Error Project", project_type: "website" }),
    });
    if (!response.ok) throw new Error(`create failed ${response.status}`);
    return ((await response.json()) as { id: string }).id;
  });

  // Upload 5xx with no JSON body.
  await page.goto(`/dashboard/projects/${projectId}/documents`, {
    waitUntil: "domcontentloaded",
  });
  await page.route("**/api/v1/projects/*/sources/upload", (route) =>
    route.fulfill({ status: 500, body: "" }),
  );
  await page.locator('input[type="file"]').setInputFiles({
    name: "notes.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("This is a test document with enough text."),
  });
  await expect(page.getByText(UNREACHABLE)).toBeVisible({ timeout: 15000 });

  // Upload success still works.
  await page.unroute("**/api/v1/projects/*/sources/upload");
  await page.locator('input[type="file"]').setInputFiles({
    name: "notes.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("This is a test document with enough text."),
  });
  await expect(page.getByText("Uploaded", { exact: true })).toBeVisible({ timeout: 15000 });
  await expect(page.getByText(/Type: text\/plain/)).toBeVisible({ timeout: 15000 });
});