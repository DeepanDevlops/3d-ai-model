"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { api } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setMessage(null);
    const result = await api(`/api/v1/auth/${mode}`, { method: "POST", body: { email, password } });
    setBusy(false);
    if (!result.ok) {
      setMessage(result.error.message);
    } else if (mode === "register") {
      setMessage("Check your email for a verification link, then sign in.");
      setMode("login");
    } else {
      router.push("/projects");
    }
  }

  return (
    <main>
      <h1>{mode === "login" ? "Sign in" : "Create an account"}</h1>
      <form onSubmit={submit}>
        <p>
          <label>
            Email <input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
          </label>
        </p>
        <p>
          <label>
            Password{" "}
            <input
              type="password"
              required
              minLength={mode === "register" ? 12 : 1}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete={mode === "login" ? "current-password" : "new-password"}
            />
          </label>
        </p>
        <button type="submit" disabled={busy}>
          {mode === "login" ? "Sign in" : "Register"}
        </button>{" "}
        <button type="button" onClick={() => setMode(mode === "login" ? "register" : "login")}>
          {mode === "login" ? "I need an account" : "I already have an account"}
        </button>
      </form>
      {message && <p role="status">{message}</p>}
    </main>
  );
}
