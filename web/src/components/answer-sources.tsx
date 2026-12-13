import { useAuiState } from "@assistant-ui/react";
import { ExternalLinkIcon } from "lucide-react";
import type { FC } from "react";
import type { AnswerMeta } from "@/runtime";

/** The sources cited in an assistant message, each expandable to show the quoted passage. */
export const AnswerSources: FC = () => {
  const sources = useAuiState(
    (s) => (s.message.metadata?.custom as Partial<AnswerMeta> | undefined)?.sources,
  );
  if (!sources?.length) return null;
  return (
    <section aria-label="Sources" className="mt-3 flex flex-col gap-1.5 text-sm">
      {sources.map((source) => (
        <details
          key={source.number}
          className="group border-foreground/10 rounded-lg border px-3 py-2 open:pb-3"
        >
          <summary className="text-muted-foreground hover:text-foreground cursor-pointer list-none">
            <span className="text-foreground font-medium">[{source.number}]</span> {source.title}
            {source.section && ` - ${source.section}`}
          </summary>
          <div className="mt-2 flex flex-col gap-2">
            <p className="text-muted-foreground flex flex-wrap gap-x-3 text-xs">
              <a
                href={source.url}
                target="_blank"
                rel="noreferrer"
                className="text-primary inline-flex items-center gap-1 underline-offset-2 hover:underline"
              >
                Open the original <ExternalLinkIcon className="size-3" />
              </a>
              {source.version && <span>Last updated {formatDate(source.version)}</span>}
            </p>
            <blockquote className="text-muted-foreground border-foreground/15 max-h-64 overflow-auto border-s-2 ps-3 text-xs whitespace-pre-wrap">
              {source.text}
            </blockquote>
          </div>
        </details>
      ))}
    </section>
  );
};

function formatDate(version: string): string {
  const date = new Date(version);
  return Number.isNaN(date.getTime())
    ? version
    : date.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
}
