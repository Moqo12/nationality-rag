import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import { useEffect, useMemo, useState } from "react";
import { deleteAccount, setAccessTokenSource, type AuthConfig } from "./api";

export type Account =
  | { status: "unavailable" } // the server doesn't offer sign-in
  | { status: "loading" }
  | { status: "signed-out"; actions: AccountActions }
  | { status: "signed-in"; userId: string; email: string; actions: AccountActions };

export type AccountActions = {
  emailLink(email: string): Promise<void>;
  google(): Promise<void>;
  signOut(): Promise<void>;
  deleteAccount(): Promise<void>;
};

/**
 * Signs in with Supabase Auth, which keeps the session in this browser and refreshes it.
 * `config` is undefined until the server's settings have loaded, and null when the server
 * doesn't offer sign-in.
 */
export function useAccount(config: AuthConfig | undefined): Account {
  const supabase = useMemo<SupabaseClient | null>(
    () => (config ? createClient(config.url, config.publishable_key) : null),
    [config],
  );
  const [user, setUser] = useState<{ id: string; email: string } | null | undefined>(undefined);

  useEffect(() => {
    if (!supabase) return;
    // Each request asks for the token, so it is refreshed when it has expired.
    setAccessTokenSource(async () => {
      const { data } = await supabase.auth.getSession();
      return data.session?.access_token ?? null;
    });
    // Also fires once at the start, with the session restored from storage or from a
    // sign-in link that has just been opened.
    const { data } = supabase.auth.onAuthStateChange((_event, session) => {
      const next = session ? { id: session.user.id, email: session.user.email ?? "" } : null;
      setUser((current) => (current?.id === next?.id && current !== undefined ? current : next));
    });
    return () => {
      data.subscription.unsubscribe();
      setAccessTokenSource(async () => null);
    };
  }, [supabase]);

  const actions = useMemo<AccountActions | null>(() => {
    if (!supabase) return null;
    const redirectTo = window.location.origin;
    return {
      async emailLink(email) {
        const { error } = await supabase.auth.signInWithOtp({
          email,
          options: { emailRedirectTo: redirectTo },
        });
        if (error) throw new Error(error.message);
      },
      async google() {
        const { error } = await supabase.auth.signInWithOAuth({
          provider: "google",
          options: { redirectTo },
        });
        if (error) throw new Error(error.message);
      },
      async signOut() {
        // Ends the session everywhere. If Supabase can't be reached, Supabase keeps the
        // session, so sign out of this browser at least.
        const { error } = await supabase.auth.signOut();
        if (error) await supabase.auth.signOut({ scope: "local" });
      },
      async deleteAccount() {
        await deleteAccount();
        // The account no longer exists, so only the session in this browser needs clearing.
        await supabase.auth.signOut({ scope: "local" });
      },
    };
  }, [supabase]);

  if (config === null) return { status: "unavailable" };
  if (!actions || user === undefined) return { status: "loading" };
  if (user === null) return { status: "signed-out", actions };
  return { status: "signed-in", userId: user.id, email: user.email, actions };
}
