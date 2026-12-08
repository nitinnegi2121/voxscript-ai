import type { Metadata } from "next";

import {
  AuthCard,
  AuthFooterLink,
} from "@/components/auth/AuthCard";
import { LoginForm } from "@/components/auth/LoginForm";

export const metadata: Metadata = {
  title: "Sign in",
};

export default function LoginPage() {
  return (
    <AuthCard
      title="Welcome back"
      subtitle="Sign in to start a new transcription session."
      footer={
        <AuthFooterLink
          question="New to VoxScript?"
          href="/register"
          linkText="Create an account"
        />
      }
    >
      <LoginForm />
    </AuthCard>
  );
}
