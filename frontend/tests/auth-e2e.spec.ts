import { randomUUID } from "node:crypto";
import { expect, test, type Page, type TestInfo } from "@playwright/test";

const PASSWORD = "StrongPass123!";
const NEXT_PASSWORD = "UpdatedPass456!";
const SESSION_COOKIE = "briefready_session";
const CSRF_COOKIE = "briefready_csrf";

interface AuthDiagnostics {
  browserErrors: string[];
  failedRequests: string[];
  authResponseStatuses: Record<string, number[]>;
  steps: Array<Record<string, unknown>>;
}

function scrub(value: string): string {
  return value
    .replace(/[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}/gi, "[email]")
    .replace(/[A-Za-z0-9_-]{32,}/g, "[redacted]")
    .slice(0, 240);
}

function attachDiagnostics(page: Page): AuthDiagnostics {
  const diagnostics: AuthDiagnostics = {
    browserErrors: [],
    failedRequests: [],
    authResponseStatuses: {},
    steps: [],
  };
  page.on("console", (message) => {
    if (message.type() === "error") {
      diagnostics.browserErrors.push(scrub(message.text()));
    }
  });
  page.on("pageerror", (error) => {
    diagnostics.browserErrors.push(scrub(error.name));
  });
  page.on("requestfailed", (request) => {
    diagnostics.failedRequests.push(
      `${request.method()} ${new URL(request.url()).pathname}: ${scrub(
        request.failure()?.errorText ?? "request failed",
      )}`,
    );
  });
  page.on("response", (response) => {
    const path = new URL(response.url()).pathname;
    if (path === "/api/v1/auth/me") {
      diagnostics.authResponseStatuses.me ??= [];
      diagnostics.authResponseStatuses.me.push(response.status());
    }
  });
  return diagnostics;
}

function recordStep(
  diagnostics: AuthDiagnostics,
  page: Page,
  step: string,
  authState: "authenticated" | "anonymous",
  extra: Record<string, unknown> = {},
) {
  const url = new URL(page.url());
  diagnostics.steps.push({
    step,
    path: url.pathname,
    queryKeys: [...url.searchParams.keys()],
    authState,
    ...extra,
  });
}

function cookieHeaderMetadata(headers: Array<{ name: string; value: string }>) {
  return headers
    .filter((header) => header.name.toLowerCase() === "set-cookie")
    .map(({ value }) => {
      const [name] = value.split("=", 1);
      const attributes = value
        .split(";")
        .slice(1)
        .map((attribute) => attribute.trim());
      const getValue = (attributeName: string) =>
        attributes.find((attribute) =>
          attribute.toLowerCase().startsWith(`${attributeName.toLowerCase()}=`),
        )?.split("=", 2)[1] ?? null;
      return {
        name,
        domain: getValue("domain"),
        path: getValue("path"),
        sameSite: getValue("samesite"),
        secure: attributes.some((attribute) => attribute.toLowerCase() === "secure"),
        httpOnly: attributes.some((attribute) => attribute.toLowerCase() === "httponly"),
      };
    });
}

async function saveDiagnostics(
  testInfo: TestInfo,
  diagnostics: AuthDiagnostics,
) {
  await testInfo.attach("auth-e2e-diagnostics", {
    body: Buffer.from(JSON.stringify(diagnostics, null, 2)),
    contentType: "application/json",
  });
}

async function registerFromUi(page: Page, email: string, url = "/register") {
  const responsePromise = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/api/v1/auth/register",
  );
  await page.goto(url, { waitUntil: "networkidle" });
  const health = await page.evaluate(async () => {
    const response = await fetch("/api/v1/health");
    const body = await response.json();
    return {
      status: response.status,
      databaseStatus: body.database?.status ?? null,
    };
  });
  expect(health.status, "Backend health status").toBe(200);
  expect(health.databaseStatus, "Backend database status").toBe("connected");
  await page.getByLabel("Name").fill("E2E Account");
  await page.getByLabel("Email").fill(email);
  await page.locator('input[autocomplete="new-password"]').first().fill(PASSWORD);
  await page.locator('input[autocomplete="new-password"]').nth(1).fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  const response = await responsePromise;
  return { response, body: await response.json() as Record<string, unknown> };
}

async function signOut(page: Page) {
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login(?:\?.*)?$/);
}

test("registration persists through navigation and refresh; logout protects dashboard; login restores access", async ({
  page,
  context,
}, testInfo) => {
  const diagnostics = attachDiagnostics(page);
  const email = `auth-${randomUUID()}@example.test`;
  try {
    const registration = await registerFromUi(page, email);
    expect(registration.response.status()).toBe(201);
    expect(registration.body).toHaveProperty("user");
    expect(registration.body).toHaveProperty("workspace");
    expect(registration.body).toHaveProperty("csrf_token");
    await expect(page).toHaveURL(/\/dashboard$/);

    const cookies = await context.cookies();
    const sessionCookie = cookies.find((cookie) => cookie.name === SESSION_COOKIE);
    const csrfCookie = cookies.find((cookie) => cookie.name === CSRF_COOKIE);
    expect(sessionCookie).toBeDefined();
    expect(sessionCookie).toMatchObject({
      path: "/",
      httpOnly: true,
      secure: false,
      sameSite: "Lax",
    });
    expect(csrfCookie).toMatchObject({
      path: "/",
      httpOnly: false,
      secure: false,
      sameSite: "Lax",
    });
    const setCookieAttributes = cookieHeaderMetadata(
      await registration.response.headersArray(),
    );
    expect(setCookieAttributes).toHaveLength(2);
    expect(
      setCookieAttributes.find((cookie) => cookie.name === SESSION_COOKIE),
    ).toMatchObject({
      domain: null,
      path: "/",
      sameSite: "lax",
      secure: false,
      httpOnly: true,
    });
    recordStep(diagnostics, page, "registration", "authenticated", {
      status: registration.response.status(),
      responseBodyShape: {
        user: "user" in registration.body,
        workspace: "workspace" in registration.body,
        csrfToken: "csrf_token" in registration.body,
      },
      setCookieAttributes,
      sessionCookie: {
        domain: sessionCookie?.domain,
        path: sessionCookie?.path,
        sameSite: sessionCookie?.sameSite,
        secure: sessionCookie?.secure,
        httpOnly: sessionCookie?.httpOnly,
      },
      csrfCookie: {
        domain: csrfCookie?.domain,
        path: csrfCookie?.path,
        sameSite: csrfCookie?.sameSite,
        secure: csrfCookie?.secure,
        httpOnly: csrfCookie?.httpOnly,
      },
    });

    await page.goto("/dashboard/projects/new", { waitUntil: "networkidle" });
    await expect(page).toHaveURL(/\/dashboard\/projects\/new$/);
    recordStep(diagnostics, page, "navigation", "authenticated");
    await page.reload({ waitUntil: "networkidle" });
    expect(diagnostics.authResponseStatuses.me?.at(-1)).toBe(200);
    recordStep(diagnostics, page, "refresh", "authenticated");

    await signOut(page);
    expect(
      (await context.cookies()).some((cookie) => cookie.name === SESSION_COOKIE),
    ).toBe(false);
    recordStep(diagnostics, page, "logout", "anonymous");

    await page.goto("/dashboard", { waitUntil: "networkidle" });
    await expect(page).toHaveURL(/\/login\?next=/);
    expect(diagnostics.authResponseStatuses.me?.at(-1)).toBe(401);
    recordStep(diagnostics, page, "protected-route", "anonymous");

    const loginResponsePromise = page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === "/api/v1/auth/login",
    );
    await page.getByLabel("Email").fill(email);
    await page.locator('input[autocomplete="current-password"]').fill(PASSWORD);
    await page.getByRole("button", { name: "Sign in" }).click();
    const loginResponse = await loginResponsePromise;
    expect(loginResponse.status()).toBe(200);
    await expect(page).toHaveURL(/\/dashboard$/);
    await page.reload({ waitUntil: "networkidle" });
    expect(diagnostics.authResponseStatuses.me?.at(-1)).toBe(200);
    recordStep(diagnostics, page, "login", "authenticated", {
      status: loginResponse.status(),
    });
  } finally {
    await saveDiagnostics(testInfo, diagnostics);
  }
});

test("invalid credentials are rejected without exposing the account state", async ({
  page,
}, testInfo) => {
  const diagnostics = attachDiagnostics(page);
  try {
    const responsePromise = page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === "/api/v1/auth/login",
    );
    await page.goto("/login", { waitUntil: "networkidle" });
    await page.getByLabel("Email").fill(`missing-${randomUUID()}@example.test`);
    await page.locator('input[autocomplete="current-password"]').fill("InvalidPass123!");
    await page.getByRole("button", { name: "Sign in" }).click();
    const response = await responsePromise;
    expect(response.status()).toBe(401);
    const body = await response.json();
    expect(body.code).toBe("INVALID_CREDENTIALS");
    await expect(
      page.locator('p[role="alert"]').filter({ hasText: "Invalid email or password." }),
    ).toHaveText("Invalid email or password.");
    await expect(page).toHaveURL(/\/login$/);
    recordStep(diagnostics, page, "invalid-login", "anonymous", {
      status: response.status(),
      errorCode: body.code,
    });
  } finally {
    await saveDiagnostics(testInfo, diagnostics);
  }
});

test("invalid session is rejected and password reset completes through the real API", async ({
  page,
  context,
}, testInfo) => {
  const diagnostics = attachDiagnostics(page);
  const email = `reset-${randomUUID()}@example.test`;
  try {
    const registration = await registerFromUi(page, email);
    expect(registration.response.status()).toBe(201);

    const sessionCookie = (await context.cookies()).find(
      (cookie) => cookie.name === SESSION_COOKIE,
    );
    expect(sessionCookie).toBeDefined();
    await context.addCookies([
      {
        name: SESSION_COOKIE,
        value: "invalid-session",
        domain: new URL(page.url()).hostname,
        path: "/",
        httpOnly: true,
        secure: false,
        sameSite: "Lax",
      },
    ]);
    await page.goto("/dashboard", { waitUntil: "networkidle" });
    await expect(page).toHaveURL(/\/login\?next=/);
    expect(diagnostics.authResponseStatuses.me?.at(-1)).toBe(401);
    recordStep(diagnostics, page, "invalid-session", "anonymous");
    await context.clearCookies();

    await page.goto("/forgot-password", { waitUntil: "networkidle" });
    await page.getByLabel("Email").fill(email);
    await page.getByRole("button", { name: "Send reset link" }).click();
    await expect(
      page.getByRole("button", { name: "Continue to choose a new password" }),
    ).toBeVisible();
    await page
      .getByRole("button", { name: "Continue to choose a new password" })
      .click();
    await expect(page).toHaveURL(/\/reset-password\?token=/);

    const resetResponsePromise = page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === "/api/v1/auth/password/reset",
    );
    await page.locator('input[autocomplete="new-password"]').first().fill(NEXT_PASSWORD);
    await page.locator('input[autocomplete="new-password"]').nth(1).fill(NEXT_PASSWORD);
    await page.getByRole("button", { name: "Set new password" }).click();
    const resetResponse = await resetResponsePromise;
    expect(resetResponse.status()).toBe(204);
    await expect(page.getByText(/Your password has been changed/)).toBeVisible();
    recordStep(diagnostics, page, "password-reset", "anonymous", {
      status: resetResponse.status(),
      path: "/reset-password",
    });

    await page.getByRole("button", { name: "Sign in" }).click();
    const loginResponsePromise = page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === "/api/v1/auth/login",
    );
    await page.getByLabel("Email").fill(email);
    await page.locator('input[autocomplete="current-password"]').fill(NEXT_PASSWORD);
    await page.getByRole("button", { name: "Sign in" }).click();
    const loginResponse = await loginResponsePromise;
    expect(loginResponse.status()).toBe(200);
    await expect(page).toHaveURL(/\/dashboard$/);
    await page.reload({ waitUntil: "networkidle" });
    expect(diagnostics.authResponseStatuses.me?.at(-1)).toBe(200);
    recordStep(diagnostics, page, "login-after-reset", "authenticated", {
      status: loginResponse.status(),
    });
  } finally {
    await saveDiagnostics(testInfo, diagnostics);
  }
});

test("localhost host alias keeps the registration session on same-origin API requests", async ({
  page,
}) => {
  const configuredBase = new URL(
    process.env.PLAYWRIGHT_BASE_URL ?? "http://127.0.0.1:3000",
  );
  test.skip(
    !["localhost", "127.0.0.1"].includes(configuredBase.hostname),
    "This host-alias regression test requires a local Playwright server.",
  );
  const appBase = new URL(configuredBase.origin);
  appBase.hostname =
    configuredBase.hostname === "127.0.0.1" ? "localhost" : "127.0.0.1";

  const projectStatuses: number[] = [];
  page.on("response", (response) => {
    const path = new URL(response.url()).pathname;
    if (/\/api\/v1\/workspaces\/[^/]+\/projects$/.test(path)) {
      projectStatuses.push(response.status());
    }
  });

  const registration = await registerFromUi(
    page,
    `host-alias-${randomUUID()}@example.test`,
    new URL("/register", appBase).toString(),
  );
  expect(registration.response.status()).toBe(201);
  expect(new URL(registration.response.url()).origin).toBe(appBase.origin);
  await expect(page).toHaveURL(new URL("/dashboard", appBase).toString());
  await page.goto(new URL("/dashboard", appBase).toString(), {
    waitUntil: "networkidle",
  });

  const authStatus = await page.evaluate(async () => {
    const response = await fetch("/api/v1/auth/me", {
      credentials: "include",
      cache: "no-store",
    });
    return response.status;
  });
  expect(authStatus).toBe(200);
  await expect(
    page.getByRole("heading", { name: "Workspace Projects" }),
  ).toBeVisible();
  await expect(page.getByText("Sign in to continue.")).toHaveCount(0);
  expect(projectStatuses).toContain(200);
  expect(projectStatuses).not.toContain(401);
});
