"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Auth } from "@/components/Auth";
import { Shell } from "@/components/Shell";

type Me = { needs_setup: boolean; user: { username: string; role: string } | null };

export default function Page() {
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState("");
  const load = () => api<Me>("/auth/me").then((m) => { setMe(m); setError(""); }).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);
  if (error) return <main className="grid h-full place-items-center p-6 text-center"><div><p className="mb-3">The terminal's server is not answering. Start it, then try again.</p><button className="rounded-sm border border-line px-3 py-1.5" onClick={load}>Try again</button></div></main>;
  if (!me) return null;
  return me.user ? <Shell username={me.user.username} onSignOut={load} /> : <Auth setup={me.needs_setup} onDone={load} />;
}
