import { createLocalStorageAdapter } from "@assistant-ui/core/react";
import {
  type AssistantRuntime,
  AssistantRuntimeProvider,
  AuiProvider,
  Suggestions,
  useAui,
  useLocalRuntime,
  useRemoteThreadListRuntime,
} from "@assistant-ui/react";
import { MoonIcon, PanelLeftIcon, SunIcon, XIcon } from "lucide-react";
import { type FC, type ReactNode, StrictMode, useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import { AccountMenu } from "@/components/account-menu";
import { Thread } from "@/components/assistant-ui/elements/thread.aui";
import { ThreadList } from "@/components/assistant-ui/elements/thread-list.aui";
import { Button } from "@/components/ui/button";
import { TooltipProvider } from "@/components/ui/tooltip";
import { type Account, useAccount } from "./account";
import { getMeta, type Meta } from "./api";
import {
  accountChatAdapter,
  accountThreadListAdapter,
  chatAdapter,
  feedbackAdapter,
  titleFromFirstQuestion,
} from "./runtime";
import { applyTheme, currentTheme, type Theme } from "./theme";
import "./styles.css";

const SIDEBAR_KEY = "nationality-rag:sidebar";

const SUGGESTIONS = [
  {
    title: "Deprivation of citizenship",
    label: "When can someone lose British citizenship?",
    prompt: "When can someone be deprived of British citizenship?",
  },
  {
    title: "Naturalisation",
    label: "What are the requirements?",
    prompt: "What are the requirements for naturalisation as a British citizen?",
  },
  {
    title: "Spouses",
    label: "Can the spouse of a British citizen apply?",
    prompt: "Can the spouse of a British citizen apply for naturalisation?",
  },
];

// Signed out, the conversation list and messages are kept in this browser only.
const browserStorage = {
  getItem: async (key: string) => localStorage.getItem(key),
  setItem: async (key: string, value: string) => localStorage.setItem(key, value),
  removeItem: async (key: string) => localStorage.removeItem(key),
};
const threadListAdapter = createLocalStorageAdapter({
  storage: browserStorage,
  prefix: "nationality-rag:",
  titleGenerator: titleFromFirstQuestion,
});

function useGuestChatRuntime() {
  return useLocalRuntime(chatAdapter, { adapters: { feedback: feedbackAdapter } });
}

function useAccountChatRuntime() {
  return useLocalRuntime(accountChatAdapter, { adapters: { feedback: feedbackAdapter } });
}

/** Waits for the server's settings and any saved sign-in, then shows the matching chat. */
function Root() {
  const [meta, setMeta] = useState<Meta | null>(null);
  useEffect(() => {
    getMeta().then(setMeta, () => setMeta({ sources_last_checked: null, auth: null }));
  }, []);
  const account = useAccount(meta ? meta.auth : undefined);
  if (account.status === "loading") return null;

  const checked = meta?.sources_last_checked ?? null;
  // Keyed by user, so signing in or out starts a fresh runtime with the right history.
  return account.status === "signed-in" ? (
    <AccountChat key={account.userId} account={account} checked={checked} />
  ) : (
    <GuestChat key="guest" account={account} checked={checked} />
  );
}

type ChatProps = { account: Account; checked: string | null };

const GuestChat: FC<ChatProps> = (props) => {
  const runtime = useRemoteThreadListRuntime({
    runtimeHook: useGuestChatRuntime,
    adapter: threadListAdapter,
  });
  return <App runtime={runtime} {...props} />;
};

type SignedIn = Extract<Account, { status: "signed-in" }>;

const AccountChat: FC<{ account: SignedIn; checked: string | null }> = (props) => {
  const { userId } = props.account;
  const adapter = useMemo(() => accountThreadListAdapter(userId), [userId]);
  const runtime = useRemoteThreadListRuntime({ runtimeHook: useAccountChatRuntime, adapter });
  return <App runtime={runtime} {...props} />;
};

function App({ runtime, account, checked }: ChatProps & { runtime: AssistantRuntime }) {
  // On phones the sidebar slides over the chat and starts closed; on wider screens it sits
  // beside the chat and the choice to hide it is remembered.
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [sidebarShown, setSidebarShown] = useState(
    () => localStorage.getItem(SIDEBAR_KEY) !== "hidden",
  );
  const toggleSidebar = () => {
    if (matchMedia("(min-width: 768px)").matches) {
      localStorage.setItem(SIDEBAR_KEY, sidebarShown ? "hidden" : "shown");
      setSidebarShown(!sidebarShown);
    } else {
      setSidebarOpen(true);
    }
  };

  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <WithSuggestions>
        <TooltipProvider>
          <div className="flex h-dvh">
            {sidebarOpen && (
              <button
                type="button"
                aria-label="Close conversations"
                className="fixed inset-0 z-20 bg-black/40 md:hidden"
                onClick={() => setSidebarOpen(false)}
              />
            )}
            <aside
              aria-label="Conversations"
              className={`bg-background fixed inset-y-0 start-0 z-30 flex w-72 flex-col border-e p-3 transition-transform md:static md:translate-x-0 ${
                sidebarOpen ? "translate-x-0" : "-translate-x-full"
              } ${sidebarShown ? "" : "md:hidden"}`}
            >
              <div className="mb-2 flex items-center justify-between md:hidden">
                <span className="text-sm font-medium">Conversations</span>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label="Close conversations"
                  onClick={() => setSidebarOpen(false)}
                >
                  <XIcon />
                </Button>
              </div>
              <div className="min-h-0 flex-1 overflow-y-auto" onClick={closeOnPick(setSidebarOpen)}>
                <ThreadList />
              </div>
              <p className="text-muted-foreground mt-2 text-xs">
                {account.status === "signed-in"
                  ? "Saved to your account until 30 days after last use."
                  : "Saved in this browser only."}
              </p>
            </aside>

            <div className="flex min-w-0 flex-1 flex-col">
              <header className="border-b px-3 py-2 text-sm">
                <div className="flex items-center gap-2">
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label="Show or hide conversations"
                    title="Show or hide conversations"
                    onClick={toggleSidebar}
                  >
                    <PanelLeftIcon />
                  </Button>
                  <h1 className="mx-auto min-w-0 max-w-[50rem] flex-1 truncate font-semibold">
                    UK nationality law assistant
                  </h1>
                  <AccountMenu account={account} />
                  <ThemeToggle />
                </div>
              </header>
              <main className="min-h-0 flex-1">
                <Thread components={{ Welcome, Indicator }} />
              </main>
              <footer className="text-muted-foreground px-4 pb-2 text-center text-xs">
                <p className="mx-auto max-w-[50rem]">
                  <strong>Not legal advice.</strong> Answers are AI-generated and can be wrong;
                  check the cited sources. Don&apos;t enter personal details about your case.
                  Conversations are kept on our server for 30 days so follow-up questions work.
                  {checked && ` Sources last checked: ${checked}.`}{" "}
                  <a href="/privacy.html" className="underline">
                    Privacy
                  </a>
                </p>
              </footer>
            </div>
          </div>
        </TooltipProvider>
      </WithSuggestions>
    </AssistantRuntimeProvider>
  );
}

/** On small screens, picking or starting a conversation closes the sidebar. */
function closeOnPick(setOpen: (open: boolean) => void) {
  return (event: React.MouseEvent) => {
    if ((event.target as HTMLElement).closest("button, a")) setOpen(false);
  };
}

const Welcome: FC = () => (
  <div className="mb-6 flex flex-col gap-2 px-2">
    <p className="text-2xl font-medium tracking-tight">Ask about UK nationality law</p>
    <p className="text-muted-foreground text-sm">
      Answers come from the British Nationality Act 1981, GOV.UK citizenship guidance and
      Home Office caseworker guidance, with a source for every point.
    </p>
  </div>
);

const Indicator: FC = () => (
  <span className="text-muted-foreground shimmer text-sm motion-reduce:animate-none">
    Searching the sources…
  </span>
);

const ThemeToggle: FC = () => {
  const [theme, setTheme] = useState<Theme>(currentTheme);
  const next = theme === "dark" ? "light" : "dark";
  return (
    <Button
      variant="ghost"
      size="icon"
      aria-label={`Switch to ${next} mode`}
      title={`Switch to ${next} mode`}
      onClick={() => {
        applyTheme(next, true);
        setTheme(next);
      }}
    >
      {theme === "dark" ? <SunIcon /> : <MoonIcon />}
    </Button>
  );
};

// Must sit inside AssistantRuntimeProvider, so it extends the runtime's scope.
function WithSuggestions({ children }: { children: ReactNode }) {
  const aui = useAui({ suggestions: Suggestions(SUGGESTIONS) });
  return <AuiProvider value={aui}>{children}</AuiProvider>;
}

applyTheme(currentTheme());
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
);
