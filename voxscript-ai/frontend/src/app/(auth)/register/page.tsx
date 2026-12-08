import type { Metadata } from "next";

import {
  AuthCard,
  AuthFooterLink,
} from "@/components/auth/AuthCard";
import { RegisterForm } from "@/components/auth/RegisterForm";

export const metadata: Metadata = {
  title: "Create account",
};

export default function RegisterPage() {
  return (
    <AuthCard
      title="Create your account"
      subtitle="Free to start. No credit card required."
      footer={
        <AuthFooterLink
          question="Already have an account?"
          href="/login"
          linkText="Sign in"
        />
      }
    >
      <RegisterForm />
    </AuthCard>
  );
}
