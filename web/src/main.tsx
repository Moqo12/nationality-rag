import {
  AssistantRuntimeProvider,
  AuiProvider,
  Suggestions,
  useAui,
  useLocalRuntime,
} from "@assistant-ui/react";
import { type ReactNode, StrictMode, useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import { Thread } from "@/components/assistant-ui/elements/thread.aui";
import { TooltipProvider } from "@/components/ui/tooltip";
import { lastChecked } from "./api";
import { createChatAdapter } from "./runtime";
import "./styles.css";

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

function App() {
  const conversation = useMemo(() => ({ id: null as string | null }), []);
  const adapter = useMemo(() => createChatAdapter(conversation), [conversation]);
  const runtime = useLocalRuntime(adapter);
  const [checked, setChecked] = useState<string | null>(null);

  useEffect(() => {
    lastChecked().then(setChecked).catch(() => setChecked(null));
  }, []);

  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <WithSuggestions>
        <TooltipProvider>
          <div className="flex h-dvh flex-col">
            <header className="border-b px-4 py-3 text-sm">
              <div className="mx-auto max-w-[44rem]">
                <h1 className="font-semibold">UK nationality law assistant</h1>
                <p className="text-muted-foreground">
                  <strong>Not legal advice.</strong> Answers are AI-generated and can be wrong;
                  check the cited sources. Do not enter personal details about your own case.
                  {checked && ` Sources last checked: ${checked}.`}
                </p>
              </div>
            </header>
            <main className="min-h-0 flex-1">
              <Thread />
            </main>
          </div>
        </TooltipProvider>
      </WithSuggestions>
    </AssistantRuntimeProvider>
  );
}

// Must sit inside AssistantRuntimeProvider, so it extends the runtime's scope.
function WithSuggestions({ children }: { children: ReactNode }) {
  const aui = useAui({ suggestions: Suggestions(SUGGESTIONS) });
  return <AuiProvider value={aui}>{children}</AuiProvider>;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
