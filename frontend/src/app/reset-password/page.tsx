import { Suspense } from "react";

import { AuthLayout } from "@/components/layouts/auth-layout";
import { Skeleton } from "@/components/ui/skeleton";
import { ResetPasswordForm } from "./reset-password-form";

export default function ResetPasswordPage() {
  return (
    <AuthLayout
      title="Choose a new password"
      description="The link is single use and expires one hour after it was created."
    >
      <Suspense fallback={<Skeleton className="h-40 w-full rounded-lg" />}>
        <ResetPasswordForm />
      </Suspense>
    </AuthLayout>
  );
}
