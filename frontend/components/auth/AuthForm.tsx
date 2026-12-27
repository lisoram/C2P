"use client";

/**
 * The fields and button of Log in and Sign up. Errors show under their field; errors that
 * belong to no field (wrong email or password, too many tries, no backend) above the button.
 *
 * Password managers: real <form>, `name` and `autocomplete` on every field, values read
 * from the form on submit (so autofill counts). method="post" keeps the password out of
 * the address if the form is sent before the page's script has loaded.
 */

import { useRouter } from "next/navigation";
import { useState } from "react";

import Callout from "@/components/ui/Callout";
import { ui } from "@/components/ui/design";
import { ErrorIcon } from "@/components/ui/icons";
import { logIn, signUp } from "@/lib/api/auth";
import { ApiError } from "@/lib/api/request";
import { safeReturnAddress } from "@/lib/returnAddress";

type Field = "name" | "email" | "password";
type Errors = Partial<Record<Field | "form", string>>;

// the backend's limits (backend/app/schemas/auth.py); it checks them again
const NAME_MAX = 50;
const PASSWORD_MIN = 8;
const PASSWORD_MAX = 128;

const LABEL: Record<Field, string> = { name: "Name", email: "Email", password: "Password" };
const BAD_EMAIL = "Enter a valid email address.";

function check(mode: "login" | "signup", values: Record<Field, string>): Errors {
  const errors: Errors = {};
  const name = values.name.trim();
  if (mode === "signup" && !name) errors.name = "Enter your name.";
  else if (mode === "signup" && name.length > NAME_MAX) errors.name = `Use at most ${NAME_MAX} characters.`;

  if (!values.email) errors.email = "Enter your email.";
  else if (!/^[^\s@]+@[^\s@]+$/.test(values.email)) errors.email = BAD_EMAIL;

  const length = [...values.password].length; // characters, as the backend counts them
  if (!length) errors.password = "Enter your password.";
  else if (mode === "signup" && length < PASSWORD_MIN) errors.password = `Use at least ${PASSWORD_MIN} characters.`;
  else if (length > PASSWORD_MAX) errors.password = `Use at most ${PASSWORD_MAX} characters.`;
  return errors;
}

/** Where the backend's answer belongs. */
function fromServer(e: unknown): Errors {
  if (!(e instanceof ApiError)) return { form: "Something went wrong. Please try again." };
  if (e.code === "EMAIL_TAKEN" || e.code === "SIGNUP_NOT_ALLOWED") return { email: e.message };
  if (e.code === "VALIDATION_ERROR") {
    const errors: Errors = {};
    for (const issue of (e.details.errors as { loc?: unknown[] }[] | undefined) ?? []) {
      const field = issue.loc?.[1];
      if (field === "email") errors.email = BAD_EMAIL;
      else if (field === "name") errors.name = "That name can't be used.";
      else if (field === "password") errors.password = "That password can't be used.";
    }
    return Object.keys(errors).length ? errors : { form: e.message };
  }
  return { form: e.message };
}

export default function AuthForm({ mode }: { mode: "login" | "signup" }) {
  const router = useRouter();
  const [errors, setErrors] = useState<Errors>({});
  const [busy, setBusy] = useState(false);
  const signup = mode === "signup";
  const fields: Field[] = signup ? ["name", "email", "password"] : ["email", "password"];

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = event.currentTarget;
    const data = new FormData(form);
    const values = {
      name: String(data.get("name") ?? ""),
      email: String(data.get("email") ?? "").trim(),
      password: String(data.get("password") ?? ""),
    };
    const show = (found: Errors) => {
      setErrors(found);
      const first = fields.find((f) => found[f]);
      if (first) (form.elements.namedItem(first) as HTMLInputElement).focus();
    };

    const found = check(mode, values);
    if (Object.keys(found).length) return show(found);
    setErrors({});
    setBusy(true);
    try {
      if (signup) await signUp(values.name.trim(), values.email, values.password);
      else await logIn(values.email, values.password);
      router.replace(safeReturnAddress(new URLSearchParams(window.location.search).get("next")));
    } catch (e) {
      setBusy(false);
      show(fromServer(e));
    }
  }

  const input = (field: Field, type: string, autoComplete: string, placeholder: string) => (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={field} className={ui.label}>
        {LABEL[field]}
      </label>
      <input
        id={field}
        name={field}
        type={type}
        autoComplete={autoComplete}
        placeholder={placeholder}
        autoFocus={field === fields[0]}
        aria-invalid={errors[field] ? true : undefined}
        aria-describedby={errors[field] ? `${field}-error` : undefined}
        onChange={() => errors[field] && setErrors((old) => ({ ...old, [field]: undefined }))}
        className={`${ui.input} w-full !px-3.5 !py-[13px] autofill:shadow-[inset_0_0_0_100px_theme(colors.canvas)] autofill:[-webkit-text-fill-color:theme(colors.ink)] ${errors[field] ? "!border-error" : ""}`}
      />
      {errors[field] && (
        <p id={`${field}-error`} role="alert" className="flex items-start gap-1.5 text-[13px] text-error">
          <ErrorIcon className="mt-0.5" />
          {errors[field]}
        </p>
      )}
    </div>
  );

  return (
    <form method="post" noValidate onSubmit={submit} className="flex flex-col gap-[18px]">
      {signup && input("name", "text", "name", "Your name")}
      {input("email", "email", "username", "you@example.com")}
      {input(
        "password",
        "password",
        signup ? "new-password" : "current-password",
        signup ? "At least 8 characters" : "Your password",
      )}
      {errors.form && <Callout tone="error">{errors.form}</Callout>}
      <button type="submit" disabled={busy} aria-busy={busy} className={`${ui.primary} w-full`}>
        {busy && (
          <span className="size-3.5 animate-spin rounded-full border-2 border-current border-t-transparent motion-reduce:hidden" aria-hidden />
        )}
        {signup ? (busy ? "Signing up…" : "Sign up") : busy ? "Logging in…" : "Log in"}
      </button>
    </form>
  );
}
