import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const PUBLIC_ROUTES = [
  { name: "landing", path: "/" },
  { name: "design-system", path: "/design-system" },
  { name: "login", path: "/login" },
  { name: "register", path: "/register" },
  { name: "forgot-password", path: "/forgot-password" },
  { name: "reset-password", path: "/reset-password" },
  { name: "not-found", path: "/nonexistent-route-404" },
];

async function assertAxeAndCapture(
  page: import("@playwright/test").Page,
  name: string,
  projectName: string,
  screenshotDir: string,
) {
  fs.mkdirSync(screenshotDir, { recursive: true });
  for (const theme of ["light", "dark"] as const) {
    await page.evaluate((t) => {
      document.documentElement.classList.toggle("dark", t === "dark");
    }, theme);
    await page.waitForTimeout(180);

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth + 2,
    );
    expect(overflow, `${name} (${projectName}, ${theme}) overflow`).toBe(false);

    const axe = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa"])
      .analyze();
    expect(axe.violations, `${name} (${projectName}, ${theme}) axe`).toEqual([]);

    await page.screenshot({
      path: path.join(screenshotDir, `${name}-${projectName}-${theme}.png`),
      fullPage: true,
    });
  }
}

for (const route of PUBLIC_ROUTES) {
  test(`${route.name} passes axe and captures light/dark screenshots`, async ({
    page,
  }, testInfo) => {
    await page.goto(route.path, { waitUntil: "networkidle" });
    await page.waitForTimeout(200);
    await assertAxeAndCapture(
      page,
      route.name,
      testInfo.project.name,
      testInfo.outputPath("screenshots"),
    );
  });
}

test("reduced motion disables hero WebGL canvas fallback cleanly", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/", { waitUntil: "networkidle" });
  expect(await page.locator("canvas").count()).toBe(0);
  await expect(page.getByRole("heading", { level: 1 })).toContainText(
    "evidence-backed project briefs",
  );
});

test("authenticated dashboard, project, request intake, and analysis screens pass axe & screenshots", async ({
  page,
}, testInfo) => {
  testInfo.setTimeout(120_000);
  const email = `ui-audit-${testInfo.project.name}-${Date.now()}@example.com`;
  await page.goto("/register", { waitUntil: "networkidle" });
  await page.getByLabel("Name").fill("UI Audit User");
  await page.getByLabel("Email").fill(email);
  await page.locator('input[autocomplete="new-password"]').first().fill("StrongPass123!");
  await page.locator('input[autocomplete="new-password"]').nth(1).fill("StrongPass123!");
  await page.getByRole("button", { name: "Create account" }).click();

  await page.waitForURL("**/dashboard");
  await page.waitForLoadState("networkidle");
  const screenshotDir = testInfo.outputPath("screenshots");
  await assertAxeAndCapture(page, "dashboard-empty", testInfo.project.name, screenshotDir);

  // Create project
  await page.goto("/dashboard/projects/new", { waitUntil: "networkidle" });
  await assertAxeAndCapture(page, "project-new", testInfo.project.name, screenshotDir);

  await page.getByLabel(/Project name/i).fill("Bakery Website");
  await page
    .getByLabel("Description")
    .fill("Build a modern e-commerce website with online payment integration.");
  await page.getByRole("button", { name: "Create project" }).click();
  await page.waitForURL((url) => {
    const match = /\/dashboard\/projects\/([^/]+)$/.exec(url.pathname);
    return match !== null && match[1] !== "new";
  });
  await expect(
    page.getByRole("heading", { level: 1, name: "Bakery Website" }),
  ).toBeVisible();
  await page.waitForLoadState("networkidle");

  // Submit client request
  await page
    .getByLabel(/Request text/i)
    .fill(
      "Build a modern bakery e-commerce website with online payment integration and product catalog. Deliver ASAP.",
    );
  await page.getByRole("button", { name: "Store request" }).click();
  await expect(page.getByText(/SHA-256:/)).toBeVisible();
  await assertAxeAndCapture(page, "project-detail", testInfo.project.name, screenshotDir);

  // Dashboard populated
  await page.goto("/dashboard", { waitUntil: "networkidle" });
  await assertAxeAndCapture(page, "dashboard-populated", testInfo.project.name, screenshotDir);

  // Analyse launcher & run
  await page.getByRole("link", { name: "Bakery Website" }).click();
  await expect(
    page.getByRole("heading", { level: 1, name: "Bakery Website" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Analyse requests" }).click();
  await page.waitForURL(/\/analyse$/);
  await page.waitForLoadState("networkidle");
  await assertAxeAndCapture(page, "analyse-launcher", testInfo.project.name, screenshotDir);

  await page.getByRole("button", { name: "Run analysis" }).click();
  await page.waitForURL(/\/analysis\/[^/]+$/);
  await page.waitForLoadState("networkidle");
  await page.waitForTimeout(250);
  await assertAxeAndCapture(page, "analysis-workspace", testInfo.project.name, screenshotDir);
});
