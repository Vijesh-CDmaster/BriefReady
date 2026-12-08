"use client";

import { useEffect, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { api, type ClientPortalData } from "@/lib/api";

export default function ClientPortal({ token }: { token: string }) {
  const [portal, setPortal] = useState<ClientPortalData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyQuestion, setBusyQuestion] = useState<string | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [message, setMessage] = useState("");
  const [sendingMessage, setSendingMessage] = useState(false);
  const [messageSent, setMessageSent] = useState(false);
  const [decisionReason, setDecisionReason] = useState("");
  const [submittingDecision, setSubmittingDecision] = useState(false);
  const [decisionSent, setDecisionSent] = useState<"approve" | "request_changes" | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      setPortal(await api.getClientPortal(token));
    } catch {
      setPortal(null);
      setError("This invitation is invalid, revoked, or expired. Contact your project team for a new link.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    // The fetch helper updates loading and error state when it resolves.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
    // The invitation token is immutable for this route instance.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  const submitAnswer = async (questionId: string, responseState: "answered" | "unknown") => {
    const text = answers[questionId] ?? "";
    if (responseState === "answered" && text.trim().length < 20) {
      toast.error("Please provide at least 20 characters, or choose “I don’t know yet”.");
      return;
    }
    setBusyQuestion(questionId);
    try {
      await api.respondToClientPortalQuestion(token, {
        question_id: questionId,
        text,
        response_state: responseState,
      });
      setAnswers((current) => {
        const next = { ...current };
        delete next[questionId];
        return next;
      });
      await load();
      toast.success("Your response was sent to the project team.");
    } catch (cause) {
      toast.error(cause instanceof Error ? cause.message : "Could not submit your response.");
    } finally {
      setBusyQuestion(null);
    }
  };

  const submitMessage = async (event: React.FormEvent) => {
    event.preventDefault();
    if (message.trim().length < 20) {
      toast.error("Please enter at least 20 characters.");
      return;
    }
    setSendingMessage(true);
    try {
      await api.sendClientPortalMessage(token, message.trim());
      setMessage("");
      setMessageSent(true);
      toast.success("Your message was sent to the project team.");
    } catch (cause) {
      toast.error(cause instanceof Error ? cause.message : "Could not send your message.");
    } finally {
      setSendingMessage(false);
    }
  };

  const submitBriefDecision = async (action: "approve" | "request_changes") => {
    const brief = portal?.brief_review;
    if (!brief) return;
    if (action === "request_changes" && decisionReason.trim().length < 10) {
      toast.error("Please describe the requested changes in at least 10 characters.");
      return;
    }
    setSubmittingDecision(true);
    try {
      await api.submitClientPortalBriefDecision(token, {
        brief_id: brief.brief_id,
        content_sha256: brief.content_sha256,
        action,
        reason: decisionReason.trim(),
      });
      setDecisionSent(action);
      toast.success(
        action === "approve"
          ? "Your brief review was recorded."
          : "Your change request was sent to the project team.",
      );
    } catch (cause) {
      toast.error(cause instanceof Error ? cause.message : "Could not record your brief review.");
    } finally {
      setSubmittingDecision(false);
    }
  };

  if (loading) {
    return (
      <main className="mx-auto w-full max-w-3xl space-y-4 px-5 py-12">
        <Skeleton className="h-10 w-64" />
        <Skeleton className="h-56 w-full rounded-xl" />
      </main>
    );
  }

  if (error || !portal) {
    return (
      <main className="mx-auto w-full max-w-2xl px-5 py-16">
        <Card>
          <CardHeader>
            <CardTitle>Client invitation unavailable</CardTitle>
            <CardDescription role="alert">{error ?? "The invitation could not be loaded."}</CardDescription>
          </CardHeader>
        </Card>
      </main>
    );
  }

  return (
    <main className="mx-auto w-full max-w-3xl space-y-6 px-5 py-10 sm:py-14">
      <header className="space-y-2">
        <p className="text-sm font-medium text-muted-foreground">BriefReady · Client portal</p>
        <h1 className="font-heading text-3xl font-semibold">{portal.project_name}</h1>
        {portal.client_label ? <p className="text-sm text-muted-foreground">{portal.client_label}</p> : null}
        <p className="text-sm text-muted-foreground">
          Answer the questions below or send a message to the project team. Your
          responses are saved as project evidence.
        </p>
      </header>

      {portal.brief_review ? (
        <section aria-labelledby="brief-review-heading" className="space-y-4">
          <h2 id="brief-review-heading" className="font-heading text-xl font-semibold">
            Review the project brief
          </h2>
          <Card>
            <CardHeader>
              <CardTitle>{portal.brief_review.title}</CardTitle>
              <CardDescription>
                Review the scope below and approve this version or request changes.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-5">
              {portal.brief_review.sections.map((section) => (
                <section key={section.title} className="space-y-2">
                  <h3 className="text-sm font-semibold">{section.title}</h3>
                  <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
                    {section.items.map((item, index) => <li key={`${section.title}-${index}`}>{item}</li>)}
                  </ul>
                </section>
              ))}
              {decisionSent ? (
                <p role="status" className="text-sm text-muted-foreground">
                  {decisionSent === "approve"
                    ? "Your review was recorded for this brief version."
                    : "Your requested changes were recorded for this brief version."}
                </p>
              ) : (
                <div className="space-y-3 border-t pt-4">
                  <Textarea
                    aria-label="Review notes"
                    rows={3}
                    maxLength={2000}
                    value={decisionReason}
                    onChange={(event) => setDecisionReason(event.target.value)}
                    placeholder="Optional approval note, or describe requested changes…"
                  />
                  <div className="flex flex-wrap gap-2">
                    <Button
                      type="button"
                      disabled={submittingDecision}
                      onClick={() => void submitBriefDecision("approve")}
                    >
                      {submittingDecision ? "Sending…" : "Approve this version"}
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      disabled={submittingDecision || decisionReason.trim().length < 10}
                      onClick={() => void submitBriefDecision("request_changes")}
                    >
                      Request changes
                    </Button>
                  </div>
                  <p className="text-xs text-muted-foreground">
                    This records a review against this private link. It does not verify your identity
                    or constitute a legal agreement.
                  </p>
                </div>
              )}
            </CardContent>
          </Card>
        </section>
      ) : null}

      <section aria-labelledby="questions-heading" className="space-y-4">
        <h2 id="questions-heading" className="font-heading text-xl font-semibold">
          Questions for you
        </h2>
        {portal.questions.length === 0 ? (
          <Card>
            <CardContent className="py-5 text-sm text-muted-foreground">
              There are no unanswered questions at this time. You can still send the
              project team a message below.
            </CardContent>
          </Card>
        ) : null}
        {portal.questions.map((question) => (
          <Card key={question.id}>
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <CardTitle className="text-base">{question.question}</CardTitle>
                <span className="rounded-full border px-2 py-0.5 text-xs capitalize text-muted-foreground">
                  {question.priority} priority
                </span>
              </div>
              {question.why_clarification ? (
                <CardDescription>{question.why_clarification}</CardDescription>
              ) : null}
              {question.impact_if_unanswered ? (
                <p className="text-xs text-muted-foreground">
                  If unanswered: {question.impact_if_unanswered}
                </p>
              ) : null}
              {question.suggested_format ? (
                <p className="text-xs text-muted-foreground">
                  Suggested format: {question.suggested_format}
                </p>
              ) : null}
              {question.answer_options.length > 0 ? (
                <p className="text-xs text-muted-foreground">
                  Options: {question.answer_options.join(" · ")}
                </p>
              ) : null}
            </CardHeader>
            <CardContent className="space-y-3">
              <Textarea
                aria-label={`Answer: ${question.question}`}
                rows={4}
                maxLength={10000}
                value={answers[question.id] ?? ""}
                onChange={(event) =>
                  setAnswers((current) => ({ ...current, [question.id]: event.target.value }))
                }
                placeholder="Write your answer (at least 20 characters)…"
              />
              <div className="flex flex-wrap gap-2">
                <Button
                  type="button"
                  disabled={busyQuestion !== null}
                  onClick={() => void submitAnswer(question.id, "answered")}
                >
                  {busyQuestion === question.id ? "Sending…" : "Send answer"}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  disabled={busyQuestion !== null}
                  onClick={() => void submitAnswer(question.id, "unknown")}
                >
                  I don’t know yet
                </Button>
              </div>
            </CardContent>
          </Card>
        ))}
      </section>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Send another message</CardTitle>
          <CardDescription>
            Add context or share a change request. The project team will review it
            before updating the brief.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={submitMessage} className="space-y-3">
            <Textarea
              aria-label="Message to the project team"
              minLength={20}
              maxLength={10000}
              rows={5}
              value={message}
              onChange={(event) => {
                setMessage(event.target.value);
                setMessageSent(false);
              }}
              placeholder="Write a message for your project team…"
            />
            <div className="flex flex-wrap items-center justify-between gap-3">
              {messageSent ? (
                <p role="status" className="text-sm text-muted-foreground">Message received.</p>
              ) : (
                <p className="text-xs text-muted-foreground">At least 20 characters.</p>
              )}
              <Button type="submit" disabled={sendingMessage || message.trim().length < 20}>
                {sendingMessage ? "Sending…" : "Send message"}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      <p className="text-center text-xs text-muted-foreground">
        This invitation expires {new Date(portal.expires_at).toLocaleDateString()}.
        Do not forward this private link.
      </p>
    </main>
  );
}
