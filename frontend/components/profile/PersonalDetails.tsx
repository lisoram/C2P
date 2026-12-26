"use client";

/**
 * Profile's "Personal details": name, email, company or workshop. Only what was changed is
 * sent, so saving here does not undo a change made in another tab. A new email (the login)
 * also asks for the current password.
 */

import { useState } from "react";

import { useSession, useSetUser } from "@/components/auth/Session";
import Callout from "@/components/ui/Callout";
import { ui } from "@/components/ui/design";
import { ErrorIcon } from "@/components/ui/icons";
import { updateMe, type AccountChanges, type User } from "@/lib/api/auth";
import { ApiError } from "@/lib/api/request";

// the backend's limits (backend/app/schemas/auth.py); it checks them again
const NAME_MAX = 50;
const COMPANY_MAX = 100;
const PASSWORD_MAX = 128;

type Field = "name" | "email" | "company" | "password";
type Errors = Partial<Record<Field | "form", string>>;

/** Where the backend's answer belongs. */
function fromServer(e: unknown): Errors {
  if (!(e instanceof ApiError)) return { form: "Something went wrong. Please try again." };
  if (e.code === "EMAIL_TAKEN" || e.code === "SIGNUP_NOT_ALLOWED") return { email: e.message };
  if (e.code === "WRONG_PASSWORD" || e.code === "PASSWORD_REQUIRED") return { password: e.message };
  if (e.code === "VALIDATION_ERROR") {
    const errors: Errors = {};
    for (const issue of (e.details.errors as { loc?: unknown[] }[] | undefined) ?? []) {
      const field = issue.loc?.[1];
      if (field === "email") errors.email = "Enter a valid email address.";
      else if (field === "name") errors.name = "That name can't be used.";
      else if (field === "company") errors.company = "That can't be used.";
      else if (field === "current_password") errors.password = "That password can't be used.";
    }
    return Object.keys(errors).length ? errors : { form: e.message };
  }
  return { form: e.message };
}

export default function PersonalDetails() {
  const user = useSession();
  return (
    <section className={`${ui.card} space-y-3.5 p-5`} aria-labelledby="personal-details">
      <h2 id="personal-details" className={ui.cardTitle}>
        Personal details
      </h2>
      {user === "unknown" ? (
        <Callout tone="error">Your details can&apos;t be loaded. Is the backend running?</Callout>
      ) : user ? (
        <Form key={user.id} user={user} />
      ) : (
        <p className="text-sm text-muted">Loading…</p>
      )}
    </section>
  );
}

function Form({ user }: { user: User }) {
  const setUser = useSetUser();
  const [name, setName] = useState(user.name);
  const [email, setEmail] = useState(user.email);
  const [company, setCompany] = useState(user.company ?? "");
  const [password, setPassword] = useState("");
  const [errors, setErrors] = useState<Errors>({});
  const [done, setDone] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // the capitals of an email are not part of the login
  const newLogin = email.trim().toLowerCase() !== user.email.toLowerCase();

  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (busy) return;
    setDone(null);
    const changes: AccountChanges = {};
    if (name.trim() !== user.name) changes.name = name.trim();
    if (email.trim() !== user.email) changes.email = email.trim();
    if (company.trim() !== (user.company ?? "")) changes.company = company.trim();

    const found: Errors = {};
    if (!name.trim()) found.name = "Enter your name.";
    if (!/^[^\s@]+@[^\s@]+$/.test(email.trim())) found.email = "Enter a valid email address.";
    if (newLogin && !password) found.password = "Type your current password to change your email.";
    setErrors(found);
    if (Object.keys(found).length) return;
    if (!Object.keys(changes).length) return setDone("Nothing has changed.");
    if (newLogin) changes.current_password = password;

    setBusy(true);
    try {
      const saved = await updateMe(changes);
      setUser(saved);
      setName(saved.name);
      setEmail(saved.email);
      setCompany(saved.company ?? "");
      setPassword("");
      setDone(
        newLogin
          ? `Saved. Log in with ${saved.email} from now on. Your other sessions were logged out.`
          : "Saved.",
      );
    } catch (e) {
      setErrors(fromServer(e));
    } finally {
      setBusy(false);
    }
  }

  const input = (
    field: Field,
    label: string,
    value: string,
    set: (v: string) => void,
    props: React.InputHTMLAttributes<HTMLInputElement>,
  ) => (
    <div className="flex min-w-0 flex-col gap-1.5">
      <label htmlFor={`profile-${field}`} className={ui.label}>
        {label}
      </label>
      <input
        {...props}
        id={`profile-${field}`}
        value={value}
        aria-invalid={errors[field] ? true : undefined}
        aria-describedby={errors[field] ? `profile-${field}-error` : undefined}
        onChange={(e) => {
          set(e.target.value);
          setDone(null);
          if (errors[field]) setErrors((old) => ({ ...old, [field]: undefined }));
        }}
        className={`${ui.input} w-full !px-3.5 !py-[13px] ${errors[field] ? "!border-error" : ""}`}
      />
      {errors[field] && (
        <p id={`profile-${field}-error`} role="alert" className="flex items-start gap-1.5 text-[13px] text-error">
          <ErrorIcon className="mt-0.5" />
          {errors[field]}
        </p>
      )}
    </div>
  );

  return (
    <form noValidate onSubmit={save} className="space-y-3.5">
      <div className="grid items-start gap-3.5 md:grid-cols-3">
        {input("name", "Name", name, setName, { autoComplete: "name", maxLength: NAME_MAX, placeholder: "Your name" })}
        {input("email", "Email", email, setEmail, { type: "email", autoComplete: "email", placeholder: "you@example.com" })}
        {input("company", "Company or workshop", company, setCompany, {
          autoComplete: "organization",
          maxLength: COMPANY_MAX,
          placeholder: "Where you work",
        })}
      </div>
      {newLogin && (
        <div className="max-w-sm space-y-1.5 animate-fade-in">
          {input("password", "Current password", password, setPassword, {
            type: "password",
            autoComplete: "current-password",
            maxLength: PASSWORD_MAX,
          })}
          <p className="text-[13px] text-muted">
            Needed because your email is your login. Your other sessions will be logged out.
          </p>
        </div>
      )}
      {errors.form && <Callout tone="error">{errors.form}</Callout>}
      {done && <Callout tone="ok" label="">{done}</Callout>}
      <button type="submit" disabled={busy} aria-busy={busy} className={ui.secondary}>
        {busy ? "Saving…" : "Save details"}
      </button>
    </form>
  );
}
