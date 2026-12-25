"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { Button, Field, Problem } from "./ui";

export function Auth({ setup, onDone }: { setup: boolean; onDone: () => void }) {
  const [username, setU] = useState(""), [password, setP] = useState(""), [error, setE] = useState(""), [busy, setB] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setB(true); setE("");
    try { await api(setup ? "/auth/setup" : "/auth/login", "POST", { username, password }); onDone(); } catch (x) { setE((x as Error).message); }
    setB(false);
  };
  return (
    <main className="grid min-h-full place-items-center p-4">
      <form onSubmit={submit} className="w-full max-w-sm space-y-4 rounded-sm border border-line bg-panel p-6">
        <div><h1 className="text-2xl font-bold text-act">QuantVolt</h1><p className="mt-1 text-dim">{setup ? "Create the owner account for this computer. It is stored here and nowhere else." : "Sign in to your terminal."}</p></div>
        <Field label="Username">{(id) => <input id={id} className="field" autoComplete="username" required minLength={3} value={username} onChange={(e) => setU(e.target.value)} />}</Field>
        <Field label="Password" hint={setup ? "At least 10 characters. Do not reuse your Groww password." : undefined}>{(id) => <input id={id} className="field" type="password" autoComplete={setup ? "new-password" : "current-password"} required minLength={10} value={password} onChange={(e) => setP(e.target.value)} />}</Field>
        <Problem>{error}</Problem>
        <Button type="submit" kind="main" disabled={busy} className="w-full">{setup ? "Create account" : "Sign in"}</Button>
      </form>
    </main>
  );
}
