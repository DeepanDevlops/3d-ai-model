"use client";

import Link from "next/link";
import { useState } from "react";

import { api } from "@/lib/api";

export function VerifyEmail({ token }: { token: string }) {
  const [state, setState] = useState<"idle" | "busy" | "done" | "failed">("idle");
  const [message, setMessage] = useState("");

  // Verification happens on an explicit click, not on page load, so link scanners in mail
  // clients cannot consume the token.
  async function verify() {
    setState("busy");
    const result = await api("/api/v1/auth/verify-email", { method: "POST", body: { token } });
    if (result.ok) {
      setState("done");
    } else {
      setState("failed");
      setMessage(result.error.message);
    }
  }

  return (
    <main>
      <h1>Verify your email</h1>
      {state === "done" ? (
        <p role="status">
          Email verified. <Link href="/login">Sign in</Link>.
        </p>
      ) : (
        <button type="button" onClick={verify} disabled={!token || state === "busy"}>
          Verify email address
        </button>
      )}
      {state === "failed" && <p role="alert">{message}</p>}
    </main>
  );
}
