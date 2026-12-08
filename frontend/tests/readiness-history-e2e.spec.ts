import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

const PASSWORD = "StrongPass123!";

test("readiness history renders real initial snapshots with empty and error states", async ({
  page,
}) => {
  const email = `readiness-${randomUUID()}@example.test`;
  const registrationResponse = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/api/v1/auth/register",
  );
  await page.goto("/register", { waitUntil: "networkidle" });
  await page.getByLabel("Name").fill("History UI User");
  await page.getByLabel("Email").fill(email);
  await page.locator('input[autocomplete="new-password"]').first().fill(PASSWORD);
  await page.locator('input[autocomplete="new-password"]').nth(1).fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  const registration = await registrationResponse;
  expect(registration.status()).toBe(201);
  const auth = await registration.json() as {
    workspace: { id: string };
  };

  const project = await page.evaluate(async (workspaceId) => {
    const csrfCookie = document.cookie
      .split("; ")
      .find((cookie) => cookie.startsWith("briefready_csrf="));
    const csrfToken = csrfCookie
      ? decodeURIComponent(csrfCookie.slice("briefready_csrf=".length))
      : "";
    const post = async (path: string, body: unknown) => {
      const response = await fetch(path, {
        method: "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": csrfToken,
        },
        body: JSON.stringify(body),
      });
      const payload = await response.json();
      if (!response.ok) {
        throw new Error(`API request failed with status ${response.status}.`);
      }
      return payload as Record<string, string>;
    };
    const project = await post(`/api/v1/workspaces/${workspaceId}/projects`, {
      name: "Readiness history project",
      project_type: "website",
    });
    return { projectId: project.id };
  }, auth.workspace.id);

  const historyRoute =
    `**/api/v1/projects/${project.projectId}/readiness-history`;
  await page.route(historyRoute, async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 300));
    await route.continue();
  });
  const emptyHistoryResponsePromise = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname.endsWith("/readiness-history"),
  );
  await page.goto(
    `/dashboard/projects/${project.projectId}/readiness-history`,
    { waitUntil: "domcontentloaded" },
  );
  await expect(page.getByLabel("Loading readiness history")).toBeVisible();
  const emptyHistoryResponse = await emptyHistoryResponsePromise;
  expect(emptyHistoryResponse.status()).toBe(200);
  await expect(page.getByText("No history yet", { exact: true })).toBeVisible();
  await page.unroute(historyRoute);

  const created = await page.evaluate(async (projectId) => {
    const csrfCookie = document.cookie
      .split("; ")
      .find((cookie) => cookie.startsWith("briefready_csrf="));
    const csrfToken = csrfCookie
      ? decodeURIComponent(csrfCookie.slice("briefready_csrf=".length))
      : "";
    const post = async (path: string, body: unknown) => {
      const response = await fetch(path, {
        method: "POST",
        credentials: "include",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": csrfToken,
        },
        body: JSON.stringify(body),
      });
      const payload = await response.json();
      if (!response.ok) {
        throw new Error(`API request failed with status ${response.status}.`);
      }
      return payload as Record<string, string>;
    };
    await post(`/api/v1/projects/${projectId}/sources`, {
      raw_text:
        "Create a bakery website with online checkout and a private delivery schedule.",
      label: "Initial client request",
    });
    const brief = await post(`/api/v1/projects/${projectId}/briefs`, {});
    return { projectId, briefId: brief.id };
  }, project.projectId);

  const historyResponsePromise = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname.endsWith("/readiness-history"),
  );
  await page.goto(
    `/dashboard/projects/${created.projectId}/readiness-history`,
    { waitUntil: "networkidle" },
  );
  const historyResponse = await historyResponsePromise;
  expect(historyResponse.status()).toBe(200);
  await expect(
    page.getByRole("heading", { name: "Readiness history" }),
  ).toBeVisible();
  await expect(page.getByText("brief generated", { exact: true })).toBeVisible();
  await expect(page.getByText("Initial score")).toBeVisible();
  await expect(
    page.getByRole("main").getByText("Actor: History UI User", { exact: true }),
  ).toBeVisible();
  await expect(page.getByText(/Brief: [a-f0-9]{8}/i)).toBeVisible();
  expect(created.briefId).toMatch(
    /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i,
  );

  await page.goto(
    `/dashboard/projects/${randomUUID()}/readiness-history`,
    { waitUntil: "networkidle" },
  );
  await expect(page.locator('p[role="alert"]')).toContainText("Project not found");
});
