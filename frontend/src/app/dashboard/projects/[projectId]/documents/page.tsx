"use client";

import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

import { api, type Source } from "@/lib/api";

export default function DocumentsPage() {
  const params = useParams<{ projectId: string }>();
  const projectId = params.projectId;
  const [sources, setSources] = useState<Source[]>([]);
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.listSources(projectId);
      setSources(res.items ?? []);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not load sources");
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);

  const handleUpload = async (file: File) => {
    setUploading(true);
    try {
      await api.uploadSource(projectId, file);
      toast.success("Uploaded");
      await load();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Upload failed");
    } finally {
      setUploading(false);
      if (fileInput.current) fileInput.current.value = "";
    }
  };

  const handleDelete = async (source: Source) => {
    if (!confirm(`Delete file ${source.file_name ?? source.id}?`)) return;
    try {
      await api.deleteSourceFile(projectId, source.id);
      toast.success("File deleted");
      await load();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Delete failed");
    }
  };

  return (
    <div className="space-y-4 p-4">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold">Documents</h1>
        <div className="flex items-center gap-2">
          <input
            ref={fileInput}
            type="file"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) void handleUpload(f);
            }}
          />
          <Button onClick={() => fileInput.current?.click()} disabled={uploading}>
            {uploading ? "Uploading…" : "Upload"}
          </Button>
        </div>
      </div>
      {loading ? <p className="text-sm text-muted-foreground">Loading…</p> : null}
      {sources.length === 0 && !loading ? (
        <p className="text-sm text-muted-foreground">No documents uploaded yet.</p>
      ) : null}
      <div className="space-y-3">
        {sources.map((s) => (
          <Card key={s.id}>
            <CardHeader>
              <CardTitle className="text-base">{s.file_name ?? s.id}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              <p className="text-xs text-muted-foreground">
                Type: {s.file_content_type ?? "text"} · Size: {s.file_size ?? s.raw_content.length} bytes · {new Date(s.received_at).toLocaleString()}
              </p>
              <p className="text-xs text-muted-foreground">
                Integrity: {s.file_sha256 ? "SHA-256 recorded" : "n/a"} · PII redacted: {s.pii_redacted ? "yes" : "no"}
              </p>
              <div className="flex gap-2 pt-1">
                {s.file_name ? (
                  <a
                    href={api.downloadSourceFileUrl(projectId, s.id)}
                    className="inline-flex h-8 items-center rounded-md border border-input bg-background px-3 text-sm font-medium hover:bg-accent"
                    target="_blank"
                    rel="noreferrer"
                  >
                    Download
                  </a>
                ) : null}
                <Button size="sm" variant="destructive" onClick={() => void handleDelete(s)}>
                  Delete file
                </Button>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}
