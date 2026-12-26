import type { Metadata } from "next";

import AuthForm from "@/components/auth/AuthForm";
import AuthScreen from "@/components/auth/AuthScreen";

export const metadata: Metadata = { title: "Log in · Rocetri" };

export default function LoginPage() {
  return (
    <AuthScreen title="Welcome back" switchText="New to Rocetri?" switchHref="/signup" switchLabel="Sign up">
      <AuthForm mode="login" />
    </AuthScreen>
  );
}
