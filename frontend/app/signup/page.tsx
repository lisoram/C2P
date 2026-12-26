import type { Metadata } from "next";

import AuthForm from "@/components/auth/AuthForm";
import AuthScreen from "@/components/auth/AuthScreen";

export const metadata: Metadata = { title: "Sign up · Rocetri" };

export default function SignupPage() {
  return (
    <AuthScreen title="Create your account" switchText="Already have an account?" switchHref="/login" switchLabel="Log in">
      <AuthForm mode="signup" />
    </AuthScreen>
  );
}
