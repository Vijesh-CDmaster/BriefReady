import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

const PASSWORD = "StrongPass123!";

test("authenticated client request-to-scope-change workflow persists real project history", async ({
  page,
}, testInfo) => {
  const browserStates: Array<{
    step: string;
    url: string;
    authState: "authenticated" | "anonymous";
    authStatus: number;
  }> = [];
  let apiSteps: Array<{ method: string; path: string; status: number }> = [];
  const recordAuthState = async (
    step: string,
    expectedState: "authenticated" | "anonymous",
  ) => {
    const authStatus = await page.evaluate(async () => {
      const response = await fetch("/api/v1/auth/me", {
        credentials: "include",
      });
      return response.status;
    });
    const authState =
      authStatus === 200
        ? "authenticated"
        : authStatus === 401
          ? "anonymous"
          : null;
    expect(authState).toBe(expectedState);
    browserStates.push({ step, url: page.url(), authState: expectedState, authStatus });
  };
  const email = `workflow-${randomUUID()}@example.test`;
  const registrationResponse = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/api/v1/auth/register",
  );
  await page.goto("/register", { waitUntil: "networkidle" });
  const health = await page.evaluate(async () => {
    const response = await fetch("/api/v1/health");
    const body = await response.json();
    return {
      status: response.status,
      databaseStatus: body.database?.status ?? null,
    };
  });
  expect(health).toEqual({ status: 200, databaseStatus: "connected" });
  await page.getByLabel("Name").fill("Workflow E2E User");
  await page.getByLabel("Email").fill(email);
  await page.locator('input[autocomplete="new-password"]').first().fill(PASSWORD);
  await page.locator('input[autocomplete="new-password"]').nth(1).fill(PASSWORD);
  await page.getByRole("button", { name: "Create account" }).click();
  const registration = await registrationResponse;
  expect(registration.status()).toBe(201);
  await expect(page).toHaveURL(/\/dashboard$/);
  await recordAuthState("registration", "authenticated");
  const auth = (await registration.json()) as {
    workspace: { id: string };
  };

  const workflow = await page.evaluate(async (workspaceId) => {
    const csrfCookie = document.cookie
      .split("; ")
      .find((cookie) => cookie.startsWith("briefready_csrf="));
    const csrfToken = csrfCookie
      ? decodeURIComponent(csrfCookie.slice("briefready_csrf=".length))
      : "";
    if (!csrfToken) throw new Error("CSRF cookie is unavailable.");

    const steps: Array<{ method: string; path: string; status: number }> = [];
    const asRecord = (value: unknown): Record<string, unknown> => {
      if (typeof value !== "object" || value === null || Array.isArray(value)) {
        throw new Error("Unexpected API response shape.");
      }
      return value as Record<string, unknown>;
    };
    const asRecords = (value: unknown): Array<Record<string, unknown>> => {
      if (!Array.isArray(value)) throw new Error("Expected an API response list.");
      return value.map(asRecord);
    };
    const asString = (value: unknown, key: string): string => {
      const field = asRecord(value)[key];
      if (typeof field !== "string" || field.length === 0) {
        throw new Error(`Missing ${key} in API response.`);
      }
      return field;
    };
    const asNumber = (value: unknown, key: string): number => {
      const field = asRecord(value)[key];
      if (typeof field !== "number") throw new Error(`Missing ${key} in API response.`);
      return field;
    };
    const api = async (
      path: string,
      method = "GET",
      body?: unknown,
    ): Promise<Record<string, unknown>> => {
      const response = await fetch(`/api/v1${path}`, {
        method,
        credentials: "include",
        headers: {
          Accept: "application/json",
          "X-CSRF-Token": csrfToken,
          ...(body === undefined ? {} : { "Content-Type": "application/json" }),
        },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
      steps.push({ method, path, status: response.status });
      const payload: unknown = await response.json();
      if (!response.ok) {
        throw new Error(`${method} ${path} failed with status ${response.status}.`);
      }
      return asRecord(payload);
    };

    const createRequirement = async (
      projectId: string,
      sourceId: string,
      analysisId: string,
      statement: string,
      quote: string,
      existingRequirements: Array<Record<string, unknown>>,
    ) => {
      const existing = existingRequirements.find(
        (requirement) => requirement.statement === statement,
      );
      if (existing) return existing;
      return api(
        `/projects/${projectId}/requirements`,
        "POST",
        {
          source_id: sourceId,
          analysis_run_id: analysisId,
          statement,
          category: "functional",
          status: "unclear",
          quote,
        },
      );
    };

    const originalText =
      "The storefront supports card payments. The bakery provides a delivery schedule. The site should be fast and modern.";
    const revisedText =
      "The storefront supports card payments using saved cards. The bakery provides a delivery schedule. The site should be fast and modern. Add a private reporting dashboard.";
    const project = await api(
      `/workspaces/${workspaceId}/projects`,
      "POST",
      { name: "Workflow E2E Project", project_type: "website" },
    );
    const projectId = asString(project, "id");
    const originalSource = await api(
      `/projects/${projectId}/sources`,
      "POST",
      { raw_text: originalText, label: "Initial client request" },
    );
    const originalSourceId = asString(originalSource, "id");

    const form = new FormData();
    form.append(
      "file",
      new File(
        [
          "Supporting design notes: the bakery brand should feel modern, and customers need fast checkout.",
        ],
        "supporting-notes.txt",
        { type: "text/plain" },
      ),
    );
    form.append("label", "Supporting notes");
    const uploadResponse = await fetch(
      `/api/v1/projects/${projectId}/sources/upload`,
      {
        method: "POST",
        credentials: "include",
        headers: { "X-CSRF-Token": csrfToken },
        body: form,
      },
    );
    steps.push({
      method: "POST",
      path: `/projects/${projectId}/sources/upload`,
      status: uploadResponse.status,
    });
    const uploaded = asRecord(await uploadResponse.json());
    if (!uploadResponse.ok) {
      throw new Error(`Document upload failed with status ${uploadResponse.status}.`);
    }

    const firstAnalysis = await api(
      `/projects/${projectId}/analysis`,
      "POST",
      { source_id: originalSourceId, use_ai: false },
    );
    const firstAnalysisId = asString(firstAnalysis, "id");
    const extractedRequirements = asRecords(firstAnalysis.requirements);
    if (extractedRequirements.length === 0) {
      throw new Error("Analysis returned no extracted requirements.");
    }

    const firstRequirementsResponse = await api(`/analysis/${firstAnalysisId}`);
    const firstRequirements = asRecords(firstRequirementsResponse.requirements);
    const paymentRequirement = await createRequirement(
      projectId,
      originalSourceId,
      firstAnalysisId,
      "The storefront supports card payments.",
      "The storefront supports card payments.",
      firstRequirements,
    );
    const deliveryRequirement = await createRequirement(
      projectId,
      originalSourceId,
      firstAnalysisId,
      "The bakery provides a delivery schedule.",
      "The bakery provides a delivery schedule.",
      firstRequirements,
    );
    const paymentRequirementId = asString(paymentRequirement, "id");
    const deliveryRequirementId = asString(deliveryRequirement, "id");

    const verifiedPayment = await api(
      `/requirements/${paymentRequirementId}/verify?version=${asNumber(paymentRequirement, "version")}`,
      "POST",
    );
    const verifiedEvidence = asRecords(verifiedPayment.evidence);
    if (!verifiedEvidence.some((evidence) => evidence.verification_status === "verified")) {
      throw new Error("The payment requirement evidence was not verified.");
    }
    const reviewedPayment = await api(
      `/requirements/${paymentRequirementId}/review`,
      "POST",
      {
        action: "approve",
        note: "Verified against the preserved client request.",
        version: asNumber(verifiedPayment, "version"),
      },
    );
    if (reviewedPayment.status !== "approved") {
      throw new Error("The verified payment requirement was not approved.");
    }
    const dependency = await api(
      `/projects/${projectId}/dependencies`,
      "POST",
      {
        source_requirement_id: paymentRequirementId,
        target_requirement_id: deliveryRequirementId,
        dependency_type: "depends_on",
        explanation: "Payment checkout depends on the delivery schedule being available.",
        source_request_id: originalSourceId,
      },
    );
    const initialBrief = await api(`/projects/${projectId}/briefs`, "POST", {});
    const initialBriefId = asString(initialBrief, "id");
    const approvedBrief = await api(
      `/briefs/${initialBriefId}/approve`,
      "POST",
      { action: "approve", reason: "Initial brief reviewed." },
    );
    if (approvedBrief.status !== "approved") {
      throw new Error("Initial brief was not approved.");
    }
    const approvedBriefSnapshot = await api(`/briefs/${initialBriefId}`);

    const revisedSource = await api(
      `/projects/${projectId}/sources`,
      "POST",
      { raw_text: revisedText, label: "Changed client request" },
    );
    const revisedSourceId = asString(revisedSource, "id");
    await new Promise((resolve) => window.setTimeout(resolve, 50));
    const revisedAnalysis = await api(
      `/projects/${projectId}/analysis`,
      "POST",
      { source_id: revisedSourceId, use_ai: false },
    );
    const revisedAnalysisId = asString(revisedAnalysis, "id");
    const revisedRequirements = asRecords(revisedAnalysis.requirements);
    await createRequirement(
      projectId,
      revisedSourceId,
      revisedAnalysisId,
      "The storefront supports card payments using saved cards.",
      "The storefront supports card payments using saved cards.",
      revisedRequirements,
    );
    await createRequirement(
      projectId,
      revisedSourceId,
      revisedAnalysisId,
      "The bakery provides a delivery schedule.",
      "The bakery provides a delivery schedule.",
      revisedRequirements,
    );

    const detection = await api(
      `/projects/${projectId}/scope/detect`,
      "POST",
    );
    const findings = asRecords(detection.items);
    const ambiguity = findings.find(
      (finding) => finding.kind === "ambiguity" && finding.status === "open",
    );
    if (!ambiguity) throw new Error("The ambiguous scope finding was not detected.");
    const resolvedFinding = await api(
      `/scope-findings/${asString(ambiguity, "id")}/resolve`,
      "POST",
      { status: "resolved", reason: "The client confirmed the desired performance target." },
    );

    const scopeDetection = await api(
      `/projects/${projectId}/scope-diff/detect`,
      "POST",
    );
    const scopeChangesResponse = await api(`/projects/${projectId}/scope-diff`);
    const scopeChanges = asRecords(scopeChangesResponse.items);
    const modifiedPayment = scopeChanges.find(
      (change) =>
        (change.change_category === "more_specific" ||
          change.change_category === "modified") &&
        change.new_value ===
          "The storefront supports card payments using saved cards.",
    );
    if (!modifiedPayment) {
      throw new Error("The revised payment requirement was not detected as a scope change.");
    }
    if (modifiedPayment.requirement_id !== paymentRequirementId) {
      throw new Error(
        `Scope change ${String(modifiedPayment.change_category)} targets ${String(
          modifiedPayment.requirement_id,
        )}, not the existing payment requirement.`,
      );
    }
    const acceptedChange = await api(
      `/scope-changes/${asString(modifiedPayment, "id")}/decide`,
      "POST",
      { action: "accept", reason: "Saved-card support was approved." },
    );
    if (acceptedChange.review_status !== "accepted") {
      throw new Error("The scope change was not accepted.");
    }

    const updatedPayment = await api(`/requirements/${paymentRequirementId}`);
    const dependencies = await api(`/projects/${projectId}/dependencies`);
    const dependencyItems = asRecords(dependencies.items);
    const dependencyId = asString(dependency, "id");
    const dependencyPreserved = dependencyItems.some(
      (item) =>
        item.id === dependencyId &&
        item.source_requirement_id === paymentRequirementId &&
        item.target_requirement_id === deliveryRequirementId,
    );
    const briefs = asRecords((await api(`/projects/${projectId}/briefs`)).items);
    const previousBrief = await api(`/briefs/${initialBriefId}`);
    const briefSnapshot = (brief: Record<string, unknown>) =>
      JSON.stringify({
        status: brief.status,
        title: brief.title,
        overview: brief.overview,
        business_objective: brief.business_objective,
        functional_requirements: brief.functional_requirements,
        readiness_score: brief.readiness_score,
        readiness_breakdown: brief.readiness_breakdown,
      });
    const previousBriefUnchanged =
      briefSnapshot(approvedBriefSnapshot) === briefSnapshot(previousBrief);
    const readiness = await api(`/projects/${projectId}/readiness-history`);
    const readinessItems = asRecords(readiness.items);
    const scopeHistory = readinessItems.find(
      (item) =>
        item.trigger === "scope_change_accepted" &&
        item.scope_change_id === acceptedChange.id,
    );
    const scopeHistoryCount = readinessItems.filter(
      (item) =>
        item.trigger === "scope_change_accepted" &&
        item.scope_change_id === acceptedChange.id,
    ).length;
    const draftBrief = briefs.find((brief) => brief.status === "draft");
    const readinessRecalculated =
      draftBrief !== undefined &&
      scopeHistory !== undefined &&
      draftBrief.readiness_score === scopeHistory.new_score;
    const acceptedScopeRecords = asRecords(
      (await api(`/projects/${projectId}/scope-diff`)).items,
    );
    const acceptedScope = acceptedScopeRecords.find(
      (change) => change.id === acceptedChange.id,
    );
    const projectChanges = await api(`/projects/${projectId}/changes`);
    const projectChangeItems = asRecords(projectChanges.items);
    const projectChangeHistoryRecorded = projectChangeItems.some(
      (change) =>
        change.entity_type === "requirement" ||
        change.entity_type === "dependency",
    );

    return {
      projectId,
      initialBriefId,
      paymentRequirementId,
      deliveryRequirementId,
      dependencyId,
      uploadedFileName: uploaded.file_name,
      firstAnalysisRequirementCount: extractedRequirements.length,
      revisedAnalysisId,
      scopeDetectionCount: asNumber(scopeDetection, "created"),
      resolvedFindingStatus: resolvedFinding.status,
      acceptedChangeId: acceptedChange.id,
      updatedPaymentStatement: updatedPayment.statement,
      updatedPaymentVersion: asNumber(updatedPayment, "version"),
      dependencyPreserved,
      briefStatuses: briefs.map((brief) => ({
        id: brief.id,
        status: brief.status,
      })),
      previousBriefStatus: previousBrief.status,
      previousBriefUnchanged,
      scopeHistoryRecorded: Boolean(scopeHistory),
      scopeHistoryCount,
      readinessRecalculated,
      scopeDecisionRecorded:
        acceptedScope?.review_status === "accepted" &&
        typeof acceptedScope.decided_by_id === "string" &&
        typeof acceptedScope.decision_reason === "string",
      projectChangeHistoryRecorded,
      steps,
    };
  }, auth.workspace.id);
  apiSteps = workflow.steps;

  expect(workflow.uploadedFileName).toBe("supporting-notes.txt");
  expect(workflow.firstAnalysisRequirementCount).toBeGreaterThan(0);
  expect(workflow.resolvedFindingStatus).toBe("resolved");
  expect(workflow.updatedPaymentStatement).toBe(
    "The storefront supports card payments using saved cards.",
  );
  expect(workflow.updatedPaymentVersion).toBeGreaterThan(1);
  expect(workflow.dependencyPreserved).toBe(true);
  expect(workflow.previousBriefStatus).toBe("approved");
  expect(workflow.previousBriefUnchanged).toBe(true);
  expect(workflow.briefStatuses).toContainEqual({
    id: workflow.initialBriefId,
    status: "approved",
  });
  expect(workflow.briefStatuses.filter((brief) => brief.status === "draft")).toHaveLength(1);
  expect(workflow.scopeHistoryRecorded).toBe(true);
  expect(workflow.scopeHistoryCount).toBe(1);
  expect(workflow.readinessRecalculated).toBe(true);
  expect(workflow.scopeDecisionRecorded).toBe(true);
  expect(workflow.projectChangeHistoryRecorded).toBe(true);

  await page.goto(
    `/dashboard/projects/${workflow.projectId}/readiness-history`,
    { waitUntil: "networkidle" },
  );
  await expect(page).toHaveURL(
    new RegExp(`/dashboard/projects/${workflow.projectId}/readiness-history$`),
  );
  await expect(
    page.getByRole("heading", { name: "Readiness history" }),
  ).toBeVisible();
  await expect(page.locator("main")).toContainText("scope change accepted");
  await recordAuthState("readiness-history", "authenticated");

  await page.goto("/dashboard", { waitUntil: "networkidle" });
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login(?:\?.*)?$/);
  await recordAuthState("logout", "anonymous");
  await page.goto(
    `/dashboard/projects/${workflow.projectId}/readiness-history`,
    { waitUntil: "domcontentloaded" },
  );
  await expect(page).toHaveURL(/\/login\?next=/, { timeout: 15000 });
  await recordAuthState("protected-route-after-logout", "anonymous");
  await testInfo.attach("workflow-e2e-diagnostics", {
    body: Buffer.from(
      JSON.stringify(
        {
          apiRequests: apiSteps,
          browserStates,
          finalUrl: page.url(),
        },
        null,
        2,
      ),
    ),
    contentType: "application/json",
  });
});
