"use client";

import Link from "next/link";
import { useState } from "react";

import { AuthLayout } from "@/components/layouts/auth-layout";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, ApiError } from "@/lib/api";

interface ResetLink {
  token: string;
  expiresInMinutes: number;
}

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const [resetLink, setResetLink] = useState<ResetLink | null>(null);

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const data = await api.forgotPassword({ email });
      setResetLink(
        data.reset_token
          ? { token: data.reset_token, expiresInMinutes: data.expires_in_minutes }
          : null,
      );
      setSubmitted(true);
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        setError(
          "Password reset is unavailable on the running API server. Restart it and try again.",
        );
      } else {
        setError(
          err instanceof ApiError ? err.message : "Unable to start a password reset.",
        );
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout
      title="Reset your password"
      description="Enter the email address associated with your account."
      footer={
        <Link href="/login" className="underline underline-offset-4 hover:text-foreground">
          Back to sign in
        </Link>
      }
    >
      {submitted ? (
        <div className="space-y-4">
          <p className="text-sm">
            If an account exists for <span className="font-medium">{email}</span>, a
            single-use reset link has been created and expires in{" "}
            {resetLink?.expiresInMinutes ?? 60} minutes.
          </p>
          {resetLink ? (
            <Button
              nativeButton={false}
              render={
                <Link
                  href={`/reset-password?token=${encodeURIComponent(resetLink.token)}`}
                />
              }
            >
              Continue to choose a new password
            </Button>
          ) : (
            <p className="text-sm text-muted-foreground">
              No account uses that address.
            </p>
          )}
          <p className="text-xs text-muted-foreground">
            This build has no email delivery configured, so the link is shown here
            instead of being emailed.
          </p>
        </div>
      ) : (
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="forgot-email">Email</Label>
            <Input
              id="forgot-email"
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              className="h-9"
            />
          </div>

          {error ? (
            <p role="alert" className="text-sm text-destructive">
              {error}
            </p>
          ) : null}

          <Button type="submit" disabled={busy} className="w-full">
            {busy ? "Creating reset link…" : "Send reset link"}
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}
