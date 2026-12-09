import { randomUUID } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";

const PASSWORD = "StrongPass123!";

test("final verification: brief edit, monitoring, exports, routes", async ({ page }, testInfo) => {
  test.setTimeout(120000);
  const email = `final-${randomUUID()}@example.test`;
  await page.goto("/register", { waitUntil: "networkidle" });
  await page.getByLabel("Name").fill("Final Verification User");
  await page.getByLabel("Email").fill(email);
  await page.locator('input[autocomplete="new-password"]').first().fill(PASSWORD);
  await page.locator('input[autocomplete="new-password"]').nth(1).fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/dashboard$/, { timeout: 15000 });

  const projectId = await page.evaluate(async () => {
    const csrfCookie = document.cookie.split("; ").find((c) => c.startsWith("briefready_csrf="));
    const csrfToken = csrfCookie ? decodeURIComponent(csrfCookie.slice("briefready_csrf=".length)) : "";
    const post = async (p: string, body: unknown) => {
      const r = await fetch(`/api/v1${p}`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
        body: JSON.stringify(body),
      });
      if (!r.ok) throw new Error(`${p} failed ${r.status}`);
      return r.json() as Promise<Record<string, unknown>>;
    };
    const ws = await (await fetch("/api/v1/auth/me", { credentials: "include" })).json() as { workspace: { id: string } };
    const project = await post(`/workspaces/${ws.workspace.id}/projects`, { name: "Final Verification Project", project_type: "website" });
    const source = await post(`/projects/${project.id}/sources`, { raw_text: "The portal supports secure login and reporting.", label: "Initial request" });
    const form = new FormData();
    form.append("file", new File(["Supporting notes for verification."], "notes.txt", { type: "text/plain" }));
    form.append("label", "Notes");
    const upload = await fetch(`/api/v1/projects/${project.id}/sources/upload`, {
      method: "POST",
      credentials: "include",
      headers: { "X-CSRF-Token": csrfToken },
      body: form,
    });
    if (!upload.ok) throw new Error(`upload failed ${upload.status}`);
    const analysis = await post(`/projects/${project.id}/analysis`, { source_id: source.id, use_ai: false });
    if (typeof analysis.id !== "string") throw new Error("analysis missing id");
    await post(`/projects/${project.id}/briefs`, {});
    return project.id as string;
  });

  // Brief editing persistence
  await page.goto(`/dashboard/projects/${projectId}/brief`, { waitUntil: "domcontentloaded" });
  await page.getByRole("button", { name: "Edit brief" }).click();
  const marker = `FINAL_EDIT_MARKER_${randomUUID().slice(0, 8)}`;
  const firstSection = page.locator("textarea").first();
  await firstSection.fill(marker);
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Brief updated and re-validated")).toBeVisible();
  await page.reload({ waitUntil: "domcontentloaded" });
  await expect(page.locator("main")).toContainText(marker);

  // Monitoring health check
  await page.goto(`/dashboard/projects/${projectId}/monitoring`, { waitUntil: "domcontentloaded" });
  await page.getByRole("button", { name: "Evaluate now" }).click();
  await expect(page.getByText(/Score:/)).toBeVisible();

  // Reports exports
  await page.goto(`/dashboard/projects/${projectId}/reports`, { waitUntil: "domcontentloaded" });
  const tmpDir = testInfo.outputPath("exports");
  fs.mkdirSync(tmpDir, { recursive: true });
  for (const format of ["csv", "xlsx", "pdf"] as const) {
    const button = page.getByRole("button", { name: `Export ${format.toUpperCase()}` });
    const downloadPromise = page.waitForEvent("download");
    await button.click();
    const download = await downloadPromise;
    const filePath = path.join(tmpDir, `final-report-${projectId}.${format}`);
    await download.saveAs(filePath);
    expect(fs.statSync(filePath).size).toBeGreaterThan(0);
  }

  // Route audit
  await page.goto(`/dashboard/projects/00000000-0000-0000-0000-000000000000`, { waitUntil: "domcontentloaded" });
  await expect(page.locator("body")).toContainText(/not found|Project not found/i);

  await page.goto("/this-route-does-not-exist", { waitUntil: "domcontentloaded" });
  await expect(page.locator("body")).toContainText(/404|not found/i);

  await page.context().clearCookies();
  await page.goto("/dashboard", { waitUntil: "domcontentloaded" });
  await expect(page).toHaveURL(/\/login/, { timeout: 20000 });
});