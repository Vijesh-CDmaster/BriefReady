import { defineConfig, devices } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

function resolveChromiumExecutable(): string | undefined {
  const localAppData = process.env.LOCALAPPDATA;
  if (!localAppData) return undefined;
  const msPlaywright = path.join(localAppData, "ms-playwright");
  if (!fs.existsSync(msPlaywright)) return undefined;

  const dirs = fs.readdirSync(msPlaywright).filter((d) =>
    d.startsWith("chromium_headless_shell-"),
  );
  for (const dir of dirs.sort().reverse()) {
    const candidate = path.join(
      msPlaywright,
      dir,
      "chrome-headless-shell-win64",
      "chrome-headless-shell.exe",
    );
    if (fs.existsSync(candidate)) return candidate;
  }
  return undefined;
}

const executablePath = resolveChromiumExecutable();

export default defineConfig({
  testDir: "./tests",
  timeout: 45_000,
  fullyParallel: false,
  reporter: [["list"]],
  use: {
    baseURL: process.env.PLAYWRIGHT_BASE_URL ?? "http://127.0.0.1:3000",
    trace: "off",
    launchOptions: executablePath ? { executablePath } : undefined,
  },
  projects: [
    {
      name: "desktop",
      use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } },
    },
    {
      name: "mobile",
      use: { ...devices["Desktop Chrome"], viewport: { width: 390, height: 844 } },
    },
  ],
});
