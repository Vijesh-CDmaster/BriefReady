"use client";

import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { api, type ClientInvitation } from "@/lib/api";

export default function ClientAccessPanel({ projectId }: { projectId: string }) {
  const [invitations, setInvitations] = useState<ClientInvitation[]>([]);
  const [recipientEmail, setRecipientEmail] = useState("");
  const [expiresInDays, setExpiresInDays] = useState("14");
  const [createdLink, setCreatedLink] = useState("");
  const [createdInvitationId, setCreatedInvitationId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setInvitations((await api.listClientInvitations(projectId)).items);
    } catch (cause) {
      const message = cause instanceof Error ? cause.message : "Could not load invitations.";
      setError(message);
      toast.error(message);
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    // The fetch helper updates loading and error state when it resolves.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);

  const create = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const invitation = await api.createClientInvitation(projectId, {
        recipient_email: recipientEmail.trim() || null,
        expires_in_days: Number(expiresInDays),
      });
      setCreatedInvitationId(invitation.id);
      setCreatedLink(`${window.location.origin}/client/${encodeURIComponent(invitation.token)}`);
      setRecipientEmail("");
      await load();
      toast.success("Client invitation link created.");
    } catch (cause) {
      const message = cause instanceof Error ? cause.message : "Could not create an invitation.";
      setError(message);
      toast.error(message);
    } finally {
      setBusy(false);
    }
  };

  const copyLink = async () => {
    try {
      await navigator.clipboard.writeText(createdLink);
      toast.success("Invitation link copied.");
    } catch {
      toast.error("Clipboard access failed. Select and copy the link manually.");
    }
  };

  const revoke = async (invitation: ClientInvitation) => {
    setBusy(true);
    try {
      await api.revokeClientInvitation(projectId, invitation.id);
      if (createdInvitationId === invitation.id) {
        setCreatedLink("");
        setCreatedInvitationId(null);
      }
      await load();
      toast.success("Invitation revoked.");
    } catch (cause) {
      toast.error(cause instanceof Error ? cause.message : "Could not revoke the invitation.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div>
        <h1 className="font-heading text-3xl font-semibold">Client access</h1>
        <p className="mt-2 text-sm text-muted-foreground">
          Create a limited link for clients to answer submitted clarification questions
          or send the project team a message.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Create an invitation link</CardTitle>
          <CardDescription>
            Delivery email is not configured. Copy the generated link and share it
            yourself. Anyone holding the link can access this project&apos;s client
            portal until it expires or is revoked.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <form onSubmit={create} className="grid gap-4 sm:grid-cols-[1fr_150px_auto] sm:items-end">
            <div className="space-y-1.5">
              <Label htmlFor="client-email">Recipient email (reference only)</Label>
              <Input
                id="client-email"
                type="email"
                autoComplete="email"
                value={recipientEmail}
                onChange={(event) => setRecipientEmail(event.target.value)}
                maxLength={254}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="client-invite-expiry">Link expires in</Label>
              <select
                id="client-invite-expiry"
                className="h-9 w-full rounded-lg border border-input bg-background px-2 text-sm"
                value={expiresInDays}
                onChange={(event) => setExpiresInDays(event.target.value)}
              >
                <option value="1">1 day</option>
                <option value="7">7 days</option>
                <option value="14">14 days</option>
                <option value="30">30 days</option>
              </select>
            </div>
            <Button type="submit" disabled={busy}>
              {busy ? "Creating…" : "Create link"}
            </Button>
          </form>

          {createdLink ? (
            <div className="space-y-2 rounded-lg border border-border bg-muted/30 p-3">
              <Label htmlFor="created-client-link">New invitation link</Label>
              <div className="flex flex-col gap-2 sm:flex-row">
                <Input
                  id="created-client-link"
                  value={createdLink}
                  readOnly
                  onFocus={(event) => event.currentTarget.select()}
                  className="font-mono text-xs"
                />
                <Button type="button" variant="outline" onClick={() => void copyLink()}>
                  Copy link
                </Button>
              </div>
              <p className="text-xs text-muted-foreground">
                This secret link is shown only once. If it is lost, revoke it and
                create a replacement.
              </p>
            </div>
          ) : null}
          {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between gap-3">
          <div>
            <CardTitle className="text-base">Invitation history</CardTitle>
            <CardDescription>Links are project-scoped and can be revoked at any time.</CardDescription>
          </div>
          <Button type="button" size="sm" variant="outline" onClick={() => void load()} disabled={loading}>
            Refresh
          </Button>
        </CardHeader>
        <CardContent className="space-y-3">
          {loading ? <Skeleton className="h-20 w-full" /> : null}
          {!loading && invitations.length === 0 ? (
            <p className="text-sm text-muted-foreground">No client invitations yet.</p>
          ) : null}
          {!loading
            ? invitations.map((invitation) => (
                <div
                  key={invitation.id}
                  className="flex flex-col gap-3 rounded-lg border border-border p-3 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-medium">
                        {invitation.recipient_email ?? "Client link"}
                      </span>
                      <Badge variant={invitation.status === "active" ? "secondary" : "outline"}>
                        {invitation.status}
                      </Badge>
                    </div>
                    <p className="text-xs text-muted-foreground">
                      Expires {new Date(invitation.expires_at).toLocaleString()}
                    </p>
                  </div>
                  {invitation.status === "active" ? (
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={busy}
                      onClick={() => void revoke(invitation)}
                    >
                      Revoke
                    </Button>
                  ) : null}
                </div>
              ))
            : null}
        </CardContent>
      </Card>
    </div>
  );
}
