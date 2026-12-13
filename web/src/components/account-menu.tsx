import { LogInIcon, UserIcon } from "lucide-react";
import { type FC, type FormEvent, useState } from "react";
import type { Account, AccountActions } from "@/account";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";

const PRIVACY = (
  <>
    We keep your email address and your conversations, with personal details removed, until
    30 days after you last use them. You can delete your account at any time.{" "}
    <a href="/privacy.html" target="_blank" rel="noreferrer" className="underline">
      Privacy
    </a>
  </>
);

/** Sign in, or the signed-in user's account actions. Nothing while sign-in is unavailable. */
export const AccountMenu: FC<{ account: Account }> = ({ account }) => {
  const [open, setOpen] = useState(false);
  if (account.status === "unavailable" || account.status === "loading") return null;

  const signedIn = account.status === "signed-in";
  return (
    <>
      <Button
        variant="ghost"
        size={signedIn ? "icon" : "sm"}
        aria-label={signedIn ? "Account" : "Sign in"}
        title={signedIn ? account.email : "Sign in"}
        onClick={() => setOpen(true)}
      >
        {signedIn ? <UserIcon /> : <>
          <LogInIcon />
          Sign in
        </>}
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          {signedIn ? (
            <SignedIn email={account.email} actions={account.actions} />
          ) : (
            <SignIn actions={account.actions} />
          )}
        </DialogContent>
      </Dialog>
    </>
  );
};

const SignIn: FC<{ actions: AccountActions }> = ({ actions }) => {
  const [email, setEmail] = useState("");
  const [state, setState] = useState<"idle" | "busy" | "sent">("idle");
  const [error, setError] = useState<string | null>(null);

  const run = async (action: () => Promise<void>, done: "idle" | "sent") => {
    setState("busy");
    setError(null);
    try {
      await action();
      setState(done);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong. Please try again.");
      setState("idle");
    }
  };
  const sendLink = (event: FormEvent) => {
    event.preventDefault();
    run(() => actions.emailLink(email.trim()), "sent");
  };

  return (
    <>
      <DialogHeader>
        <DialogTitle>Sign in</DialogTitle>
        <DialogDescription>
          Optional. Signing in keeps your conversations on any device. {PRIVACY}
        </DialogDescription>
      </DialogHeader>
      {state === "sent" ? (
        <p role="status">
          Check your email for a sign-in link. It opens this site signed in.
        </p>
      ) : (
        <div className="flex flex-col gap-3">
          <Button
            variant="outline"
            disabled={state === "busy"}
            onClick={() => run(actions.google, "idle")}
          >
            Continue with Google
          </Button>
          <p className="text-muted-foreground text-center text-xs">or</p>
          <form className="flex flex-col gap-2" onSubmit={sendLink}>
            <Input
              type="email"
              required
              autoComplete="email"
              placeholder="you@example.com"
              aria-label="Email address"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
            <Button type="submit" disabled={state === "busy" || !email.trim()}>
              Email me a sign-in link
            </Button>
          </form>
        </div>
      )}
      {error && (
        <p role="alert" className="text-destructive">
          {error}
        </p>
      )}
    </>
  );
};

const SignedIn: FC<{ email: string; actions: AccountActions }> = ({ email, actions }) => {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const remove = async () => {
    if (!confirm("Delete your account and all your saved conversations? This can't be undone.")) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await actions.deleteAccount();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not delete your account.");
      setBusy(false);
    }
  };

  return (
    <>
      <DialogHeader>
        <DialogTitle>Your account</DialogTitle>
        <DialogDescription>
          Signed in as <strong className="text-foreground">{email}</strong>. {PRIVACY}
        </DialogDescription>
      </DialogHeader>
      <div className="flex flex-col gap-2">
        <Button variant="outline" disabled={busy} onClick={actions.signOut}>
          Sign out
        </Button>
        <Button variant="destructive" disabled={busy} onClick={remove}>
          Delete account
        </Button>
      </div>
      {error && (
        <p role="alert" className="text-destructive">
          {error}
        </p>
      )}
    </>
  );
};
